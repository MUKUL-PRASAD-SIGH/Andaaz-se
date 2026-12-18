"""State machine transition, retry policy, backoff, and idempotency key tests."""

from __future__ import annotations

import pytest

from andaaz_shared import (
    ALLOWED_TRANSITIONS,
    NON_RETRYABLE_ERROR_CODES,
    RETRYABLE_ERROR_CODES,
    STAGE_PROGRESS_MAP,
    ErrorCode,
    InvalidStateTransitionError,
    ProcessingStatus,
    assert_transition,
    build_backoff_delay_ms,
    build_idempotent_job_id,
    can_transition,
    is_error_retryable,
)


def test_happy_path_full_lifecycle_transitions() -> None:
    path = [
        ProcessingStatus.CREATED,
        ProcessingStatus.UPLOADING,
        ProcessingStatus.READY_TO_PROCESS,
        ProcessingStatus.TRANSCRIBING,
        ProcessingStatus.TRANSCRIBED,
        ProcessingStatus.ANALYZING,
        ProcessingStatus.DRAFT_READY,
        ProcessingStatus.REVIEW_REQUIRED,
        ProcessingStatus.APPROVED,
        ProcessingStatus.EXPORTED,
        ProcessingStatus.DELETING,
        ProcessingStatus.DELETED,
    ]
    for cur, nxt in zip(path, path[1:], strict=False):
        assert can_transition(cur, nxt)
        assert assert_transition(cur, nxt) == nxt


def test_deleted_is_strictly_terminal() -> None:
    assert ALLOWED_TRANSITIONS[ProcessingStatus.DELETED] == frozenset()
    for status in ProcessingStatus:
        assert not can_transition(ProcessingStatus.DELETED, status)
        with pytest.raises(InvalidStateTransitionError):
            assert_transition(ProcessingStatus.DELETED, status)


def test_illegal_skip_transitions_are_rejected() -> None:
    illegal_pairs = [
        (ProcessingStatus.CREATED, ProcessingStatus.APPROVED),
        (ProcessingStatus.CREATED, ProcessingStatus.TRANSCRIBING),
        (ProcessingStatus.UPLOADING, ProcessingStatus.EXPORTED),
        (ProcessingStatus.TRANSCRIBING, ProcessingStatus.APPROVED),
        (ProcessingStatus.APPROVED, ProcessingStatus.CREATED),
        (ProcessingStatus.FAILED_TRANSCRIPTION, ProcessingStatus.EXPORTED),
    ]
    for cur, nxt in illegal_pairs:
        assert not can_transition(cur, nxt)
        with pytest.raises(InvalidStateTransitionError):
            assert_transition(cur, nxt)


def test_retry_and_cleanup_recovery_transitions() -> None:
    assert can_transition(ProcessingStatus.FAILED_TRANSCRIPTION, ProcessingStatus.TRANSCRIBING)
    assert can_transition(ProcessingStatus.FAILED_ANALYSIS, ProcessingStatus.ANALYZING)
    assert can_transition(ProcessingStatus.DELETING, ProcessingStatus.CLEANUP_RETRY)
    assert can_transition(ProcessingStatus.CLEANUP_RETRY, ProcessingStatus.DELETED)


def test_error_code_retryability_partition_is_complete() -> None:
    all_codes = set(ErrorCode)
    assert RETRYABLE_ERROR_CODES.isdisjoint(NON_RETRYABLE_ERROR_CODES)
    assert all_codes == RETRYABLE_ERROR_CODES | NON_RETRYABLE_ERROR_CODES
    for code in RETRYABLE_ERROR_CODES:
        assert is_error_retryable(code)
    for code in NON_RETRYABLE_ERROR_CODES:
        assert not is_error_retryable(code)


def test_stage_progress_map_covers_all_statuses() -> None:
    assert set(STAGE_PROGRESS_MAP.keys()) == set(ProcessingStatus)
    assert STAGE_PROGRESS_MAP[ProcessingStatus.EXPORTED] == 100
    assert STAGE_PROGRESS_MAP[ProcessingStatus.DELETED] == 0


def test_idempotent_job_id_and_bounded_backoff() -> None:
    job1 = build_idempotent_job_id("sess-123", ProcessingStatus.ANALYZING, 1)
    job2 = build_idempotent_job_id("sess-123", ProcessingStatus.ANALYZING, 1)
    job_retry = build_idempotent_job_id("sess-123", ProcessingStatus.ANALYZING, 2)
    assert job1 == job2 == "sess-123:ANALYZING:attempt-1"
    assert job_retry != job1

    with pytest.raises(ValueError):
        build_idempotent_job_id("", ProcessingStatus.ANALYZING, 1)
    with pytest.raises(ValueError):
        build_idempotent_job_id("sess-123", ProcessingStatus.ANALYZING, 0)

    assert build_backoff_delay_ms(1, base_ms=500, cap_ms=10_000, jitter_ms=0) == 500
    assert build_backoff_delay_ms(2, base_ms=500, cap_ms=10_000, jitter_ms=0) == 1000
    assert build_backoff_delay_ms(10, base_ms=500, cap_ms=10_000, jitter_ms=500) == 10_000
