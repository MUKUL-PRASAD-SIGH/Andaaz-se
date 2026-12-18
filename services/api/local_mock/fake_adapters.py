"""Thread-safe local fake adapters for S3, DynamoDB, Transcribe, Bedrock, and CloudWatch."""

from __future__ import annotations

import hashlib
import hmac
import threading
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

from andaaz_processor import (
    SessionDeletedError,
    VersionConflictError,
    sanitize_log_context,
)
from andaaz_shared import (
    TERMINAL_OR_DELETING_STATUSES,
    Frame,
    Observation,
    ProcessingJobRecord,
    ProcessingStatus,
    RawServiceArtifact,
    RecipeStep,
    S3Prefix,
    SafeError,
    Session,
    TranscriptSpan,
    assert_transition,
    utc_now,
)


class FakeObjectStorage:
    """In-memory private S3 simulation with prefix isolation, public block, and signed URLs."""

    def __init__(self, *, base_upload_url: str = "http://127.0.0.1:8000/_local_s3_put") -> None:
        self._lock = threading.RLock()
        self._objects: dict[str, tuple[bytes, str]] = {}
        self._presigned_tokens: dict[str, dict[str, Any]] = {}
        self._signing_secret = uuid4().bytes
        self._base_upload_url = base_upload_url.rstrip("/")
        self.public_access_blocked = True
        self.encryption_at_rest = "AES256"
        self.simulate_delete_failure = False

    def create_presigned_put_url(
        self,
        *,
        object_key: str,
        content_type: str,
        max_bytes: int,
        ttl_seconds: int = 300,
    ) -> dict[str, Any]:
        if not any(object_key.startswith(p.value) for p in S3Prefix):
            raise ValueError(f"Key '{object_key}' violates S3 prefix isolation")
        expires_at = utc_now() + timedelta(seconds=ttl_seconds)
        nonce = uuid4().hex
        sig = hmac.new(
            self._signing_secret,
            f"{object_key}:{content_type}:{max_bytes}:{nonce}".encode(),
            hashlib.sha256,
        ).hexdigest()[:24]
        token = f"{nonce}.{sig}"
        with self._lock:
            self._presigned_tokens[token] = {
                "objectKey": object_key,
                "contentType": content_type,
                "maxBytes": max_bytes,
                "expiresAt": expires_at,
                "used": False,
            }
        return {
            "objectKey": object_key,
            "uploadUrl": f"{self._base_upload_url}/{token}",
            "expiresAt": expires_at,
            "requiredHeaders": {"Content-Type": content_type},
            "token": token,
        }

    def fulfill_presigned_put(
        self,
        token: str,
        *,
        data: bytes,
        content_type: str,
        now: datetime | None = None,
    ) -> str:
        current = now or utc_now()
        with self._lock:
            grant = self._presigned_tokens.get(token)
            if grant is None:
                raise PermissionError("Invalid presigned upload token")
            if current > grant["expiresAt"]:
                raise PermissionError("Presigned upload URL has expired")
            if grant["used"]:
                raise PermissionError("Scoped single-use presigned URL already consumed")
            if content_type != grant["contentType"]:
                raise ValueError(
                    f"Expected Content-Type {grant['contentType']}, got {content_type}"
                )
            if len(data) == 0 or len(data) > grant["maxBytes"]:
                raise ValueError(
                    f"Payload size {len(data)} outside allowed bounds (1..{grant['maxBytes']})"
                )
            grant["used"] = True
            self._objects[grant["objectKey"]] = (data, content_type)
            return str(grant["objectKey"])

    def put_bytes(self, key: str, data: bytes, *, content_type: str) -> None:
        if not any(key.startswith(p.value) for p in S3Prefix):
            raise ValueError(f"Key '{key}' violates S3 prefix isolation")
        with self._lock:
            self._objects[key] = (data, content_type)

    def put_text(self, key: str, text: str, *, content_type: str = "text/plain") -> None:
        self.put_bytes(key, text.encode("utf-8"), content_type=content_type)

    def exists(self, key: str) -> bool:
        with self._lock:
            return key in self._objects

    def get_text(self, key: str) -> str:
        with self._lock:
            raw, _ = self._objects[key]
            return raw.decode("utf-8")

    def list_session_keys(self, session_id: str) -> list[str]:
        prefixes = tuple(f"{p.value}{session_id}/" for p in S3Prefix)
        with self._lock:
            return sorted(k for k in self._objects if k.startswith(prefixes))

    def delete_session_objects(self, session_id: str) -> int:
        if self.simulate_delete_failure:
            raise OSError("Simulated S3 cleanup failure")
        with self._lock:
            keys = self.list_session_keys(session_id)
            for key in keys:
                del self._objects[key]
            # Also revoke unused presigned tokens scoped to this session
            session_prefixes = tuple(f"{p.value}{session_id}/" for p in S3Prefix)
            tokens_to_drop = [
                tok
                for tok, info in self._presigned_tokens.items()
                if str(info["objectKey"]).startswith(session_prefixes)
            ]
            for tok in tokens_to_drop:
                del self._presigned_tokens[tok]
            return len(keys)


class FakeSessionRepository:
    """In-memory DynamoDB-style store with conditional writes, locking, and TTL tracking."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._sessions: dict[str, Session] = {}
        self._tokens: dict[str, str] = {}
        self._frames: dict[str, list[Frame]] = {}
        self._spans: dict[str, list[TranscriptSpan]] = {}
        self._observations: dict[str, list[Observation]] = {}
        self._steps: dict[str, list[RecipeStep]] = {}
        self._raw_artifacts: dict[str, list[RawServiceArtifact]] = {}
        self._jobs: dict[str, ProcessingJobRecord] = {}

    def create_session(self, session: Session, owner_token: str) -> None:
        with self._lock:
            if session.session_id in self._sessions:
                raise ValueError(f"Duplicate session {session.session_id}")
            self._sessions[session.session_id] = session.model_copy(deep=True)
            self._tokens[session.session_id] = owner_token
            self._frames[session.session_id] = []
            self._spans[session.session_id] = []
            self._observations[session.session_id] = []
            self._steps[session.session_id] = []
            self._raw_artifacts[session.session_id] = []

    def verify_owner_token(self, session_id: str, token: str | None) -> bool:
        with self._lock:
            expected = self._tokens.get(session_id)
            if expected is None or token is None:
                return False
            return hmac.compare_digest(expected, token)

    def get_session(self, session_id: str) -> Session:
        with self._lock:
            if session_id not in self._sessions:
                raise KeyError(f"Session '{session_id}' not found")
            return self._sessions[session_id].model_copy(deep=True)

    def update_session_status(
        self,
        session_id: str,
        new_status: ProcessingStatus,
        *,
        error: SafeError | None = None,
        active_job_id: str | None = None,
    ) -> Session:
        with self._lock:
            current = self.get_session(session_id)
            if new_status != current.status:
                assert_transition(current.status, new_status)
            updated = current.model_copy(
                update={
                    "status": new_status,
                    "error": error,
                    "active_job_id": active_job_id,
                    "updated_at": utc_now(),
                    "deleted_at": utc_now()
                    if new_status == ProcessingStatus.DELETED
                    else current.deleted_at,
                }
            )
            self._sessions[session_id] = updated
            return updated.model_copy(deep=True)

    def set_upload_manifest(
        self,
        session_id: str,
        *,
        source_video_key: str,
        duration_sec: float,
        has_audio: bool,
        frames: list[Frame],
        active_job_id: str,
    ) -> Session:
        with self._lock:
            current = self.get_session(session_id)
            if current.status in TERMINAL_OR_DELETING_STATUSES:
                raise SessionDeletedError(session_id, current.status)
            if current.status == ProcessingStatus.CREATED:
                assert_transition(current.status, ProcessingStatus.UPLOADING)
            assert_transition(ProcessingStatus.UPLOADING, ProcessingStatus.READY_TO_PROCESS)
            updated = current.model_copy(
                update={
                    "status": ProcessingStatus.READY_TO_PROCESS,
                    "source_video_key": source_video_key,
                    "duration_sec": duration_sec,
                    "has_audio": has_audio,
                    "frame_count": len(frames),
                    "active_job_id": active_job_id,
                    "error": None,
                    "updated_at": utc_now(),
                }
            )
            self._sessions[session_id] = updated
            self._frames[session_id] = [f.model_copy(deep=True) for f in frames]
            return updated.model_copy(deep=True)

    def get_frames(self, session_id: str) -> list[Frame]:
        with self._lock:
            return [f.model_copy(deep=True) for f in self._frames.get(session_id, [])]

    def get_steps(self, session_id: str) -> list[RecipeStep]:
        with self._lock:
            return [s.model_copy(deep=True) for s in self._steps.get(session_id, [])]

    def get_recipe_bundle(
        self, session_id: str
    ) -> tuple[Session, list[TranscriptSpan], list[Frame], list[Observation], list[RecipeStep]]:
        with self._lock:
            session = self.get_session(session_id)
            return (
                session,
                [s.model_copy(deep=True) for s in self._spans.get(session_id, [])],
                [f.model_copy(deep=True) for f in self._frames.get(session_id, [])],
                [o.model_copy(deep=True) for o in self._observations.get(session_id, [])],
                [st.model_copy(deep=True) for st in self._steps.get(session_id, [])],
            )

    def persist_recipe_result(
        self,
        *,
        session_id: str,
        expected_draft_version: int,
        new_draft_version: int,
        new_status: ProcessingStatus,
        spans: list[TranscriptSpan],
        observations: list[Observation],
        steps: list[RecipeStep],
        error: SafeError | None = None,
    ) -> None:
        with self._lock:
            current = self.get_session(session_id)
            if current.status in TERMINAL_OR_DELETING_STATUSES:
                raise SessionDeletedError(session_id, current.status)
            if current.draft_version != expected_draft_version:
                raise VersionConflictError(
                    f"Conditional write failed: expected draftVersion={expected_draft_version}, "
                    f"actual={current.draft_version}"
                )
            assert_transition(current.status, new_status)
            self._spans[session_id] = [s.model_copy(deep=True) for s in spans]
            self._observations[session_id] = [o.model_copy(deep=True) for o in observations]
            self._steps[session_id] = [st.model_copy(deep=True) for st in steps]
            self._sessions[session_id] = current.model_copy(
                update={
                    "status": new_status,
                    "draft_version": new_draft_version,
                    "active_job_id": None,
                    "error": error,
                    "updated_at": utc_now(),
                }
            )

    def save_steps_conditional(
        self,
        *,
        session_id: str,
        expected_draft_version: int,
        updated_session: Session,
        updated_steps: list[RecipeStep],
    ) -> None:
        with self._lock:
            current = self.get_session(session_id)
            if current.status in TERMINAL_OR_DELETING_STATUSES:
                raise SessionDeletedError(session_id, current.status)
            if current.draft_version != expected_draft_version:
                raise VersionConflictError(
                    f"Conditional write failed: expected draftVersion={expected_draft_version}, "
                    f"actual={current.draft_version}"
                )
            self._sessions[session_id] = updated_session.model_copy(deep=True)
            self._steps[session_id] = [s.model_copy(deep=True) for s in updated_steps]

    def save_raw_artifact(self, artifact: RawServiceArtifact) -> None:
        with self._lock:
            self._raw_artifacts.setdefault(artifact.session_id, []).append(
                artifact.model_copy(deep=True)
            )

    def get_raw_artifacts(self, session_id: str) -> list[RawServiceArtifact]:
        with self._lock:
            return [a.model_copy(deep=True) for a in self._raw_artifacts.get(session_id, [])]

    def create_job_if_absent(self, job: ProcessingJobRecord) -> bool:
        with self._lock:
            if job.job_id in self._jobs:
                return False
            self._jobs[job.job_id] = job.model_copy(deep=True)
            return True

    def get_job(self, job_id: str) -> ProcessingJobRecord | None:
        with self._lock:
            found = self._jobs.get(job_id)
            return found.model_copy(deep=True) if found is not None else None

    def update_job_status(self, job_id: str, status: str) -> None:
        with self._lock:
            if job_id in self._jobs:
                self._jobs[job_id] = self._jobs[job_id].model_copy(
                    update={"status": status, "updated_at": utc_now()}
                )

    def mark_deleted(self, session_id: str) -> Session:
        with self._lock:
            current = self.get_session(session_id)
            if current.status != ProcessingStatus.DELETED:
                assert_transition(current.status, ProcessingStatus.DELETED)
            tombstone = current.model_copy(
                update={
                    "status": ProcessingStatus.DELETED,
                    "source_video_key": None,
                    "source_url": None,
                    "attribution_text": None,
                    "active_job_id": None,
                    "error": None,
                    "deleted_at": utc_now(),
                    "updated_at": utc_now(),
                }
            )
            self._sessions[session_id] = tombstone
            return tombstone.model_copy(deep=True)

    def purge_session_records(self, session_id: str) -> None:
        with self._lock:
            self._frames[session_id] = []
            self._spans[session_id] = []
            self._observations[session_id] = []
            self._steps[session_id] = []
            self._raw_artifacts[session_id] = []


class FakeAuditLogger:
    """In-memory CloudWatch simulation enforcing privacy scrubbing on every log event."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self.events: list[dict[str, Any]] = []

    def log(self, sanitized_event: dict[str, Any]) -> None:
        safe = sanitize_log_context(sanitized_event)
        with self._lock:
            self.events.append(safe)


def make_retention_timestamp(days: int) -> datetime:
    """Compute TTL expiry timestamp."""
    return datetime.now(UTC) + timedelta(days=days)
