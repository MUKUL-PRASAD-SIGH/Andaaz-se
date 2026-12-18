"""Canonical session processing state machine, transition rules, and idempotency helpers."""

from __future__ import annotations

from .enums import ErrorCode, ProcessingStatus

ALLOWED_TRANSITIONS: dict[ProcessingStatus, frozenset[ProcessingStatus]] = {
    ProcessingStatus.CREATED: frozenset(
        {
            ProcessingStatus.UPLOADING,
            ProcessingStatus.DELETING,
        }
    ),
    ProcessingStatus.UPLOADING: frozenset(
        {
            ProcessingStatus.UPLOADING,
            ProcessingStatus.READY_TO_PROCESS,
            ProcessingStatus.DELETING,
        }
    ),
    ProcessingStatus.READY_TO_PROCESS: frozenset(
        {
            ProcessingStatus.TRANSCRIBING,
            ProcessingStatus.ANALYZING,
            ProcessingStatus.FAILED_TRANSCRIPTION,
            ProcessingStatus.DELETING,
        }
    ),
    ProcessingStatus.TRANSCRIBING: frozenset(
        {
            ProcessingStatus.TRANSCRIBED,
            ProcessingStatus.FAILED_TRANSCRIPTION,
            ProcessingStatus.DELETING,
        }
    ),
    ProcessingStatus.TRANSCRIBED: frozenset(
        {
            ProcessingStatus.ANALYZING,
            ProcessingStatus.FAILED_ANALYSIS,
            ProcessingStatus.DELETING,
        }
    ),
    ProcessingStatus.ANALYZING: frozenset(
        {
            ProcessingStatus.DRAFT_READY,
            ProcessingStatus.REVIEW_REQUIRED,
            ProcessingStatus.APPROVED,
            ProcessingStatus.FAILED_ANALYSIS,
            ProcessingStatus.DELETING,
        }
    ),
    ProcessingStatus.DRAFT_READY: frozenset(
        {
            ProcessingStatus.REVIEW_REQUIRED,
            ProcessingStatus.APPROVED,
            ProcessingStatus.ANALYZING,
            ProcessingStatus.DELETING,
        }
    ),
    ProcessingStatus.REVIEW_REQUIRED: frozenset(
        {
            ProcessingStatus.DRAFT_READY,
            ProcessingStatus.REVIEW_REQUIRED,
            ProcessingStatus.APPROVED,
            ProcessingStatus.ANALYZING,
            ProcessingStatus.DELETING,
        }
    ),
    ProcessingStatus.APPROVED: frozenset(
        {
            ProcessingStatus.REVIEW_REQUIRED,
            ProcessingStatus.APPROVED,
            ProcessingStatus.EXPORTED,
            ProcessingStatus.DELETING,
        }
    ),
    ProcessingStatus.EXPORTED: frozenset(
        {
            ProcessingStatus.APPROVED,
            ProcessingStatus.REVIEW_REQUIRED,
            ProcessingStatus.EXPORTED,
            ProcessingStatus.DELETING,
        }
    ),
    ProcessingStatus.FAILED_TRANSCRIPTION: frozenset(
        {
            ProcessingStatus.TRANSCRIBING,
            ProcessingStatus.READY_TO_PROCESS,
            ProcessingStatus.DELETING,
        }
    ),
    ProcessingStatus.FAILED_ANALYSIS: frozenset(
        {
            ProcessingStatus.ANALYZING,
            ProcessingStatus.TRANSCRIBED,
            ProcessingStatus.DELETING,
        }
    ),
    ProcessingStatus.DELETING: frozenset(
        {
            ProcessingStatus.DELETED,
            ProcessingStatus.CLEANUP_RETRY,
        }
    ),
    ProcessingStatus.CLEANUP_RETRY: frozenset(
        {
            ProcessingStatus.DELETING,
            ProcessingStatus.DELETED,
            ProcessingStatus.CLEANUP_RETRY,
        }
    ),
    ProcessingStatus.DELETED: frozenset(),
}

TERMINAL_OR_DELETING_STATUSES: frozenset[ProcessingStatus] = frozenset(
    {
        ProcessingStatus.DELETING,
        ProcessingStatus.DELETED,
        ProcessingStatus.CLEANUP_RETRY,
    }
)

RETRYABLE_ERROR_CODES: frozenset[ErrorCode] = frozenset(
    {
        ErrorCode.MALFORMED_MODEL_OUTPUT,
        ErrorCode.TRANSCRIBE_FAILED,
        ErrorCode.BEDROCK_THROTTLED,
        ErrorCode.UPSTREAM_TIMEOUT,
        ErrorCode.CLEANUP_FAILED,
    }
)

NON_RETRYABLE_ERROR_CODES: frozenset[ErrorCode] = frozenset(
    {
        ErrorCode.INVALID_MEDIA,
        ErrorCode.NO_AUDIO_TRACK,
        ErrorCode.NO_USABLE_FRAMES,
        ErrorCode.UNSUPPORTED_LANGUAGE,
        ErrorCode.RIGHTS_OR_CONSENT_MISSING,
        ErrorCode.PERMISSION_DENIED,
        ErrorCode.INVALID_STATE_TRANSITION,
        ErrorCode.VERSION_CONFLICT,
        ErrorCode.NOT_FOUND,
        ErrorCode.VALIDATION_ERROR,
    }
)

STAGE_PROGRESS_MAP: dict[ProcessingStatus, int] = {
    ProcessingStatus.CREATED: 5,
    ProcessingStatus.UPLOADING: 15,
    ProcessingStatus.READY_TO_PROCESS: 25,
    ProcessingStatus.TRANSCRIBING: 45,
    ProcessingStatus.TRANSCRIBED: 60,
    ProcessingStatus.ANALYZING: 80,
    ProcessingStatus.DRAFT_READY: 90,
    ProcessingStatus.REVIEW_REQUIRED: 90,
    ProcessingStatus.APPROVED: 95,
    ProcessingStatus.EXPORTED: 100,
    ProcessingStatus.FAILED_TRANSCRIPTION: 45,
    ProcessingStatus.FAILED_ANALYSIS: 80,
    ProcessingStatus.DELETING: 0,
    ProcessingStatus.DELETED: 0,
    ProcessingStatus.CLEANUP_RETRY: 0,
}


class InvalidStateTransitionError(ValueError):
    """Raised when an operation attempts an illegal processing status transition."""

    def __init__(self, current: ProcessingStatus, target: ProcessingStatus) -> None:
        self.current = current
        self.target = target
        super().__init__(f"Illegal transition from {current.value} to {target.value}")


def can_transition(current: ProcessingStatus, target: ProcessingStatus) -> bool:
    """Return True if transitioning from `current` to `target` is valid."""
    return target in ALLOWED_TRANSITIONS[current]


def assert_transition(current: ProcessingStatus, target: ProcessingStatus) -> ProcessingStatus:
    """Validate state transition and return `target` or raise InvalidStateTransitionError."""
    if not can_transition(current, target):
        raise InvalidStateTransitionError(current, target)
    return target


def is_error_retryable(code: ErrorCode) -> bool:
    """Determine whether an error code permits bounded automatic retry."""
    return code in RETRYABLE_ERROR_CODES


def build_idempotent_job_id(session_id: str, stage: ProcessingStatus, attempt: int) -> str:
    """Create deterministic job key from sessionId + stage + attempt."""
    if attempt < 1:
        raise ValueError("attempt must be >= 1")
    clean_session = session_id.strip()
    if not clean_session:
        raise ValueError("session_id must be non-empty")
    return f"{clean_session}:{stage.value}:attempt-{attempt}"


def build_backoff_delay_ms(
    attempt: int, base_ms: int = 500, cap_ms: int = 30_000, jitter_ms: int = 0
) -> int:
    """Compute bounded exponential backoff delay in milliseconds."""
    if attempt < 1:
        raise ValueError("attempt must be >= 1")
    raw = min(cap_ms, base_ms * (2 ** (attempt - 1)))
    return min(cap_ms, raw + max(0, jitter_ms))
