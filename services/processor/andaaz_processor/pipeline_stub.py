"""Deterministic pipeline runner & Amazon Transcribe parser for local QA and integration."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from typing import TYPE_CHECKING, Any, Protocol

from andaaz_shared import (
    LOW_CONFIDENCE_THRESHOLD,
    TERMINAL_OR_DELETING_STATUSES,
    ErrorCode,
    EvidenceLabel,
    Frame,
    FrameQualityLabel,
    FrameSeekStatus,
    ProcessingJobRecord,
    ProcessingStatus,
    RawServiceArtifact,
    RecipeDocument,
    RecipeStep,
    ReviewStatus,
    S3Prefix,
    SafeError,
    Session,
    SupportedLanguage,
    TranscriptSpan,
    TranscriptWord,
    assert_transition,
    build_idempotent_job_id,
    utc_now,
)

from .domain import (
    SessionDeletedError,
    VersionConflictError,
    compute_session_review_status,
    merge_worker_results_safely,
    sanitize_log_context,
)
from .validator import (
    validate_and_repair_model_json,
    validate_frame_manifest,
    validate_s3_key,
)

if TYPE_CHECKING:
    from local_mock.ports import AuditLogPort, ObjectStoragePort, SessionRepositoryPort


class VisionCallable(Protocol):
    """Callable contract implemented by P2 vision/alignment logic or local test stubs."""

    def __call__(
        self,
        *,
        session: Session,
        spans: list[TranscriptSpan],
        frames: list[Frame],
        no_usable_frames: bool = False,
    ) -> str | dict[str, Any] | RecipeDocument: ...


def parse_aws_transcribe_json(
    raw_transcribe_payload: dict[str, Any],
    language_code: SupportedLanguage,
    *,
    max_gap_ms: int = 1200,
    max_words_per_span: int = 18,
) -> list[TranscriptSpan]:
    """Parse real Amazon Transcribe JSON output into timestamped TranscriptSpan records.

    Preserves word timings, low-confidence flags, and rawItemRef pointers verbatim.
    """
    results = raw_transcribe_payload.get("results", {})
    items = results.get("items", [])
    if not isinstance(items, list):
        raise ValueError("Transcribe JSON results.items must be a list")

    words: list[TranscriptWord] = []
    punctuation_breaks: set[int] = set()

    for idx, item in enumerate(items):
        if not isinstance(item, dict):
            continue
        item_type = item.get("type")
        alts = item.get("alternatives") or []
        content = alts[0].get("content", "") if alts and isinstance(alts[0], dict) else ""
        if item_type == "punctuation":
            if content in (".", "!", "?", "।") and words:
                punctuation_breaks.add(len(words) - 1)
            continue
        if item_type != "pronunciation" or not content:
            continue

        start_s = item.get("start_time")
        end_s = item.get("end_time")
        if start_s is None or end_s is None:
            continue
        start_ms = int(round(float(start_s) * 1000))
        end_ms = max(start_ms, int(round(float(end_s) * 1000)))
        conf_raw = alts[0].get("confidence", "1.0")
        conf = max(0.0, min(1.0, float(conf_raw)))

        words.append(
            TranscriptWord(
                word=str(content),
                start_ms=start_ms,
                end_ms=end_ms,
                confidence=conf,
                is_low_confidence=conf < LOW_CONFIDENCE_THRESHOLD,
                raw_item_ref=f"results.items[{idx}]",
            )
        )

    if not words:
        return []

    spans: list[TranscriptSpan] = []
    bucket: list[TranscriptWord] = []

    def flush_bucket(span_index: int, entries: list[TranscriptWord]) -> None:
        if not entries:
            return
        avg_conf = sum(w.confidence for w in entries) / len(entries)
        spans.append(
            TranscriptSpan(
                span_id=f"span-{span_index:03d}",
                text=" ".join(w.word for w in entries),
                start_ms=entries[0].start_ms,
                end_ms=entries[-1].end_ms,
                word_confidence=round(avg_conf, 4),
                language_code=language_code,
                raw_item_ref=f"{entries[0].raw_item_ref}..{entries[-1].raw_item_ref}",
                words=entries,
                has_low_confidence_words=any(w.is_low_confidence for w in entries),
            )
        )

    for w_idx, word in enumerate(words):
        if bucket:
            gap = word.start_ms - bucket[-1].end_ms
            if gap > max_gap_ms or len(bucket) >= max_words_per_span:
                flush_bucket(len(spans) + 1, bucket)
                bucket = []
        bucket.append(word)
        if w_idx in punctuation_breaks:
            flush_bucket(len(spans) + 1, bucket)
            bucket = []

    flush_bucket(len(spans) + 1, bucket)
    return spans


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class PipelineProcessor:
    """Coordinates idempotent transcript ingestion, validation, and safe persistence."""

    def __init__(
        self,
        *,
        storage: ObjectStoragePort,
        repo: SessionRepositoryPort,
        vision_fn: VisionCallable,
        logger: AuditLogPort,
    ) -> None:
        self.storage = storage
        self.repo = repo
        self.vision_fn = vision_fn
        self.logger = logger

    def _log(self, payload: dict[str, Any]) -> None:
        self.logger.log(sanitize_log_context(payload))

    def persist_raw_artifact(
        self,
        *,
        session_id: str,
        service: str,
        raw_payload: str,
        job_id: str,
        attempt: int,
        schema_valid: bool,
    ) -> RawServiceArtifact:
        """Persist raw service output separately under transcripts/{sessionId}/raw/."""
        digest = _sha256_text(raw_payload)
        key = (
            f"{S3Prefix.TRANSCRIPTS.value}{session_id}/raw/"
            f"{service}-attempt-{attempt}-{digest[:8]}.json"
        )
        validate_s3_key(key, S3Prefix.TRANSCRIPTS, session_id)
        self.storage.put_text(key, raw_payload, content_type="application/json")
        artifact = RawServiceArtifact(
            artifact_id=f"raw-{service}-{attempt}-{_sha256_text(raw_payload)[:6]}",
            session_id=session_id,
            service=service,
            storage_key=key,
            job_id=job_id,
            attempt=attempt,
            schema_valid=schema_valid,
            raw_payload_sha256=_sha256_text(raw_payload),
        )
        self.repo.save_raw_artifact(artifact)
        return artifact

    def handle_transcription_complete(
        self,
        *,
        session_id: str,
        raw_transcribe_payload: dict[str, Any],
        attempt: int = 1,
        repair_fn: Callable[[str, list[str]], str] | None = None,
        before_persist_hook: Callable[[], None] | None = None,
    ) -> ProcessingJobRecord:
        """Idempotently ingest Transcribe completion and run validated analysis (T-10–T-12)."""
        session: Session = self.repo.get_session(session_id)
        if session.status in TERMINAL_OR_DELETING_STATUSES:
            raise SessionDeletedError(session_id, session.status)

        analysis_job_id = build_idempotent_job_id(session_id, ProcessingStatus.ANALYZING, attempt)
        existing_job = self.repo.get_job(analysis_job_id)
        if existing_job is not None and existing_job.status in ("RUNNING", "SUCCEEDED"):
            # T-11: Duplicate completion event -> do not run analysis twice.
            self._log(
                {
                    "sessionId": session_id,
                    "stage": ProcessingStatus.ANALYZING.value,
                    "jobId": analysis_job_id,
                    "event": "duplicate_completion_ignored",
                }
            )
            return existing_job

        job = ProcessingJobRecord(
            job_id=analysis_job_id,
            session_id=session_id,
            stage=ProcessingStatus.ANALYZING,
            attempt=attempt,
            status="RUNNING",
            target_draft_version=session.draft_version,
        )
        created = self.repo.create_job_if_absent(job)
        if not created:
            existing = self.repo.get_job(analysis_job_id)
            assert existing is not None
            return existing

        try:
            raw_transcribe_str = json.dumps(raw_transcribe_payload, ensure_ascii=False)
            self.persist_raw_artifact(
                session_id=session_id,
                service="transcribe",
                raw_payload=raw_transcribe_str,
                job_id=analysis_job_id,
                attempt=attempt,
                schema_valid=True,
            )

            if session.status in (ProcessingStatus.APPROVED, ProcessingStatus.EXPORTED):
                raise VersionConflictError(
                    f"Session '{session_id}' is already {session.status.value}; "
                    "ignoring late worker retry."
                )

            # Transition READY_TO_PROCESS / FAILED_TRANSCRIPTION / TRANSCRIBING -> ANALYZING
            if session.status == ProcessingStatus.FAILED_TRANSCRIPTION:
                assert_transition(session.status, ProcessingStatus.TRANSCRIBING)
                session = self.repo.update_session_status(
                    session_id, ProcessingStatus.TRANSCRIBING, active_job_id=analysis_job_id
                )

            if session.status == ProcessingStatus.TRANSCRIBING:
                assert_transition(session.status, ProcessingStatus.TRANSCRIBED)
                session = self.repo.update_session_status(
                    session_id, ProcessingStatus.TRANSCRIBED, active_job_id=analysis_job_id
                )
            elif session.status == ProcessingStatus.READY_TO_PROCESS:
                assert_transition(session.status, ProcessingStatus.TRANSCRIBING)
                session = self.repo.update_session_status(
                    session_id, ProcessingStatus.TRANSCRIBING, active_job_id=analysis_job_id
                )
                session = self.repo.update_session_status(
                    session_id, ProcessingStatus.TRANSCRIBED, active_job_id=analysis_job_id
                )

            assert_transition(session.status, ProcessingStatus.ANALYZING)
            session = self.repo.update_session_status(
                session_id, ProcessingStatus.ANALYZING, active_job_id=analysis_job_id
            )

            spans = parse_aws_transcribe_json(raw_transcribe_payload, session.language_code)
            frames: list[Frame] = self.repo.get_frames(session_id)
            usable_frames, frame_issues = validate_frame_manifest(
                session_id, frames, session.duration_sec or 1.0
            )
            no_usable_frames = any(i.code == ErrorCode.NO_USABLE_FRAMES for i in frame_issues)

            # T-08: No audio track -> cannot fabricate speech transcript
            if session.has_audio is False or (not spans and not usable_frames):
                self._finish_no_audio_or_empty(session, spans, frames, analysis_job_id)
                finished_job = self.repo.get_job(analysis_job_id)
                assert finished_job is not None
                return finished_job

            raw_model_output = self.vision_fn(
                session=session,
                spans=spans,
                frames=usable_frames if not no_usable_frames else [],
                no_usable_frames=no_usable_frames,
            )
            if isinstance(raw_model_output, RecipeDocument):
                raw_model_json = json.dumps(raw_model_output.to_wire(), ensure_ascii=False)
            elif isinstance(raw_model_output, dict):
                raw_model_json = json.dumps(raw_model_output, ensure_ascii=False)
            else:
                raw_model_json = raw_model_output

            validation, raw_attempts = validate_and_repair_model_json(
                raw_model_json,
                repair_fn=repair_fn,
                duration_sec=session.duration_sec,
                enforce_strict_refs=True,
            )
            for idx, attempt_payload in enumerate(raw_attempts, start=1):
                self.persist_raw_artifact(
                    session_id=session_id,
                    service="bedrock",
                    raw_payload=attempt_payload,
                    job_id=f"{analysis_job_id}-sub{idx}",
                    attempt=attempt,
                    schema_valid=(idx == len(raw_attempts) and validation.valid),
                )

            if before_persist_hook is not None:
                before_persist_hook()

            # Re-read latest session before committing to catch deletion (T-12) or races
            latest_session: Session = self.repo.get_session(session_id)
            if latest_session.status in TERMINAL_OR_DELETING_STATUSES:
                self.repo.update_job_status(analysis_job_id, "CANCELLED")
                raise SessionDeletedError(session_id, latest_session.status)
            if (
                latest_session.draft_version != job.target_draft_version
                or latest_session.status
                in (
                    ProcessingStatus.APPROVED,
                    ProcessingStatus.EXPORTED,
                )
            ):
                raise VersionConflictError(
                    "Stale worker write rejected: "
                    f"expected draftVersion={job.target_draft_version}, "
                    f"actual={latest_session.draft_version}"
                )

            if not validation.valid or validation.parsed_document is None:
                safe_err = SafeError(
                    code=ErrorCode.MALFORMED_MODEL_OUTPUT,
                    message=(
                        "Model output failed schema or evidence validation after repair attempt."
                    ),
                    retryable=True,
                    stage=ProcessingStatus.ANALYZING,
                )
                self.repo.update_session_status(
                    session_id,
                    ProcessingStatus.FAILED_ANALYSIS,
                    error=safe_err,
                    active_job_id=None,
                )
                self.repo.update_job_status(analysis_job_id, "FAILED")
                self._log(
                    {
                        "sessionId": session_id,
                        "stage": ProcessingStatus.ANALYZING.value,
                        "jobId": analysis_job_id,
                        "errorCode": ErrorCode.MALFORMED_MODEL_OUTPUT.value,
                        "event": "validation_failed",
                    }
                )
                failed_job = self.repo.get_job(analysis_job_id)
                assert failed_job is not None
                return failed_job

            doc: RecipeDocument = validation.parsed_document
            if no_usable_frames:
                # Enforce T-09: never fabricate visual claims when no usable frames exist
                for step in doc.steps:
                    if step.frame_refs or step.evidence_label in (
                        EvidenceLabel.CORROBORATED,
                        EvidenceLabel.PARTIALLY_CORROBORATED,
                        EvidenceLabel.VISUAL_ONLY,
                    ):
                        raise ValueError(
                            "Model violated T-09 by emitting visual evidence with 0 usable frames"
                        )

            existing_steps = self.repo.get_steps(session_id)
            merged_steps = merge_worker_results_safely(
                session=latest_session,
                existing_steps=existing_steps,
                worker_steps=doc.steps,
                expected_draft_version=job.target_draft_version,
            )

            next_status = compute_session_review_status(merged_steps, latest_session.status)
            assert_transition(latest_session.status, next_status)
            new_draft_version = max(1, latest_session.draft_version + 1)

            self.repo.persist_recipe_result(
                session_id=session_id,
                expected_draft_version=latest_session.draft_version,
                new_draft_version=new_draft_version,
                new_status=next_status,
                spans=doc.transcript_spans or spans,
                observations=doc.observations,
                steps=merged_steps,
            )
            self.repo.update_job_status(analysis_job_id, "SUCCEEDED")
            self._log(
                {
                    "sessionId": session_id,
                    "stage": next_status.value,
                    "jobId": analysis_job_id,
                    "stepCount": len(merged_steps),
                    "event": "analysis_succeeded",
                }
            )
            succeeded_job = self.repo.get_job(analysis_job_id)
            assert succeeded_job is not None
            return succeeded_job

        except (SessionDeletedError, VersionConflictError):
            self.repo.update_job_status(analysis_job_id, "CANCELLED")
            raise
        except Exception as exc:
            self.repo.update_job_status(analysis_job_id, "FAILED")
            latest = self.repo.get_session(session_id)
            if latest.status not in TERMINAL_OR_DELETING_STATUSES:
                safe_err = SafeError(
                    code=ErrorCode.UPSTREAM_TIMEOUT,
                    message="Processing failed unexpectedly; raw artifacts preserved.",
                    retryable=True,
                    stage=ProcessingStatus.ANALYZING,
                )
                if (
                    latest.status in (ProcessingStatus.ANALYZING, ProcessingStatus.TRANSCRIBED)
                    and latest.draft_version == job.target_draft_version
                ):
                    self.repo.update_session_status(
                        session_id, ProcessingStatus.FAILED_ANALYSIS, error=safe_err
                    )
            self._log(
                {
                    "sessionId": session_id,
                    "stage": ProcessingStatus.ANALYZING.value,
                    "jobId": analysis_job_id,
                    "errorCode": ErrorCode.UPSTREAM_TIMEOUT.value,
                    "event": f"worker_exception:{type(exc).__name__}",
                }
            )
            raise

    def handle_transcription_failed(
        self,
        *,
        session_id: str,
        failure_reason: str,
        retryable: bool = True,
        attempt: int = 1,
    ) -> Session:
        """Record a user-safe Transcribe failure without logging sensitive media data."""
        session: Session = self.repo.get_session(session_id)
        if session.status in TERMINAL_OR_DELETING_STATUSES:
            raise SessionDeletedError(session_id, session.status)

        job_id = build_idempotent_job_id(session_id, ProcessingStatus.TRANSCRIBING, attempt)
        if session.status == ProcessingStatus.READY_TO_PROCESS:
            assert_transition(session.status, ProcessingStatus.TRANSCRIBING)
            session = self.repo.update_session_status(
                session_id, ProcessingStatus.TRANSCRIBING, active_job_id=job_id
            )

        assert_transition(session.status, ProcessingStatus.FAILED_TRANSCRIPTION)
        safe_err = SafeError(
            code=ErrorCode.TRANSCRIBE_FAILED,
            message=failure_reason[:300] or "Audio transcription job failed.",
            retryable=retryable,
            stage=ProcessingStatus.TRANSCRIBING,
        )
        updated = self.repo.update_session_status(
            session_id,
            ProcessingStatus.FAILED_TRANSCRIPTION,
            error=safe_err,
            active_job_id=None,
        )
        self.repo.update_job_status(job_id, "FAILED")
        self._log(
            {
                "sessionId": session_id,
                "stage": ProcessingStatus.FAILED_TRANSCRIPTION.value,
                "jobId": job_id,
                "errorCode": ErrorCode.TRANSCRIBE_FAILED.value,
                "retryable": retryable,
                "event": "transcription_failed",
            }
        )
        return updated

    def reconcile_transcription_job(
        self,
        *,
        session_id: str,
        job_status: str,
        raw_transcribe_payload: dict[str, Any] | None = None,
        failure_reason: str = "Transcription job failed during reconciliation.",
        attempt: int = 1,
    ) -> str:
        """Scheduled reconciler fallback recovering missed EventBridge events."""
        session: Session = self.repo.get_session(session_id)
        if session.status in TERMINAL_OR_DELETING_STATUSES:
            return "IGNORED_DELETED"

        normalized = job_status.upper()
        if normalized == "IN_PROGRESS":
            self._log(
                {
                    "sessionId": session_id,
                    "stage": session.status.value,
                    "attempt": attempt,
                    "event": "reconciler_still_in_progress",
                }
            )
            return "IN_PROGRESS"
        if normalized == "COMPLETED":
            if raw_transcribe_payload is None:
                raise ValueError("COMPLETED reconciliation requires raw_transcribe_payload")
            self.handle_transcription_complete(
                session_id=session_id,
                raw_transcribe_payload=raw_transcribe_payload,
                attempt=attempt,
            )
            return "RECOVERED_COMPLETED"
        if normalized == "FAILED":
            self.handle_transcription_failed(
                session_id=session_id,
                failure_reason=failure_reason,
                retryable=True,
                attempt=attempt,
            )
            return "RECOVERED_FAILED"
        raise ValueError(f"Unsupported Transcribe reconciliation status: {job_status}")

    def _finish_no_audio_or_empty(
        self,
        session: Session,
        spans: list[TranscriptSpan],
        frames: list[Frame],
        job_id: str,
    ) -> None:
        safe_err = SafeError(
            code=ErrorCode.NO_AUDIO_TRACK,
            message=(
                "No primary speech audio detected in clip. Review frames manually or upload "
                "a clip with spoken Hindi or Indian English narration."
            ),
            retryable=False,
            stage=ProcessingStatus.ANALYZING,
        )
        # Provide reviewable empty/visual-only scaffold without fabricating speech steps (T-08)
        placeholder_steps: list[RecipeStep] = []
        if frames:
            usable = [
                f
                for f in frames
                if f.quality_label != FrameQualityLabel.UNUSABLE
                and f.seek_status != FrameSeekStatus.FAILED
            ]
            if usable:
                placeholder_steps.append(
                    RecipeStep(
                        step_id="step-vis-001",
                        order=1,
                        instruction=(
                            "Visual frame captured without audio narration — "
                            "review and describe action manually."
                        ),
                        transcript_refs=[],
                        frame_refs=[usable[0].frame_key],
                        evidence_label=EvidenceLabel.VISUAL_ONLY,
                        evidence_reason=(
                            "No audio track detected; frame surfaced for human review only."
                        ),
                        review_status=ReviewStatus.NEEDS_REVIEW,
                        start_ms=usable[0].timestamp_ms,
                        end_ms=usable[0].timestamp_ms,
                        updated_at=utc_now(),
                    )
                )

        self.repo.persist_recipe_result(
            session_id=session.session_id,
            expected_draft_version=session.draft_version,
            new_draft_version=max(1, session.draft_version + 1),
            new_status=ProcessingStatus.REVIEW_REQUIRED,
            spans=spans,
            observations=[],
            steps=placeholder_steps,
            error=safe_err,
        )
        self.repo.update_job_status(job_id, "SUCCEEDED")
