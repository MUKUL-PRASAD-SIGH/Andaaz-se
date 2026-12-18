"""Abstract adapter ports for Andaaz Se backend services.

P3 provides in-memory/local fake implementations under local_mock.
P4 implements AWS adapters (S3, DynamoDB, Transcribe, Bedrock/Strands, CloudWatch)
against these exact interfaces.
"""

from __future__ import annotations

from typing import Any, Protocol

from andaaz_shared import (
    Frame,
    Observation,
    ProcessingJobRecord,
    ProcessingStatus,
    RawServiceArtifact,
    RecipeStep,
    SafeError,
    Session,
    TranscriptSpan,
)


class ObjectStoragePort(Protocol):
    """Private object storage port enforcing isolated prefixes and scoped upload URLs."""

    def create_presigned_put_url(
        self,
        *,
        object_key: str,
        content_type: str,
        max_bytes: int,
        ttl_seconds: int = 300,
    ) -> dict[str, Any]: ...

    def put_bytes(self, key: str, data: bytes, *, content_type: str) -> None: ...

    def put_text(self, key: str, text: str, *, content_type: str = "text/plain") -> None: ...

    def exists(self, key: str) -> bool: ...

    def get_text(self, key: str) -> str: ...

    def list_session_keys(self, session_id: str) -> list[str]: ...

    def delete_session_objects(self, session_id: str) -> int: ...


class SessionRepositoryPort(Protocol):
    """Conditional-write metadata store port (DynamoDB single-table abstraction)."""

    def create_session(self, session: Session, owner_token: str) -> None: ...

    def verify_owner_token(self, session_id: str, token: str | None) -> bool: ...

    def get_session(self, session_id: str) -> Session: ...

    def update_session_status(
        self,
        session_id: str,
        new_status: ProcessingStatus,
        *,
        error: SafeError | None = None,
        active_job_id: str | None = None,
    ) -> Session: ...

    def set_upload_manifest(
        self,
        session_id: str,
        *,
        source_video_key: str,
        duration_sec: float,
        has_audio: bool,
        frames: list[Frame],
        active_job_id: str,
    ) -> Session: ...

    def get_frames(self, session_id: str) -> list[Frame]: ...

    def get_steps(self, session_id: str) -> list[RecipeStep]: ...

    def get_recipe_bundle(
        self, session_id: str
    ) -> tuple[Session, list[TranscriptSpan], list[Frame], list[Observation], list[RecipeStep]]: ...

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
    ) -> None: ...

    def save_steps_conditional(
        self,
        *,
        session_id: str,
        expected_draft_version: int,
        updated_session: Session,
        updated_steps: list[RecipeStep],
    ) -> None: ...

    def save_raw_artifact(self, artifact: RawServiceArtifact) -> None: ...

    def get_raw_artifacts(self, session_id: str) -> list[RawServiceArtifact]: ...

    def create_job_if_absent(self, job: ProcessingJobRecord) -> bool: ...

    def get_job(self, job_id: str) -> ProcessingJobRecord | None: ...

    def update_job_status(self, job_id: str, status: str) -> None: ...

    def mark_deleted(self, session_id: str) -> Session: ...

    def purge_session_records(self, session_id: str) -> None: ...


class AuditLogPort(Protocol):
    """Privacy-safe structured operational log sink."""

    def log(self, sanitized_event: dict[str, Any]) -> None: ...
