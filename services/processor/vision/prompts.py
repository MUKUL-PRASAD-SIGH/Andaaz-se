"""Prompts for image-only, observable cooking-frame descriptions."""

from __future__ import annotations

import json


GESTURE_CLASS_VALUES = (
    "PINCH",
    "SMALL_SPOON",
    "LARGE_SPOON_OR_LADLE",
    "HANDFUL",
    "POUR",
    "SPRINKLE",
    "SCOOP",
    "UNCLEAR",
)

OBSERVATION_SYSTEM_PROMPT = f"""You describe one supplied cooking frame for evidence review.
Report only facts directly visible in this image. Do not use recipe expectations or
spoken instructions to fill in missing visual evidence. Do not infer what happened
before or after the frame. If an ingredient or action is uncertain, omit the claim
and record the uncertainty in limitations. Mention blur, occlusion, poor lighting,
off-screen hands, or other visibility limits when they affect an observation.

Do not estimate amounts, weights, volumes, temperatures, or cooking times. A pinch,
spoon, handful, pour, sprinkle, or scoop gesture is only a gesture description; never
convert it to a measurement. Do not provide food-safety, nutrition, allergy, or health
advice.

Return exactly one JSON object matching the requested keys and types. Use null for an
unobservable action, empty arrays when no items are clearly visible, and UNCLEAR when
the gesture cannot be identified confidently. gestureClass must be one of:
{", ".join(GESTURE_CLASS_VALUES)}. Do not include markdown or extra keys."""


_OUTPUT_SHAPE = {
    "visibleIngredients": [],
    "visibleContainers": [],
    "visibleAction": None,
    "textureCues": [],
    "gestureClass": "UNCLEAR",
    "limitations": [],
}


def build_frame_prompt(frame_key: str, timestamp_ms: int) -> str:
    """Build the per-frame prompt without adding transcript or recipe claims."""

    if not isinstance(frame_key, str) or not frame_key.strip():
        raise ValueError("frame_key must be non-empty text")
    if isinstance(timestamp_ms, bool) or not isinstance(timestamp_ms, int) or timestamp_ms < 0:
        raise ValueError("timestamp_ms must be a non-negative integer")

    return (
        "Describe only the attached frame using the required JSON shape below. "
        "The frame key and timestamp identify the source image; they are not evidence "
        "about what happened. Do not repeat either value in the JSON.\n\n"
        f"Source frame key: {json.dumps(frame_key, ensure_ascii=False)}\n"
        f"Source timestamp: {timestamp_ms} ms\n\n"
        "Required JSON shape:\n"
        f"{json.dumps(_OUTPUT_SHAPE, ensure_ascii=False, indent=2)}"
    )
