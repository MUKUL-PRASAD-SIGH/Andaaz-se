"""Turn Amazon Transcribe batch items into timestamped speech segments."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import math
import re
from typing import Any, Mapping


DEFAULT_LOW_CONFIDENCE_THRESHOLD = 0.8
DEFAULT_MAX_PAUSE_MS = 1_500
_SENTENCE_ENDING = re.compile(r"[.!?।॥](?:[\"'’”)}\]]*)$")


class TranscriptParseError(ValueError):
    """Raised when a Transcribe item cannot be represented without data loss."""


@dataclass(frozen=True, slots=True)
class TranscriptWord:
    """One recognized word with its original timing and confidence metadata."""

    text: str
    start_ms: int
    end_ms: int
    confidence: float | None
    is_low_confidence: bool
    raw_item_refs: tuple[str, ...]
    punctuation: str = ""

    @property
    def display_text(self) -> str:
        return f"{self.text}{self.punctuation}"


@dataclass(frozen=True, slots=True)
class TranscriptSegment:
    """A sentence or pause-bounded phrase; word timings remain available."""

    text: str
    start_ms: int
    end_ms: int
    language_code: str | None
    words: tuple[TranscriptWord, ...]
    raw_item_refs: tuple[str, ...]


@dataclass(slots=True)
class _PendingWord:
    text: str
    start_ms: int
    end_ms: int
    confidence: float | None
    is_low_confidence: bool
    raw_item_refs: list[str]
    punctuation: str = ""


def segment_transcribe_batch(
    payload: Mapping[str, Any],
    *,
    language_code: str | None = None,
    low_confidence_threshold: float = DEFAULT_LOW_CONFIDENCE_THRESHOLD,
    max_pause_ms: int = DEFAULT_MAX_PAUSE_MS,
) -> tuple[TranscriptSegment, ...]:
    """Segment raw Transcribe batch JSON without changing source words or timings.

    Segments end at sentence-ending punctuation or at a pause of ``max_pause_ms``.
    The threshold is an initial configurable heuristic; confidence values are also
    retained on every word so downstream review can use the original score.
    """

    if not 0.0 <= low_confidence_threshold <= 1.0:
        raise ValueError("low_confidence_threshold must be between 0 and 1")
    if max_pause_ms <= 0:
        raise ValueError("max_pause_ms must be positive")
    if not isinstance(payload, Mapping):
        raise TranscriptParseError("payload must be an object")

    results = payload.get("results")
    if not isinstance(results, Mapping):
        raise TranscriptParseError("payload.results must be an object")

    items = results.get("items")
    if not isinstance(items, list):
        raise TranscriptParseError("payload.results.items must be an array")
    if not items:
        return ()

    result_language = results.get("language_code")
    if result_language is not None and not isinstance(result_language, str):
        raise TranscriptParseError("payload.results.language_code must be a string")
    resolved_language = result_language or language_code

    completed: list[TranscriptSegment] = []
    current: list[_PendingWord] = []
    previous_start_ms: int | None = None

    def finish_segment() -> None:
        if not current:
            return

        words = tuple(
            TranscriptWord(
                text=word.text,
                start_ms=word.start_ms,
                end_ms=word.end_ms,
                confidence=word.confidence,
                is_low_confidence=word.is_low_confidence,
                raw_item_refs=tuple(word.raw_item_refs),
                punctuation=word.punctuation,
            )
            for word in current
        )
        completed.append(
            TranscriptSegment(
                text=" ".join(word.display_text for word in words),
                start_ms=words[0].start_ms,
                end_ms=words[-1].end_ms,
                language_code=resolved_language,
                words=words,
                raw_item_refs=tuple(
                    ref for word in words for ref in word.raw_item_refs
                ),
            )
        )
        current.clear()

    for item_index, raw_item in enumerate(items):
        item_ref = f"results.items[{item_index}]"
        if not isinstance(raw_item, Mapping):
            raise TranscriptParseError(f"{item_ref} must be an object")

        item_type = raw_item.get("type")
        alternatives = raw_item.get("alternatives")
        if not isinstance(alternatives, list) or not alternatives:
            raise TranscriptParseError(f"{item_ref}.alternatives must be a non-empty array")
        best = alternatives[0]
        if not isinstance(best, Mapping):
            raise TranscriptParseError(f"{item_ref}.alternatives[0] must be an object")
        content = best.get("content")
        if not isinstance(content, str) or not content:
            raise TranscriptParseError(f"{item_ref}.alternatives[0].content must be non-empty text")

        if item_type == "punctuation":
            if not current:
                raise TranscriptParseError(f"{item_ref} has punctuation without a preceding word")
            current[-1].punctuation += content
            current[-1].raw_item_refs.append(item_ref)
            if _SENTENCE_ENDING.search(current[-1].punctuation):
                finish_segment()
            continue

        if item_type != "pronunciation":
            raise TranscriptParseError(f"{item_ref}.type must be pronunciation or punctuation")

        start_ms = _seconds_to_ms(raw_item.get("start_time"), f"{item_ref}.start_time")
        end_ms = _seconds_to_ms(raw_item.get("end_time"), f"{item_ref}.end_time")
        if end_ms < start_ms:
            raise TranscriptParseError(f"{item_ref}.end_time precedes start_time")
        if previous_start_ms is not None and start_ms < previous_start_ms:
            raise TranscriptParseError(f"{item_ref}.start_time is out of order")

        confidence = _parse_confidence(best.get("confidence"), f"{item_ref}.alternatives[0].confidence")
        if current and start_ms - current[-1].end_ms >= max_pause_ms:
            finish_segment()

        current.append(
            _PendingWord(
                text=content,
                start_ms=start_ms,
                end_ms=end_ms,
                confidence=confidence,
                is_low_confidence=(
                    confidence is not None and confidence < low_confidence_threshold
                ),
                raw_item_refs=[item_ref],
            )
        )
        previous_start_ms = start_ms

    finish_segment()
    return tuple(completed)


def _seconds_to_ms(value: Any, field_name: str) -> int:
    try:
        seconds = Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise TranscriptParseError(f"{field_name} must be a numeric string or number") from None
    if not seconds.is_finite() or seconds < 0:
        raise TranscriptParseError(f"{field_name} must be a finite non-negative time")
    return int((seconds * 1000).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _parse_confidence(value: Any, field_name: str) -> float | None:
    if value is None:
        return None
    try:
        confidence = float(value)
    except (TypeError, ValueError):
        raise TranscriptParseError(f"{field_name} must be numeric when present") from None
    if not math.isfinite(confidence) or not 0.0 <= confidence <= 1.0:
        raise TranscriptParseError(f"{field_name} must be between 0 and 1")
    return confidence
