"""Frozen HTTP API request and response models for the 7 Andaaz Se endpoints."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import Field, model_validator

from .enums import (
    EvidenceLabel,
    ProcessingStatus,
    RightsType,
    StepPatchAction,
    SupportedLanguage,
    UploadAssetType,
)
from .models import (
    MAX_CLIP_DURATION_SEC,
    MAX_FRAMES_PER_SESSION,
    MIN_CLIP_DURATION_SEC,
    CamelBaseModel,
    Frame,
    Quantity,
    RecipeDocument,
    RecipeStep,
    SafeError,
)


class CreateSessionRequest(CamelBaseModel):
    """POST /v1/sessions request payload."""

    language_code: str = Field(alias="languageCode", min_length=2, max_length=20)
    rights_type: RightsType = Field(alias="rightsType")
    consent_confirmed: bool = Field(alias="consentConfirmed")
    source_url: str | None = Field(default=None, alias="sourceUrl", max_length=1000)
    attribution_text: str | None = Field(default=None, alias="attributionText", max_length=500)
    retention_days: int = Field(default=30, alias="retentionDays", ge=1, le=90)


class CreateSessionResponse(CamelBaseModel):
    """POST /v1/sessions response payload."""

    session_id: str = Field(alias="sessionId")
    owner_token: str = Field(alias="ownerToken")
    status: ProcessingStatus
    language_code: SupportedLanguage = Field(alias="languageCode")
    retention_until: datetime = Field(alias="retentionUntil")
    created_at: datetime = Field(alias="createdAt")


class UploadUrlRequest(CamelBaseModel):
    """POST /v1/sessions/{id}/upload-url request payload."""

    asset_type: UploadAssetType = Field(alias="assetType")
    file_name: str = Field(alias="fileName", min_length=1, max_length=180)
    content_type: Literal["video/mp4", "image/jpeg"] = Field(alias="contentType")
    content_length_bytes: int = Field(alias="contentLengthBytes", gt=0, le=250_000_000)
    timestamp_ms: int | None = Field(default=None, alias="timestampMs", ge=0)

    @model_validator(mode="after")
    def validate_asset_mime(self) -> UploadUrlRequest:
        if self.asset_type == UploadAssetType.VIDEO and self.content_type != "video/mp4":
            raise ValueError("VIDEO upload-url requests require contentType='video/mp4'")
        if self.asset_type == UploadAssetType.FRAME:
            if self.content_type != "image/jpeg":
                raise ValueError("FRAME upload-url requests require contentType='image/jpeg'")
            if self.timestamp_ms is None:
                raise ValueError("FRAME upload-url requests require timestampMs")
        return self


class UploadUrlResponse(CamelBaseModel):
    """POST /v1/sessions/{id}/upload-url short-lived object-scoped presigned URL."""

    object_key: str = Field(alias="objectKey")
    upload_url: str = Field(alias="uploadUrl")
    method: Literal["PUT"] = "PUT"
    expires_at: datetime = Field(alias="expiresAt")
    required_headers: dict[str, str] = Field(default_factory=dict, alias="requiredHeaders")


class CompleteUploadRequest(CamelBaseModel):
    """POST /v1/sessions/{id}/complete request payload with frame manifest."""

    source_video_key: str = Field(alias="sourceVideoKey", min_length=5, max_length=512)
    duration_sec: float = Field(alias="durationSec", gt=0.0)
    has_audio: bool = Field(default=True, alias="hasAudio")
    frames: list[Frame] = Field(default_factory=list, max_length=MAX_FRAMES_PER_SESSION)

    @model_validator(mode="after")
    def validate_complete_payload(self) -> CompleteUploadRequest:
        if not self.source_video_key.startswith("incoming/"):
            raise ValueError("sourceVideoKey must live under the 'incoming/' S3 prefix")
        if self.duration_sec < MIN_CLIP_DURATION_SEC or self.duration_sec > MAX_CLIP_DURATION_SEC:
            raise ValueError(
                f"durationSec must be between {MIN_CLIP_DURATION_SEC} "
                f"and {MAX_CLIP_DURATION_SEC} seconds"
            )
        return self


class CompleteUploadResponse(CamelBaseModel):
    """POST /v1/sessions/{id}/complete response payload."""

    session_id: str = Field(alias="sessionId")
    status: ProcessingStatus
    job_id: str = Field(alias="jobId")
    accepted_frame_count: int = Field(alias="acceptedFrameCount", ge=0)


class SessionStatusResponse(CamelBaseModel):
    """GET /v1/sessions/{id} response payload."""

    session_id: str = Field(alias="sessionId")
    status: ProcessingStatus
    stage_progress_pct: int = Field(alias="stageProgressPct", ge=0, le=100)
    language_code: SupportedLanguage = Field(alias="languageCode")
    rights_type: RightsType = Field(alias="rightsType")
    attribution_text: str | None = Field(default=None, alias="attributionText")
    consent_confirmed: bool = Field(alias="consentConfirmed")
    duration_sec: float | None = Field(default=None, alias="durationSec")
    frame_count: int = Field(alias="frameCount", ge=0)
    draft_version: int = Field(alias="draftVersion", ge=0)
    active_job_id: str | None = Field(default=None, alias="activeJobId")
    error: SafeError | None = None
    created_at: datetime = Field(alias="createdAt")
    updated_at: datetime = Field(alias="updatedAt")
    retention_until: datetime = Field(alias="retentionUntil")


class PatchStepRequest(CamelBaseModel):
    """PATCH /v1/sessions/{id}/steps/{stepId} request payload with optimistic concurrency."""

    action: StepPatchAction = StepPatchAction.EDIT
    expected_version: int = Field(alias="expectedVersion", ge=1)
    instruction: str | None = Field(default=None, min_length=1, max_length=2000)
    quantity: Quantity | None = None
    cue: str | None = Field(default=None, max_length=400)
    evidence_label: EvidenceLabel | None = Field(default=None, alias="evidenceLabel")
    flag_reason: str | None = Field(default=None, alias="flagReason", max_length=400)
    merge_target_step_ids: list[str] = Field(default_factory=list, alias="mergeTargetStepIds")
    split_instructions: list[str] = Field(default_factory=list, alias="splitInstructions")

    @model_validator(mode="after")
    def validate_action_fields(self) -> PatchStepRequest:
        if self.action == StepPatchAction.FLAG and not self.flag_reason:
            raise ValueError("FLAG action requires flagReason")
        if self.action == StepPatchAction.MERGE and not self.merge_target_step_ids:
            raise ValueError("MERGE action requires at least one mergeTargetStepIds entry")
        if self.action == StepPatchAction.SPLIT:
            cleaned_splits = [item.strip() for item in self.split_instructions if item.strip()]
            if len(cleaned_splits) < 2:
                raise ValueError("SPLIT action requires at least two non-empty splitInstructions")
            self.split_instructions = cleaned_splits
        if self.action == StepPatchAction.ADD_EDITOR_STEP and not (
            self.instruction and self.instruction.strip()
        ):
            raise ValueError("ADD_EDITOR_STEP action requires non-empty instruction")
        return self


class PatchStepResponse(CamelBaseModel):
    """PATCH /v1/sessions/{id}/steps/{stepId} response payload."""

    session_id: str = Field(alias="sessionId")
    draft_version: int = Field(alias="draftVersion", ge=1)
    session_status: ProcessingStatus = Field(alias="sessionStatus")
    updated_steps: list[RecipeStep] = Field(alias="updatedSteps")


class DeleteSessionResponse(CamelBaseModel):
    """DELETE /v1/sessions/{id} response payload."""

    session_id: str = Field(alias="sessionId")
    status: ProcessingStatus
    deleted_objects_count: int = Field(alias="deletedObjectsCount", ge=0)
    message: str


class ApiErrorResponse(CamelBaseModel):
    """Uniform safe error envelope returned on 4xx/5xx API responses."""

    error: SafeError


GetRecipeResponse = RecipeDocument
