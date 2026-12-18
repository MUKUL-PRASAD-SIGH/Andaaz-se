"""Canonical Pydantic v2 domain schemas for Andaaz Se.

These models define the shared data spine for sessions, frames, transcripts,
visual observations, quantities, recipe steps, and raw-vs-derived audit records.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .enums import (
    ErrorCode,
    EvidenceLabel,
    FrameOrientation,
    FrameQualityLabel,
    FrameSeekStatus,
    GestureClass,
    ProcessingStatus,
    QuantityExactness,
    ReviewStatus,
    RightsType,
    StepOrigin,
    SupportedLanguage,
)

MAX_CLIP_DURATION_SEC = 120.0
MIN_CLIP_DURATION_SEC = 1.0
MAX_FRAMES_PER_SESSION = 50
LOW_CONFIDENCE_THRESHOLD = 0.70

APPROXIMATE_QUANTIFIER_PATTERNS = (
    "thoda sa",
    "thodi si",
    "thode se",
    "zara sa",
    "zara si",
    "halka sa",
    "mutthi bhar",
    "chutki bhar",
    "swaad anusar",
    "swad anusar",
    "andaaze se",
    "andaze se",
    "a little",
    "a bit",
    "some ",
    "pinch",
    "handful",
    "to taste",
    "as needed",
    "approx",
)

NONSTANDARD_VESSEL_PATTERNS = (
    "chammach",
    "chamach",
    "spoon",
    "katori",
    "katore",
    "cup ",
    "glass",
    "gilas",
    "ladle",
    "karchi",
    "mutthi",
)


def utc_now() -> datetime:
    """Return timezone-aware current UTC timestamp."""
    return datetime.now(UTC)


class CamelBaseModel(BaseModel):
    """Base schema supporting camelCase JSON wire payloads and Python snake_case access."""

    model_config = ConfigDict(
        populate_by_name=True,
        extra="forbid",
        str_strip_whitespace=True,
    )

    def to_wire(self) -> dict[str, Any]:
        """Serialize to canonical camelCase JSON-compatible dictionary."""
        return self.model_dump(by_alias=True, mode="json")


class SafeError(CamelBaseModel):
    """User-safe error descriptor containing no raw transcript, media, or secret data."""

    code: ErrorCode
    message: str = Field(min_length=1, max_length=500)
    retryable: bool
    stage: ProcessingStatus | None = None
    occurred_at: datetime = Field(default_factory=utc_now, alias="occurredAt")


class Session(CamelBaseModel):
    """Primary recipe processing session record."""

    session_id: str = Field(alias="sessionId", min_length=4, max_length=128)
    owner_id: str = Field(alias="ownerId", min_length=3, max_length=128)
    status: ProcessingStatus = ProcessingStatus.CREATED
    language_code: SupportedLanguage = Field(alias="languageCode")
    source_video_key: str | None = Field(default=None, alias="sourceVideoKey")
    duration_sec: float | None = Field(default=None, alias="durationSec", ge=0.0)
    rights_type: RightsType = Field(alias="rightsType")
    source_url: str | None = Field(default=None, alias="sourceUrl", max_length=1000)
    attribution_text: str | None = Field(default=None, alias="attributionText", max_length=500)
    consent_confirmed: bool = Field(alias="consentConfirmed")
    created_at: datetime = Field(default_factory=utc_now, alias="createdAt")
    updated_at: datetime = Field(default_factory=utc_now, alias="updatedAt")
    retention_until: datetime = Field(alias="retentionUntil")
    active_job_id: str | None = Field(default=None, alias="activeJobId")
    draft_version: int = Field(default=0, alias="draftVersion", ge=0)
    frame_count: int = Field(default=0, alias="frameCount", ge=0, le=MAX_FRAMES_PER_SESSION)
    has_audio: bool | None = Field(default=None, alias="hasAudio")
    error: SafeError | None = None
    deleted_at: datetime | None = Field(default=None, alias="deletedAt")


class Frame(CamelBaseModel):
    """Browser-sampled timestamped JPEG frame entry."""

    timestamp_ms: int = Field(alias="timestampMs", ge=0)
    frame_key: str = Field(alias="frameKey", min_length=5, max_length=512)
    width: int = Field(gt=0, le=4096)
    height: int = Field(gt=0, le=4096)
    quality_label: FrameQualityLabel = Field(alias="qualityLabel")
    checksum: str = Field(min_length=8, max_length=128)
    orientation: FrameOrientation | None = None
    seek_status: FrameSeekStatus = Field(default=FrameSeekStatus.OK, alias="seekStatus")

    @model_validator(mode="after")
    def validate_frame_key_prefix(self) -> Frame:
        if not self.frame_key.startswith("frames/"):
            raise ValueError("frameKey must live under the isolated 'frames/' prefix")
        return self


class TranscriptWord(CamelBaseModel):
    """Word-level timing and confidence preserved verbatim from Amazon Transcribe."""

    word: str = Field(min_length=1, max_length=200)
    start_ms: int = Field(alias="startMs", ge=0)
    end_ms: int = Field(alias="endMs", ge=0)
    confidence: float = Field(ge=0.0, le=1.0)
    is_low_confidence: bool = Field(alias="isLowConfidence")
    raw_item_ref: str = Field(alias="rawItemRef", min_length=1, max_length=200)

    @model_validator(mode="after")
    def validate_word_window(self) -> TranscriptWord:
        if self.end_ms < self.start_ms:
            raise ValueError("TranscriptWord endMs must be >= startMs")
        return self


class TranscriptSpan(CamelBaseModel):
    """Utterance-level spoken segment linked to raw Transcribe items."""

    span_id: str = Field(alias="spanId", min_length=2, max_length=128)
    text: str = Field(min_length=1, max_length=2000)
    start_ms: int = Field(alias="startMs", ge=0)
    end_ms: int = Field(alias="endMs", ge=0)
    word_confidence: float = Field(alias="wordConfidence", ge=0.0, le=1.0)
    language_code: SupportedLanguage = Field(alias="languageCode")
    raw_item_ref: str = Field(alias="rawItemRef", min_length=1, max_length=256)
    words: list[TranscriptWord] = Field(default_factory=list)
    has_low_confidence_words: bool = Field(default=False, alias="hasLowConfidenceWords")

    @model_validator(mode="after")
    def validate_span_window(self) -> TranscriptSpan:
        if self.end_ms < self.start_ms:
            raise ValueError("TranscriptSpan endMs must be >= startMs")
        return self


class Observation(CamelBaseModel):
    """Factual visual evidence extracted from selected timestamped frames."""

    observation_id: str = Field(alias="observationId", min_length=2, max_length=128)
    frame_refs: list[str] = Field(alias="frameRefs", min_length=1)
    visible_ingredients: list[str] = Field(default_factory=list, alias="visibleIngredients")
    visible_action: str | None = Field(default=None, alias="visibleAction", max_length=500)
    texture_cue: str | None = Field(default=None, alias="textureCue", max_length=300)
    gesture_class: GestureClass = Field(default=GestureClass.NONE, alias="gestureClass")
    limitations: list[str] = Field(default_factory=list)
    timestamp_window_start_ms: int = Field(alias="timestampWindowStartMs", ge=0)
    timestamp_window_end_ms: int = Field(alias="timestampWindowEndMs", ge=0)
    raw_model_output_ref: str | None = Field(default=None, alias="rawModelOutputRef")

    @model_validator(mode="after")
    def validate_observation_window(self) -> Observation:
        if self.timestamp_window_end_ms < self.timestamp_window_start_ms:
            raise ValueError("Observation timestampWindowEndMs must be >= timestampWindowStartMs")
        for ref in self.frame_refs:
            if not ref.startswith("frames/"):
                raise ValueError("Observation frameRefs must use 'frames/' keys")
        return self


class Quantity(CamelBaseModel):
    """Truthful quantity representation enforcing no ungrounded numeric conversions."""

    spoken_text: str | None = Field(default=None, alias="spokenText", max_length=200)
    normalized_value: float | None = Field(default=None, alias="normalizedValue", gt=0.0)
    unit: str | None = Field(default=None, max_length=64)
    exactness: QuantityExactness = QuantityExactness.UNSPECIFIED

    @model_validator(mode="after")
    def validate_quantity_policy(self) -> Quantity:
        if self.exactness in (QuantityExactness.MEASURED_SPOKEN, QuantityExactness.HUMAN_ENTERED):
            if self.normalized_value is None or not self.unit:
                raise ValueError(
                    "MEASURED_SPOKEN and HUMAN_ENTERED quantities require "
                    "both normalizedValue and unit"
                )
        else:
            if self.normalized_value is not None or self.unit is not None:
                raise ValueError(
                    f"Exactness {self.exactness.value} must keep normalizedValue=null and unit=null"
                )
        return self


class RecipeStep(CamelBaseModel):
    """Evidence-linked, versioned recipe instruction step."""

    step_id: str = Field(alias="stepId", min_length=2, max_length=128)
    order: int = Field(ge=1)
    instruction: str = Field(min_length=1, max_length=2000)
    source_language_quote: str | None = Field(
        default=None, alias="sourceLanguageQuote", max_length=2000
    )
    transcript_refs: list[str] = Field(default_factory=list, alias="transcriptRefs")
    frame_refs: list[str] = Field(default_factory=list, alias="frameRefs")
    observation_refs: list[str] = Field(default_factory=list, alias="observationRefs")
    evidence_label: EvidenceLabel = Field(alias="evidenceLabel")
    evidence_reason: str = Field(alias="evidenceReason", min_length=1, max_length=500)
    quantity: Quantity = Field(default_factory=Quantity)
    cue: str | None = Field(default=None, max_length=400)
    gesture_class: GestureClass | None = Field(default=None, alias="gestureClass")
    start_ms: int | None = Field(default=None, alias="startMs", ge=0)
    end_ms: int | None = Field(default=None, alias="endMs", ge=0)
    review_status: ReviewStatus = Field(default=ReviewStatus.DRAFT, alias="reviewStatus")
    origin: StepOrigin = StepOrigin.AI_GENERATED
    version: int = Field(default=1, ge=1)
    is_flagged: bool = Field(default=False, alias="isFlagged")
    flag_reason: str | None = Field(default=None, alias="flagReason", max_length=400)
    merged_from_step_ids: list[str] = Field(default_factory=list, alias="mergedFromStepIds")
    split_from_step_id: str | None = Field(default=None, alias="splitFromStepId")
    last_edited_by: str = Field(default="AI", alias="lastEditedBy")
    updated_at: datetime = Field(default_factory=utc_now, alias="updatedAt")

    @model_validator(mode="after")
    def validate_step_bounds(self) -> RecipeStep:
        if self.start_ms is not None and self.end_ms is not None and self.end_ms < self.start_ms:
            raise ValueError("RecipeStep endMs must be >= startMs")
        return self


class RawServiceArtifact(CamelBaseModel):
    """Auditable storage record separating raw Transcribe/Bedrock payloads from UI state."""

    artifact_id: str = Field(alias="artifactId", min_length=2, max_length=128)
    session_id: str = Field(alias="sessionId", min_length=4, max_length=128)
    service: str = Field(min_length=2, max_length=64)
    storage_key: str = Field(alias="storageKey", min_length=5, max_length=512)
    job_id: str | None = Field(default=None, alias="jobId")
    attempt: int = Field(default=1, ge=1)
    created_at: datetime = Field(default_factory=utc_now, alias="createdAt")
    schema_valid: bool = Field(default=True, alias="schemaValid")
    raw_payload_sha256: str = Field(alias="rawPayloadSha256", min_length=16, max_length=128)


class RecipeDocument(CamelBaseModel):
    """Derived recipe payload returned by GET /v1/sessions/{id}/recipe."""

    session_id: str = Field(alias="sessionId")
    status: ProcessingStatus
    language_code: SupportedLanguage = Field(alias="languageCode")
    draft_version: int = Field(alias="draftVersion", ge=0)
    attribution_text: str | None = Field(default=None, alias="attributionText")
    rights_type: RightsType = Field(alias="rightsType")
    transcript_spans: list[TranscriptSpan] = Field(default_factory=list, alias="transcriptSpans")
    frames: list[Frame] = Field(default_factory=list)
    observations: list[Observation] = Field(default_factory=list)
    steps: list[RecipeStep] = Field(default_factory=list)
    unverified_notice: str = Field(
        default=(
            "AI draft grounded in video/speech evidence. Review uncertain steps before cooking."
        ),
        alias="unverifiedNotice",
    )


class ProcessingJobRecord(CamelBaseModel):
    """Idempotent background job tracker keyed deterministically by sessionId + stage + attempt."""

    job_id: str = Field(alias="jobId", min_length=4, max_length=256)
    session_id: str = Field(alias="sessionId")
    stage: ProcessingStatus
    attempt: int = Field(ge=1)
    status: str = Field(pattern="^(PENDING|RUNNING|SUCCEEDED|FAILED|CANCELLED)$")
    target_draft_version: int = Field(default=0, alias="targetDraftVersion", ge=0)
    created_at: datetime = Field(default_factory=utc_now, alias="createdAt")
    updated_at: datetime = Field(default_factory=utc_now, alias="updatedAt")
