"""Canonical enumerations shared across P1 (frontend), P2 (AI), P3 (contracts/QA), and P4 (AWS).

Frozen at T+2 per plan.md Section 4. Do not rename or remove enum values without
a cross-team contract PR.
"""

from enum import StrEnum


class SupportedLanguage(StrEnum):
    """MVP supported primary narration languages."""

    HI_IN = "hi-IN"
    EN_IN = "en-IN"


class RightsType(StrEnum):
    """Source video rights classification required before processing."""

    OWN = "own"
    CREATOR_PERMISSION = "creator_permission"
    LICENSED = "licensed"


class ProcessingStatus(StrEnum):
    """Canonical session processing lifecycle states."""

    CREATED = "CREATED"
    UPLOADING = "UPLOADING"
    READY_TO_PROCESS = "READY_TO_PROCESS"
    TRANSCRIBING = "TRANSCRIBING"
    TRANSCRIBED = "TRANSCRIBED"
    ANALYZING = "ANALYZING"
    DRAFT_READY = "DRAFT_READY"
    REVIEW_REQUIRED = "REVIEW_REQUIRED"
    APPROVED = "APPROVED"
    EXPORTED = "EXPORTED"
    FAILED_TRANSCRIPTION = "FAILED_TRANSCRIPTION"
    FAILED_ANALYSIS = "FAILED_ANALYSIS"
    DELETING = "DELETING"
    DELETED = "DELETED"
    CLEANUP_RETRY = "CLEANUP_RETRY"


class EvidenceLabel(StrEnum):
    """Six-state speech-to-visual alignment evidence classification."""

    CORROBORATED = "CORROBORATED"
    PARTIALLY_CORROBORATED = "PARTIALLY_CORROBORATED"
    SPEECH_ONLY = "SPEECH_ONLY"
    VISUAL_ONLY = "VISUAL_ONLY"
    CONFLICT = "CONFLICT"
    UNOBSERVABLE = "UNOBSERVABLE"


class GestureClass(StrEnum):
    """Observable cooking gesture classes; never mapped to standardized volumes/weights."""

    PINCH = "PINCH"
    SMALL_SPOON = "SMALL_SPOON"
    LARGE_SPOON_LADLE = "LARGE_SPOON_LADLE"
    HANDFUL = "HANDFUL"
    POUR = "POUR"
    SPRINKLE = "SPRINKLE"
    SCOOP = "SCOOP"
    UNCLEAR = "UNCLEAR"
    NONE = "NONE"


class QuantityExactness(StrEnum):
    """Controls when numeric value and unit may be populated."""

    APPROXIMATE = "APPROXIMATE"
    SPOKEN_NONSTANDARD_VESSEL = "SPOKEN_NONSTANDARD_VESSEL"
    GESTURE_ONLY = "GESTURE_ONLY"
    MEASURED_SPOKEN = "MEASURED_SPOKEN"
    HUMAN_ENTERED = "HUMAN_ENTERED"
    UNSPECIFIED = "UNSPECIFIED"


class ReviewStatus(StrEnum):
    """Human-in-the-loop review state for a recipe step."""

    DRAFT = "DRAFT"
    NEEDS_REVIEW = "NEEDS_REVIEW"
    APPROVED = "APPROVED"
    FLAGGED = "FLAGGED"


class StepOrigin(StrEnum):
    """Distinguishes model-derived evidence steps from editor-added steps."""

    AI_GENERATED = "AI_GENERATED"
    EDITOR_ADDED = "EDITOR_ADDED"


class FrameQualityLabel(StrEnum):
    """Quality classification recorded during browser frame sampling or vision inspection."""

    GOOD = "GOOD"
    BLURRY = "BLURRY"
    DARK = "DARK"
    OCCLUDED = "OCCLUDED"
    LOW_RES = "LOW_RES"
    UNUSABLE = "UNUSABLE"


class FrameSeekStatus(StrEnum):
    """Result of browser video seek during keyframe extraction."""

    OK = "OK"
    SEEK_FALLBACK = "SEEK_FALLBACK"
    FAILED = "FAILED"


class FrameOrientation(StrEnum):
    """Normalized orientation of a video frame."""

    LANDSCAPE = "landscape"
    PORTRAIT = "portrait"
    SQUARE = "square"


class UploadAssetType(StrEnum):
    """Asset categories accepted by POST /v1/sessions/{id}/upload-url."""

    VIDEO = "VIDEO"
    FRAME = "FRAME"


class S3Prefix(StrEnum):
    """Isolated S3 object key prefixes so derived artifacts never re-trigger intake."""

    INCOMING = "incoming/"
    FRAMES = "frames/"
    TRANSCRIPTS = "transcripts/"
    EXPORTS = "exports/"


class StepPatchAction(StrEnum):
    """Supported step mutation operations on PATCH /v1/sessions/{id}/steps/{stepId}."""

    EDIT = "EDIT"
    APPROVE = "APPROVE"
    FLAG = "FLAG"
    MERGE = "MERGE"
    SPLIT = "SPLIT"
    ADD_EDITOR_STEP = "ADD_EDITOR_STEP"


class ExportFormat(StrEnum):
    """Supported private recipe export formats."""

    HTML = "html"
    MARKDOWN = "markdown"


class ErrorCode(StrEnum):
    """User-safe structured error codes exposed via GET /v1/sessions/{id} and API errors."""

    INVALID_MEDIA = "INVALID_MEDIA"
    NO_AUDIO_TRACK = "NO_AUDIO_TRACK"
    NO_USABLE_FRAMES = "NO_USABLE_FRAMES"
    UNSUPPORTED_LANGUAGE = "UNSUPPORTED_LANGUAGE"
    RIGHTS_OR_CONSENT_MISSING = "RIGHTS_OR_CONSENT_MISSING"
    PERMISSION_DENIED = "PERMISSION_DENIED"
    INVALID_STATE_TRANSITION = "INVALID_STATE_TRANSITION"
    VERSION_CONFLICT = "VERSION_CONFLICT"
    MALFORMED_MODEL_OUTPUT = "MALFORMED_MODEL_OUTPUT"
    TRANSCRIBE_FAILED = "TRANSCRIBE_FAILED"
    BEDROCK_THROTTLED = "BEDROCK_THROTTLED"
    UPSTREAM_TIMEOUT = "UPSTREAM_TIMEOUT"
    CLEANUP_FAILED = "CLEANUP_FAILED"
    NOT_FOUND = "NOT_FOUND"
    VALIDATION_ERROR = "VALIDATION_ERROR"
