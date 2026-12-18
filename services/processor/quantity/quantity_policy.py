"""Preserve spoken quantities and prohibit measurement inference from gestures."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
import re

from services.processor.types import GestureClass, QuantityExactness


_APPROXIMATE_PHRASES = (
    re.compile(r"^(?:thoda(?:\s+sa)?|thodi(?:\s+si)?)(?:\b|$)"),
    re.compile(r"^(?:a\s+little|a\s+bit|some)(?:\b|$)"),
)
_COUNT_WORDS = {
    "ek": Decimal("1"),
    "aik": Decimal("1"),
    "one": Decimal("1"),
    "a": Decimal("1"),
    "do": Decimal("2"),
    "two": Decimal("2"),
    "teen": Decimal("3"),
    "three": Decimal("3"),
    "half": Decimal("0.5"),
    "aadha": Decimal("0.5"),
    "aadhi": Decimal("0.5"),
}
_UNIT_RULES = (
    (r"chutki|pinches?", "pinch", QuantityExactness.APPROXIMATE),
    (r"chammach|chamach|spoons?", "spoon", QuantityExactness.APPROXIMATE),
    (r"mutthi|handfuls?", "handful", QuantityExactness.APPROXIMATE),
    (r"teaspoons?|tsp", "teaspoon", QuantityExactness.SPOKEN_MEASURE),
    (r"kilograms?|kg", "kg", QuantityExactness.SPOKEN_MEASURE),
    (r"grams?|g", "g", QuantityExactness.SPOKEN_MEASURE),
    (r"millilit(?:er|re)s?|ml", "ml", QuantityExactness.SPOKEN_MEASURE),
    (r"lit(?:er|re)s?|l", "l", QuantityExactness.SPOKEN_MEASURE),
)
_BARE_UNITS = (
    (r"chutki|pinches?|pinch", "pinch"),
    (r"chammach|chamach|spoons?|spoon", "spoon"),
    (r"mutthi|handfuls?|handful", "handful"),
)
_COUNT_PATTERN = r"(?P<count>\d+(?:[.,]\d+)?|[a-z]+)"


@dataclass(frozen=True, slots=True)
class QuantityEvidence:
    spoken_text: str | None
    normalized_value: Decimal | None
    unit: str | None
    exactness: QuantityExactness
    gesture_class: GestureClass | None


def interpret_quantity(
    spoken_text: str | None,
    *,
    gesture_class: GestureClass | str | None = None,
) -> QuantityEvidence:
    """Parse only a small set of directly spoken forms; never measure a gesture.

    ``spoon``, ``pinch`` and ``handful`` retain only their spoken counts and units.
    They are marked approximate because their physical sizes are not standardized.
    """

    if spoken_text is not None and (not isinstance(spoken_text, str) or not spoken_text.strip()):
        raise ValueError("spoken_text must be non-empty text or None")
    parsed_gesture = _parse_gesture(gesture_class)
    if spoken_text is None:
        exactness = (
            QuantityExactness.GESTURE_ONLY
            if parsed_gesture is not None
            else QuantityExactness.UNSPECIFIED
        )
        return QuantityEvidence(None, None, None, exactness, parsed_gesture)

    normalized_text = _normalize(spoken_text)
    if any(pattern.search(normalized_text) for pattern in _APPROXIMATE_PHRASES):
        return QuantityEvidence(
            spoken_text,
            None,
            None,
            QuantityExactness.APPROXIMATE,
            parsed_gesture,
        )

    for unit_pattern, unit_name, exactness in _UNIT_RULES:
        match = re.match(
            rf"^{_COUNT_PATTERN}\s+(?:a\s+)?(?:{unit_pattern})(?:\b.*)?$",
            normalized_text,
        )
        if match:
            count = _parse_count(match.group("count"))
            return QuantityEvidence(
                spoken_text,
                count,
                unit_name,
                exactness,
                parsed_gesture,
            )

    for unit_pattern, unit_name in _BARE_UNITS:
        if re.match(rf"^(?:{unit_pattern})(?:\b.*)?$", normalized_text):
            return QuantityEvidence(
                spoken_text,
                None,
                unit_name,
                QuantityExactness.APPROXIMATE,
                parsed_gesture,
            )

    return QuantityEvidence(
        spoken_text,
        None,
        None,
        QuantityExactness.UNPARSED,
        parsed_gesture,
    )


def _normalize(text: str) -> str:
    return " ".join(text.casefold().strip().rstrip(".,!?।॥").split())


def _parse_count(token: str) -> Decimal:
    word_value = _COUNT_WORDS.get(token)
    if word_value is not None:
        return word_value
    try:
        value = Decimal(token.replace(",", "."))
    except InvalidOperation:
        raise ValueError(f"unsupported spoken count: {token}") from None
    if not value.is_finite() or value < 0:
        raise ValueError(f"unsupported spoken count: {token}")
    return value


def _parse_gesture(value: GestureClass | str | None) -> GestureClass | None:
    if value is None:
        return None
    try:
        return value if isinstance(value, GestureClass) else GestureClass(value)
    except (TypeError, ValueError):
        allowed = ", ".join(gesture.value for gesture in GestureClass)
        raise ValueError(f"gesture_class must be one of: {allowed}") from None
