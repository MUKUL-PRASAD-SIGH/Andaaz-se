"""Bridge helpers normalizing P2 internal AI/evidence types into canonical P3 schemas."""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal
from enum import Enum

from andaaz_shared import (
    EvidenceLabel,
    GestureClass,
    Quantity,
    QuantityExactness,
)

_STANDARD_MEASURED_UNITS: frozenset[str] = frozenset(
    {
        "g",
        "gm",
        "gram",
        "grams",
        "kg",
        "kilogram",
        "kilograms",
        "ml",
        "l",
        "liter",
        "liters",
        "litre",
        "litres",
        "tsp",
        "teaspoon",
        "teaspoons",
        "tbsp",
        "tablespoon",
        "tablespoons",
        "oz",
        "ounce",
        "ounces",
        "lb",
        "lbs",
    }
)

_NONSTANDARD_VESSEL_UNITS: frozenset[str] = frozenset(
    {
        "spoon",
        "spoons",
        "chammach",
        "chamach",
        "katori",
        "cup",
        "ladle",
        "karchi",
        "glass",
    }
)


def _as_str(val: str | Enum | None) -> str | None:
    if val is None:
        return None
    return str(val.value if isinstance(val, Enum) else val)


def map_p2_gesture(gesture: str | Enum | None) -> GestureClass | None:
    """Normalize P2 internal GestureClass names (e.g. LARGE_SPOON_OR_LADLE) to P3 enum."""
    raw = _as_str(gesture)
    if raw is None:
        return None
    normalized = raw.strip().upper()
    if normalized == "LARGE_SPOON_OR_LADLE":
        return GestureClass.LARGE_SPOON_LADLE
    return GestureClass(normalized)


def map_p2_quantity(
    *,
    spoken_text: str | None,
    normalized_value: float | Decimal | None,
    unit: str | None,
    exactness: str | Enum,
) -> Quantity:
    """Convert P2 QuantityEvidence into a policy-compliant P3 Quantity contract.

    Non-standard spoken counts such as "do chammach" retain spokenText verbatim while
    enforcing normalizedValue=null and unit=null per README/PRD policy.
    """
    raw_exact = (_as_str(exactness) or "UNSPECIFIED").strip().upper()
    unit_clean = unit.strip().lower() if unit else None

    if raw_exact == "SPOKEN_MEASURE":
        if normalized_value is not None and unit_clean in _STANDARD_MEASURED_UNITS:
            return Quantity(
                spoken_text=spoken_text,
                normalized_value=float(normalized_value),
                unit=unit_clean,
                exactness=QuantityExactness.MEASURED_SPOKEN,
            )
        if unit_clean in _NONSTANDARD_VESSEL_UNITS:
            return Quantity(
                spoken_text=spoken_text,
                normalized_value=None,
                unit=None,
                exactness=QuantityExactness.SPOKEN_NONSTANDARD_VESSEL,
            )
        return Quantity(
            spoken_text=spoken_text,
            normalized_value=None,
            unit=None,
            exactness=QuantityExactness.APPROXIMATE,
        )

    if raw_exact == "APPROXIMATE":
        mapped_exact = (
            QuantityExactness.SPOKEN_NONSTANDARD_VESSEL
            if unit_clean in _NONSTANDARD_VESSEL_UNITS
            else QuantityExactness.APPROXIMATE
        )
        return Quantity(
            spoken_text=spoken_text,
            normalized_value=None,
            unit=None,
            exactness=mapped_exact,
        )

    if raw_exact == "GESTURE_ONLY":
        return Quantity(
            spoken_text=spoken_text,
            normalized_value=None,
            unit=None,
            exactness=QuantityExactness.GESTURE_ONLY,
        )

    if raw_exact == "UNPARSED":
        return Quantity(
            spoken_text=spoken_text,
            normalized_value=None,
            unit=None,
            exactness=(
                QuantityExactness.APPROXIMATE if spoken_text else QuantityExactness.UNSPECIFIED
            ),
        )

    return Quantity(
        spoken_text=spoken_text,
        normalized_value=float(normalized_value) if normalized_value is not None else None,
        unit=unit_clean,
        exactness=QuantityExactness(raw_exact),
    )


def map_p2_evidence_refs(
    label: str | Enum,
    transcript_refs: Sequence[str],
    frame_refs: Sequence[str],
) -> tuple[EvidenceLabel, list[str], list[str]]:
    """Normalize P2 EvidenceDecision refs to satisfy strict P3 evidence invariants.

    For SPEECH_ONLY decisions where P2 passed unrelated scene frames, unrelated
    frameRefs are cleared so UI does not display false visual corroboration.
    """
    resolved_label = EvidenceLabel((_as_str(label) or "").strip().upper())
    t_refs = list(transcript_refs)
    f_refs = list(frame_refs)
    if resolved_label == EvidenceLabel.SPEECH_ONLY:
        f_refs = []
    elif resolved_label == EvidenceLabel.VISUAL_ONLY:
        t_refs = []
    return resolved_label, t_refs, f_refs
