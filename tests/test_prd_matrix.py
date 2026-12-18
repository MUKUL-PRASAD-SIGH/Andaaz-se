"""Explicit verification of the PRD T-01–T-15 + Race + Security matrix (plan.md Section 6)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from andaaz_processor import (
    PipelineProcessor,
    SessionDeletedError,
    VersionConflictError,
    apply_step_patch,
    parse_aws_transcribe_json,
    validate_recipe_document,
    validate_session_creation,
)
from andaaz_shared import (
    CreateSessionRequest,
    ErrorCode,
    EvidenceLabel,
    Frame,
    FrameOrientation,
    FrameQualityLabel,
    FrameSeekStatus,
    GestureClass,
    PatchStepRequest,
    ProcessingStatus,
    Quantity,
    QuantityExactness,
    RecipeDocument,
    RecipeStep,
    ReviewStatus,
    RightsType,
    StepOrigin,
    StepPatchAction,
    SupportedLanguage,
)
from local_mock import FakeAuditLogger, FakeObjectStorage, FakeSessionRepository, create_app

FIXTURES_DIR = Path(__file__).resolve().parents[1] / "fixtures" / "synthetic-demo"


def _setup_pipeline_session(
    *,
    session_id: str = "sess-prd-01",
    language: SupportedLanguage = SupportedLanguage.HI_IN,
    has_audio: bool = True,
    frames: list[Frame] | None = None,
    rights_type: RightsType = RightsType.CREATOR_PERMISSION,
    attribution_text: str | None = "Creator Demo Attribution",
) -> tuple[FakeObjectStorage, FakeSessionRepository, FakeAuditLogger, str]:
    storage = FakeObjectStorage()
    repo = FakeSessionRepository()
    logger = FakeAuditLogger()
    app = create_app(storage=storage, repo=repo, logger=logger)
    client = TestClient(app)

    create_resp = client.post(
        "/v1/sessions",
        json={
            "languageCode": language.value,
            "rightsType": rights_type.value,
            "consentConfirmed": True,
            "attributionText": attribution_text,
        },
    )
    assert create_resp.status_code == 201
    data = create_resp.json()
    sid = data["sessionId"]
    token = data["ownerToken"]

    vid_url_resp = client.post(
        f"/v1/sessions/{sid}/upload-url",
        headers={"X-Session-Token": token},
        json={
            "assetType": "VIDEO",
            "fileName": "clip.mp4",
            "contentType": "video/mp4",
            "contentLengthBytes": 4096,
        },
    )
    assert vid_url_resp.status_code == 200
    vid_key = vid_url_resp.json()["objectKey"]
    storage.put_bytes(vid_key, b"fake-mp4-data", content_type="video/mp4")

    if frames is not None:
        manifest_frames = [
            f.model_copy(update={"frame_key": f"frames/{sid}/{f.frame_key.split('/')[-1]}"})
            for f in frames
        ]
    else:
        manifest_frames = [
            Frame(
                timestamp_ms=2000,
                frame_key=f"frames/{sid}/frame-002000.jpg",
                width=1280,
                height=720,
                quality_label=FrameQualityLabel.GOOD,
                checksum="sha256-0002000a",
                orientation=FrameOrientation.LANDSCAPE,
            ),
            Frame(
                timestamp_ms=10500,
                frame_key=f"frames/{sid}/frame-010500.jpg",
                width=1280,
                height=720,
                quality_label=FrameQualityLabel.GOOD,
                checksum="sha256-0010500b",
                orientation=FrameOrientation.LANDSCAPE,
            ),
            Frame(
                timestamp_ms=15000,
                frame_key=f"frames/{sid}/frame-015000.jpg",
                width=1280,
                height=720,
                quality_label=FrameQualityLabel.GOOD,
                checksum="sha256-0015000c",
                orientation=FrameOrientation.LANDSCAPE,
            ),
            Frame(
                timestamp_ms=19000,
                frame_key=f"frames/{sid}/frame-019000.jpg",
                width=1280,
                height=720,
                quality_label=FrameQualityLabel.OCCLUDED,
                checksum="sha256-0019000d",
                orientation=FrameOrientation.LANDSCAPE,
            ),
        ]
    for frame in manifest_frames:
        storage.put_bytes(frame.frame_key, b"fake-jpeg", content_type="image/jpeg")

    complete_resp = client.post(
        f"/v1/sessions/{sid}/complete",
        headers={"X-Session-Token": token},
        json={
            "sourceVideoKey": vid_key,
            "durationSec": 26.0,
            "hasAudio": has_audio,
            "frames": [f.to_wire() for f in manifest_frames],
        },
    )
    assert complete_resp.status_code == 202
    return storage, repo, logger, sid


def test_t01_to_t07_gold_fixture_and_prd_success_metrics() -> None:
    """Covers T-01..T-07 + 100% traceability, zero invented quantities, and conflict flagging."""
    raw_hi = json.loads((FIXTURES_DIR / "sample_hi_transcribe.json").read_text(encoding="utf-8"))
    spans = parse_aws_transcribe_json(raw_hi, SupportedLanguage.HI_IN)
    assert len(spans) == 3
    # T-07: low-confidence ingredient word 'इलायची' (0.52) is flagged
    assert spans[1].has_low_confidence_words
    low_words = [w for w in spans[1].words if w.is_low_confidence]
    assert len(low_words) == 1
    assert low_words[0].word == "इलायची"

    gold_raw = json.loads((FIXTURES_DIR / "gold_annotations.json").read_text(encoding="utf-8"))
    doc = RecipeDocument.model_validate(gold_raw)
    res = validate_recipe_document(doc, duration_sec=26.0)
    assert res.valid

    # PRD metric: 100% traceability & 0 invented numeric quantities
    for step in doc.steps:
        assert (
            step.origin == StepOrigin.EDITOR_ADDED
            or step.transcript_refs
            or step.evidence_label == EvidenceLabel.VISUAL_ONLY
        )
        if step.quantity.exactness not in (
            QuantityExactness.MEASURED_SPOKEN,
            QuantityExactness.HUMAN_ENTERED,
        ):
            assert step.quantity.normalized_value is None
            assert step.quantity.unit is None

    # T-02: thoda sa + pinch stays approximate
    pinch_step = next(s for s in doc.steps if s.gesture_class == GestureClass.PINCH)
    assert pinch_step.quantity.spoken_text == "थोड़ा सा"
    assert pinch_step.quantity.normalized_value is None

    # T-04: visual-only requires review
    vis_step = next(s for s in doc.steps if s.evidence_label == EvidenceLabel.VISUAL_ONLY)
    assert vis_step.review_status == ReviewStatus.NEEDS_REVIEW
    assert vis_step.transcript_refs == []

    # T-05: speech-only has no frame refs
    speech_step = next(s for s in doc.steps if s.evidence_label == EvidenceLabel.SPEECH_ONLY)
    assert speech_step.frame_refs == []

    # T-03 + T-06: off-screen hand (UNOBSERVABLE) & spoon-vs-handful CONFLICT both enforce review
    offscreen_step = RecipeStep(
        step_id="step-offscreen",
        order=1,
        instruction="Add a little cumin (hand off-screen).",
        source_language_quote="थोड़ा सा जीरा डालें",
        transcript_refs=["span-001"],
        frame_refs=[],
        evidence_label=EvidenceLabel.UNOBSERVABLE,
        evidence_reason="Hand is off-screen; gesture unclear.",
        quantity=Quantity(spoken_text="थोड़ा सा", exactness=QuantityExactness.APPROXIMATE),
        gesture_class=GestureClass.UNCLEAR,
        review_status=ReviewStatus.NEEDS_REVIEW,
    )
    conflict_step = RecipeStep(
        step_id="step-conflict",
        order=2,
        instruction="Add spice (speech says spoon, frame shows handful).",
        source_language_quote="एक चम्मच मसाला",
        transcript_refs=["span-002"],
        frame_refs=["frames/sess-demo-0001/frame-010500.jpg"],
        evidence_label=EvidenceLabel.CONFLICT,
        evidence_reason="Transcript says spoon while frame suggests handful.",
        quantity=Quantity(
            spoken_text="एक चम्मच", exactness=QuantityExactness.SPOKEN_NONSTANDARD_VESSEL
        ),
        gesture_class=GestureClass.HANDFUL,
        review_status=ReviewStatus.NEEDS_REVIEW,
    )
    edge_doc = doc.model_copy(update={"steps": [offscreen_step, conflict_step]})
    assert validate_recipe_document(edge_doc, duration_sec=26.0).valid


def test_t08_no_audio_track_avoids_fabricating_speech() -> None:
    storage, repo, logger, sid = _setup_pipeline_session(has_audio=False)
    processor = PipelineProcessor(
        storage=storage, repo=repo, vision_fn=lambda **_kw: "{}", logger=logger
    )
    job = processor.handle_transcription_complete(
        session_id=sid,
        raw_transcribe_payload={"results": {"items": []}},
        attempt=1,
    )
    assert job.status == "SUCCEEDED"
    session, spans, _frames, _obs, steps = repo.get_recipe_bundle(sid)
    assert spans == []
    assert session.error is not None and session.error.code == ErrorCode.NO_AUDIO_TRACK
    assert all(
        s.evidence_label == EvidenceLabel.VISUAL_ONLY
        and s.review_status == ReviewStatus.NEEDS_REVIEW
        for s in steps
    )

    # T-08 should skip frames whose seekStatus == FAILED
    failed_seek_frames = [
        Frame(
            timestamp_ms=1000,
            frame_key="frames/sess-failseek/bad.jpg",
            width=640,
            height=360,
            quality_label=FrameQualityLabel.GOOD,
            checksum="sha256-failseek1",
            seek_status=FrameSeekStatus.FAILED,
        )
    ]
    st_f, rp_f, lg_f, sid_f = _setup_pipeline_session(has_audio=False, frames=failed_seek_frames)
    PipelineProcessor(
        storage=st_f, repo=rp_f, vision_fn=lambda **_kw: "{}", logger=lg_f
    ).handle_transcription_complete(
        session_id=sid_f, raw_transcribe_payload={"results": {"items": []}}, attempt=1
    )
    assert rp_f.get_steps(sid_f) == []


def test_t09_no_usable_frames_forces_speech_only_path() -> None:
    storage = FakeObjectStorage()
    repo = FakeSessionRepository()
    logger = FakeAuditLogger()
    app = create_app(storage=storage, repo=repo, logger=logger)
    client = TestClient(app)

    res = client.post(
        "/v1/sessions",
        json={"languageCode": "en-IN", "rightsType": "own", "consentConfirmed": True},
    ).json()
    sid, token = res["sessionId"], res["ownerToken"]
    vid_key = f"incoming/{sid}/clip.mp4"
    frame_key = f"frames/{sid}/bad.jpg"
    storage.put_bytes(vid_key, b"mp4", content_type="video/mp4")
    storage.put_bytes(frame_key, b"jpg", content_type="image/jpeg")

    client.post(
        f"/v1/sessions/{sid}/complete",
        headers={"X-Session-Token": token},
        json={
            "sourceVideoKey": vid_key,
            "durationSec": 15.0,
            "hasAudio": True,
            "frames": [
                {
                    "timestampMs": 1000,
                    "frameKey": frame_key,
                    "width": 640,
                    "height": 360,
                    "qualityLabel": "UNUSABLE",
                    "checksum": "sha256-badframe1",
                    "seekStatus": "FAILED",
                }
            ],
        },
    )

    raw_en = json.loads((FIXTURES_DIR / "sample_en_transcribe.json").read_text(encoding="utf-8"))

    def speech_only_vision(*, session, spans, frames, no_usable_frames):
        assert no_usable_frames is True
        assert frames == []
        doc = RecipeDocument(
            session_id=session.session_id,
            status=ProcessingStatus.REVIEW_REQUIRED,
            language_code=session.language_code,
            draft_version=1,
            rights_type=session.rights_type,
            transcript_spans=spans,
            frames=[],
            observations=[],
            steps=[
                RecipeStep(
                    step_id="step-speech-1",
                    order=1,
                    instruction="Heat two spoons of ghee and stir gently.",
                    source_language_quote=spans[0].text,
                    transcript_refs=[spans[0].span_id],
                    frame_refs=[],
                    evidence_label=EvidenceLabel.SPEECH_ONLY,
                    evidence_reason="Visual evidence unavailable (no usable frames).",
                    quantity=Quantity(
                        spoken_text="two spoons",
                        exactness=QuantityExactness.SPOKEN_NONSTANDARD_VESSEL,
                    ),
                    review_status=ReviewStatus.NEEDS_REVIEW,
                )
            ],
        )
        return json.dumps(doc.to_wire())

    processor = PipelineProcessor(
        storage=storage, repo=repo, vision_fn=speech_only_vision, logger=logger
    )
    job = processor.handle_transcription_complete(
        session_id=sid, raw_transcribe_payload=raw_en, attempt=1
    )
    assert job.status == "SUCCEEDED"
    _sess, _sp, _fr, _obs, steps = repo.get_recipe_bundle(sid)
    assert len(steps) == 1
    assert steps[0].evidence_label == EvidenceLabel.SPEECH_ONLY


def test_t10_t11_t12_pipeline_malformed_duplicate_and_mid_job_delete() -> None:
    raw_en = json.loads((FIXTURES_DIR / "sample_en_transcribe.json").read_text(encoding="utf-8"))

    # T-10: Malformed JSON -> 1 repair fails -> FAILED_ANALYSIS & raw artifacts retained
    storage, repo, logger, sid = _setup_pipeline_session(language=SupportedLanguage.EN_IN)
    processor = PipelineProcessor(
        storage=storage, repo=repo, vision_fn=lambda **_kw: "{bad json", logger=logger
    )
    job = processor.handle_transcription_complete(
        session_id=sid,
        raw_transcribe_payload=raw_en,
        attempt=1,
        repair_fn=lambda _r, _e: "{still bad",
    )
    assert job.status == "FAILED"
    assert repo.get_session(sid).status == ProcessingStatus.FAILED_ANALYSIS
    assert len(repo.get_raw_artifacts(sid)) == 3  # 1 transcribe + 2 bedrock attempts

    # T-11: Duplicate Transcribe completion event triggers analysis only once
    storage2, repo2, logger2, sid2 = _setup_pipeline_session(language=SupportedLanguage.EN_IN)
    calls = 0

    def valid_vision(*, session, spans, frames, **_kw):
        nonlocal calls
        calls += 1
        doc = RecipeDocument(
            session_id=session.session_id,
            status=ProcessingStatus.DRAFT_READY,
            language_code=session.language_code,
            draft_version=1,
            rights_type=session.rights_type,
            transcript_spans=spans,
            frames=frames,
            observations=[],
            steps=[
                RecipeStep(
                    step_id="step-1",
                    order=1,
                    instruction="Heat two spoons of ghee.",
                    source_language_quote=spans[0].text,
                    transcript_refs=[spans[0].span_id],
                    frame_refs=[frames[0].frame_key],
                    evidence_label=EvidenceLabel.CORROBORATED,
                    evidence_reason="Matched",
                    quantity=Quantity(
                        spoken_text="two spoons",
                        exactness=QuantityExactness.SPOKEN_NONSTANDARD_VESSEL,
                    ),
                )
            ],
        )
        return json.dumps(doc.to_wire())

    processor2 = PipelineProcessor(
        storage=storage2, repo=repo2, vision_fn=valid_vision, logger=logger2
    )
    j1 = processor2.handle_transcription_complete(
        session_id=sid2, raw_transcribe_payload=raw_en, attempt=1
    )
    j2 = processor2.handle_transcription_complete(
        session_id=sid2, raw_transcribe_payload=raw_en, attempt=1
    )
    assert calls == 1
    assert j1.job_id == j2.job_id

    # T-12: Delete session while analysis is running -> aborts persistence & cleans files
    storage3, repo3, logger3, sid3 = _setup_pipeline_session(language=SupportedLanguage.EN_IN)
    processor3 = PipelineProcessor(
        storage=storage3, repo=repo3, vision_fn=valid_vision, logger=logger3
    )

    def delete_mid_flight() -> None:
        repo3.update_session_status(sid3, ProcessingStatus.DELETING)
        storage3.delete_session_objects(sid3)
        repo3.mark_deleted(sid3)
        repo3.purge_session_records(sid3)

    with pytest.raises(SessionDeletedError):
        processor3.handle_transcription_complete(
            session_id=sid3,
            raw_transcribe_payload=raw_en,
            attempt=1,
            before_persist_hook=delete_mid_flight,
        )
    assert repo3.get_session(sid3).status == ProcessingStatus.DELETED
    assert repo3.get_steps(sid3) == []
    assert storage3.list_session_keys(sid3) == []


def test_t13_t14_t15_and_edit_retry_race_in_pipeline() -> None:
    # T-14: Unsupported language rejected without translation
    lang, issues = validate_session_creation(
        CreateSessionRequest(
            language_code="ta-IN", rights_type=RightsType.OWN, consent_confirmed=True
        )
    )
    assert lang is None
    assert issues[0].code == ErrorCode.UNSUPPORTED_LANGUAGE

    # T-15: Attribution required for creator_permission / licensed
    _lang, attr_issues = validate_session_creation(
        CreateSessionRequest(
            language_code="hi-IN", rights_type=RightsType.CREATOR_PERMISSION, consent_confirmed=True
        )
    )
    assert attr_issues[0].code == ErrorCode.RIGHTS_OR_CONSENT_MISSING

    # Race: Human edits step during pending worker recompute
    storage, repo, logger, sid = _setup_pipeline_session(language=SupportedLanguage.EN_IN)
    raw_en = json.loads((FIXTURES_DIR / "sample_en_transcribe.json").read_text(encoding="utf-8"))

    def make_vision(text: str):
        def _vision(*, session, spans, frames, **_kw):
            doc = RecipeDocument(
                session_id=session.session_id,
                status=ProcessingStatus.DRAFT_READY,
                language_code=session.language_code,
                draft_version=1,
                rights_type=session.rights_type,
                transcript_spans=spans,
                frames=frames,
                observations=[],
                steps=[
                    RecipeStep(
                        step_id="step-1",
                        order=1,
                        instruction=text,
                        source_language_quote=spans[0].text,
                        transcript_refs=[spans[0].span_id],
                        frame_refs=[frames[0].frame_key],
                        evidence_label=EvidenceLabel.CORROBORATED,
                        evidence_reason="Matched",
                    )
                ],
            )
            return json.dumps(doc.to_wire())

        return _vision

    proc1 = PipelineProcessor(
        storage=storage, repo=repo, vision_fn=make_vision("Initial AI text"), logger=logger
    )
    proc1.handle_transcription_complete(session_id=sid, raw_transcribe_payload=raw_en, attempt=1)

    # Human edits step-1 (draftVersion bumps 1 -> 2)
    sess, _, _, _, steps = repo.get_recipe_bundle(sid)
    upd_sess, upd_steps = apply_step_patch(
        sess,
        steps,
        "step-1",
        PatchStepRequest(
            action=StepPatchAction.EDIT, expected_version=1, instruction="Human corrected step"
        ),
    )
    repo.save_steps_conditional(
        session_id=sid,
        expected_draft_version=sess.draft_version,
        updated_session=upd_sess,
        updated_steps=upd_steps,
    )

    # Simulated late retry racing with human edit while attempt=2 runs
    def race_human_edit_again() -> None:
        s_now, _, _, _, st_now = repo.get_recipe_bundle(sid)
        s_new, st_new = apply_step_patch(
            s_now,
            st_now,
            "step-1",
            PatchStepRequest(action=StepPatchAction.APPROVE, expected_version=st_now[0].version),
        )
        repo.save_steps_conditional(
            session_id=sid,
            expected_draft_version=s_now.draft_version,
            updated_session=s_new,
            updated_steps=st_new,
        )

    proc2 = PipelineProcessor(
        storage=storage, repo=repo, vision_fn=make_vision("Late stale retry"), logger=logger
    )
    with pytest.raises(VersionConflictError):
        proc2.handle_transcription_complete(
            session_id=sid,
            raw_transcribe_payload=raw_en,
            attempt=2,
            before_persist_hook=race_human_edit_again,
        )
    final_steps = repo.get_steps(sid)
    assert final_steps[0].instruction == "Human corrected step"
    assert final_steps[0].review_status == ReviewStatus.APPROVED

    # Late retry after APPROVED cannot overwrite approved recipe either
    with pytest.raises(VersionConflictError):
        proc2.handle_transcription_complete(
            session_id=sid, raw_transcribe_payload=raw_en, attempt=3
        )
    assert repo.get_session(sid).status == ProcessingStatus.APPROVED

    # Stale worker retry returning malformed JSON AFTER approval must NOT mark FAILED_ANALYSIS
    bad_retry_proc = PipelineProcessor(
        storage=storage, repo=repo, vision_fn=lambda **_kw: "{malformed", logger=logger
    )
    with pytest.raises(VersionConflictError):
        bad_retry_proc.handle_transcription_complete(
            session_id=sid, raw_transcribe_payload=raw_en, attempt=4
        )
    assert repo.get_session(sid).status == ProcessingStatus.APPROVED


def test_reconciler_fallback_recovers_missed_eventbridge_and_handles_failures() -> None:
    raw_en = json.loads((FIXTURES_DIR / "sample_en_transcribe.json").read_text(encoding="utf-8"))
    storage, repo, logger, sid = _setup_pipeline_session(language=SupportedLanguage.EN_IN)

    def dict_vision(*, session, spans, frames, **_kw):
        return RecipeDocument(
            session_id=session.session_id,
            status=ProcessingStatus.DRAFT_READY,
            language_code=session.language_code,
            draft_version=1,
            rights_type=session.rights_type,
            transcript_spans=spans,
            frames=frames,
            observations=[],
            steps=[
                RecipeStep(
                    step_id="step-1",
                    order=1,
                    instruction="Heat two spoons of ghee.",
                    source_language_quote=spans[0].text,
                    transcript_refs=[spans[0].span_id],
                    frame_refs=[frames[0].frame_key],
                    evidence_label=EvidenceLabel.CORROBORATED,
                    evidence_reason="Matched",
                )
            ],
        )

    processor = PipelineProcessor(storage=storage, repo=repo, vision_fn=dict_vision, logger=logger)
    assert (
        processor.reconcile_transcription_job(session_id=sid, job_status="IN_PROGRESS")
        == "IN_PROGRESS"
    )
    assert (
        processor.reconcile_transcription_job(
            session_id=sid, job_status="COMPLETED", raw_transcribe_payload=raw_en
        )
        == "RECOVERED_COMPLETED"
    )
    assert repo.get_session(sid).status == ProcessingStatus.DRAFT_READY

    # Failure reconciliation path on a second session
    storage2, repo2, logger2, sid2 = _setup_pipeline_session(language=SupportedLanguage.EN_IN)
    proc2 = PipelineProcessor(storage=storage2, repo=repo2, vision_fn=dict_vision, logger=logger2)
    assert (
        proc2.reconcile_transcription_job(
            session_id=sid2, job_status="FAILED", failure_reason="Simulated Transcribe error"
        )
        == "RECOVERED_FAILED"
    )
    failed_sess = repo2.get_session(sid2)
    assert failed_sess.status == ProcessingStatus.FAILED_TRANSCRIPTION
    assert failed_sess.error is not None
    assert failed_sess.error.code == ErrorCode.TRANSCRIBE_FAILED
