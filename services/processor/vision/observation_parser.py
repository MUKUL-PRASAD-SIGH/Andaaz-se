"""Validate model-produced frame observations into typed P2 records."""

from __future__ import annotations

from dataclasses import dataclass
import json
from typing import Any, Mapping

from services.processor.types import GestureClass


_REQUIRED_FIELDS = {
    "visibleIngredients",
    "visibleContainers",
    "visibleAction",
    "textureCues",
    "gestureClass",
    "limitations",
}


class ObservationParseError(ValueError):
    """Raised when a vision response does not match the P2 observation shape."""


@dataclass(frozen=True, slots=True)
class FrameObservation:
    """Validated observations bound to trusted frame metadata from the caller."""

    frame_key: str
    timestamp_ms: int
    visible_ingredients: tuple[str, ...]
    visible_containers: tuple[str, ...]
    visible_action: str | None
    texture_cues: tuple[str, ...]
    gesture_class: GestureClass
    limitations: tuple[str, ...]


def parse_observation(
    model_output: str | Mapping[str, Any],
    *,
    frame_key: str,
    timestamp_ms: int,
) -> FrameObservation:
    """Parse strict JSON and bind it to frame identity supplied outside the model."""

    if not isinstance(frame_key, str) or not frame_key.strip():
        raise ValueError("frame_key must be non-empty text")
    if isinstance(timestamp_ms, bool) or not isinstance(timestamp_ms, int) or timestamp_ms < 0:
        raise ValueError("timestamp_ms must be a non-negative integer")

    if isinstance(model_output, str):
        try:
            payload = json.loads(model_output)
        except json.JSONDecodeError as exc:
            raise ObservationParseError(f"model output is not valid JSON: {exc.msg}") from None
    else:
        payload = model_output
    if not isinstance(payload, Mapping):
        raise ObservationParseError("model output must be a JSON object")

    fields = set(payload)
    missing = _REQUIRED_FIELDS - fields
    unexpected = fields - _REQUIRED_FIELDS
    if missing or unexpected:
        details = []
        if missing:
            details.append(f"missing fields: {', '.join(sorted(missing))}")
        if unexpected:
            details.append(f"unexpected fields: {', '.join(sorted(unexpected))}")
        raise ObservationParseError("; ".join(details))

    action = payload["visibleAction"]
    if action is not None:
        action = _non_empty_text(action, "visibleAction")

    try:
        gesture_class = GestureClass(payload["gestureClass"])
    except (TypeError, ValueError):
        allowed = ", ".join(gesture.value for gesture in GestureClass)
        raise ObservationParseError(f"gestureClass must be one of: {allowed}") from None

    return FrameObservation(
        frame_key=frame_key,
        timestamp_ms=timestamp_ms,
        visible_ingredients=_text_array(payload["visibleIngredients"], "visibleIngredients"),
        visible_containers=_text_array(payload["visibleContainers"], "visibleContainers"),
        visible_action=action,
        texture_cues=_text_array(payload["textureCues"], "textureCues"),
        gesture_class=gesture_class,
        limitations=_text_array(payload["limitations"], "limitations"),
    )


def _text_array(value: Any, field_name: str) -> tuple[str, ...]:
    if not isinstance(value, list):
        raise ObservationParseError(f"{field_name} must be an array of text")
    return tuple(_non_empty_text(item, f"{field_name}[]") for item in value)


def _non_empty_text(value: Any, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ObservationParseError(f"{field_name} must be non-empty text")
    return value.strip()
