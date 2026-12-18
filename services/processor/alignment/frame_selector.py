"""Select timestamped frames around an utterance and rank useful context."""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Mapping, Sequence


DEFAULT_BEFORE_WINDOW_MS = 5_000
DEFAULT_AFTER_WINDOW_MS = 8_000
DEFAULT_MAX_FRAMES = 5
_TEMPORAL_WEIGHT = 0.7
_SEMANTIC_WEIGHT = 0.3
_TOKEN = re.compile(r"[^\W_]+", re.UNICODE)


@dataclass(frozen=True, slots=True)
class RankedFrame:
    frame_key: str
    timestamp_ms: int
    temporal_distance_ms: float
    temporal_score: float
    semantic_score: float
    ranking_score: float


@dataclass(frozen=True, slots=True)
class FrameSelection:
    window_start_ms: int
    window_end_ms: int
    frames: tuple[RankedFrame, ...]


def select_frames(
    utterance_start_ms: int,
    utterance_end_ms: int,
    frame_manifest: Sequence[Mapping[str, object]],
    *,
    utterance_text: str = "",
    semantic_query_terms: Sequence[str] = (),
    frame_semantics: Mapping[str, Sequence[str] | str] | None = None,
    before_window_ms: int = DEFAULT_BEFORE_WINDOW_MS,
    after_window_ms: int = DEFAULT_AFTER_WINDOW_MS,
    max_frames: int = DEFAULT_MAX_FRAMES,
) -> FrameSelection:
    """Select frames from ``[start - 5s, end + 8s]`` by default.

    ``frame_semantics`` contains optional cached or mock descriptions keyed by
    ``frameKey``. If no descriptions are available, selection remains temporal.
    The returned score parts make that distinction inspectable by callers.
    """

    _require_timestamp(utterance_start_ms, "utterance_start_ms")
    _require_timestamp(utterance_end_ms, "utterance_end_ms")
    if utterance_end_ms < utterance_start_ms:
        raise ValueError("utterance_end_ms must be at or after utterance_start_ms")
    _require_nonnegative_integer(before_window_ms, "before_window_ms")
    _require_nonnegative_integer(after_window_ms, "after_window_ms")
    if isinstance(max_frames, bool) or not isinstance(max_frames, int) or max_frames <= 0:
        raise ValueError("max_frames must be a positive integer")
    if not isinstance(frame_manifest, Sequence) or isinstance(frame_manifest, (str, bytes)):
        raise ValueError("frame_manifest must be a sequence of frame objects")
    if frame_semantics is not None and not isinstance(frame_semantics, Mapping):
        raise ValueError("frame_semantics must be a mapping keyed by frameKey")

    if isinstance(semantic_query_terms, str):
        query_text = semantic_query_terms
    elif isinstance(semantic_query_terms, Sequence) and all(
        isinstance(term, str) for term in semantic_query_terms
    ):
        query_text = " ".join(semantic_query_terms)
    else:
        raise ValueError("semantic_query_terms must be text or a sequence of text")

    window_start_ms = max(0, utterance_start_ms - before_window_ms)
    window_end_ms = utterance_end_ms + after_window_ms
    query_terms = _tokens(query_text or utterance_text)
    semantics = frame_semantics or {}
    midpoint_ms = (utterance_start_ms + utterance_end_ms) / 2
    window_frames: list[RankedFrame] = []
    seen_keys: set[str] = set()

    for index, frame in enumerate(frame_manifest):
        if not isinstance(frame, Mapping):
            raise ValueError(f"frame_manifest[{index}] must be an object")
        frame_key = frame.get("frameKey")
        timestamp_ms = frame.get("timestampMs")
        if not isinstance(frame_key, str) or not frame_key.strip():
            raise ValueError(f"frame_manifest[{index}].frameKey must be non-empty text")
        _require_timestamp(timestamp_ms, f"frame_manifest[{index}].timestampMs")
        if frame_key in seen_keys:
            raise ValueError(f"duplicate frameKey: {frame_key}")
        seen_keys.add(frame_key)

        if not window_start_ms <= timestamp_ms <= window_end_ms:
            continue

        distance_ms = abs(timestamp_ms - midpoint_ms)
        temporal_score = 1.0 / (1.0 + distance_ms / 1_000)
        frame_terms = _tokens(_semantic_text(semantics.get(frame_key, ()), frame_key))
        semantic_score = _jaccard(query_terms, frame_terms)
        ranking_score = (
            _TEMPORAL_WEIGHT * temporal_score + _SEMANTIC_WEIGHT * semantic_score
        )
        window_frames.append(
            RankedFrame(
                frame_key=frame_key,
                timestamp_ms=timestamp_ms,
                temporal_distance_ms=distance_ms,
                temporal_score=temporal_score,
                semantic_score=semantic_score,
                ranking_score=ranking_score,
            )
        )

    ranked = sorted(
        window_frames,
        key=lambda frame: (
            -frame.ranking_score,
            frame.temporal_distance_ms,
            frame.timestamp_ms,
            frame.frame_key,
        ),
    )
    return FrameSelection(
        window_start_ms=window_start_ms,
        window_end_ms=window_end_ms,
        frames=tuple(ranked[:max_frames]),
    )


def _require_timestamp(value: object, field_name: str) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{field_name} must be a non-negative integer timestamp")


def _require_nonnegative_integer(value: object, field_name: str) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{field_name} must be a non-negative integer")


def _semantic_text(value: Sequence[str] | str, frame_key: str) -> str:
    if isinstance(value, str):
        return value
    if not isinstance(value, Sequence) or any(not isinstance(term, str) for term in value):
        raise ValueError(f"frame semantics for {frame_key} must be text or a sequence of text")
    return " ".join(value)


def _tokens(text: str) -> set[str]:
    return {token.casefold() for token in _TOKEN.findall(text)}


def _jaccard(left: set[str], right: set[str]) -> float:
    union = left | right
    return len(left & right) / len(union) if union else 0.0
