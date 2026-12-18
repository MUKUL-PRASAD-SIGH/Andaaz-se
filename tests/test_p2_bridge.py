"""Tests for P2 internal value types -> canonical P3 schema bridge."""

from __future__ import annotations

from decimal import Decimal
from enum import Enum

from andaaz_processor import map_p2_evidence_refs, map_p2_gesture, map_p2_quantity
from andaaz_shared import EvidenceLabel, GestureClass, QuantityExactness


class _MockP2Gesture(str, Enum):  # noqa: UP042 — mirrors P2 types.py base class
    PINCH = "PINCH"
    LARGE_SPOON_OR_LADLE = "LARGE_SPOON_OR_LADLE"


class _MockP2Exactness(str, Enum):  # noqa: UP042 — mirrors P2 types.py base class
    SPOKEN_MEASURE = "SPOKEN_MEASURE"
    APPROXIMATE = "APPROXIMATE"
    GESTURE_ONLY = "GESTURE_ONLY"
    UNPARSED = "UNPARSED"
    UNSPECIFIED = "UNSPECIFIED"


def test_p2_gesture_normalization() -> None:
    assert map_p2_gesture(_MockP2Gesture.LARGE_SPOON_OR_LADLE) == GestureClass.LARGE_SPOON_LADLE
    assert map_p2_gesture(_MockP2Gesture.PINCH) == GestureClass.PINCH
    assert map_p2_gesture(None) is None


def test_p2_quantity_bridge_enforces_honest_amount_policy() -> None:
    # P2 "do chammach" -> spoken non-standard vessel; normalizedValue/unit stay null
    q_spoon = map_p2_quantity(
        spoken_text="do chammach",
        normalized_value=Decimal("2"),
        unit="spoon",
        exactness=_MockP2Exactness.APPROXIMATE,
    )
    assert q_spoon.spoken_text == "do chammach"
    assert q_spoon.normalized_value is None
    assert q_spoon.unit is None
    assert q_spoon.exactness == QuantityExactness.SPOKEN_NONSTANDARD_VESSEL

    # P2 "ek chutki" -> approximate; normalizedValue/unit stay null
    q_pinch = map_p2_quantity(
        spoken_text="ek chutki",
        normalized_value=Decimal("1"),
        unit="pinch",
        exactness=_MockP2Exactness.APPROXIMATE,
    )
    assert q_pinch.normalized_value is None
    assert q_pinch.unit is None
    assert q_pinch.exactness == QuantityExactness.APPROXIMATE

    # P2 explicit spoken standard unit -> MEASURED_SPOKEN preserved
    q_measured = map_p2_quantity(
        spoken_text="200 ml",
        normalized_value=Decimal("200"),
        unit="ml",
        exactness=_MockP2Exactness.SPOKEN_MEASURE,
    )
    assert q_measured.normalized_value == 200.0
    assert q_measured.unit == "ml"
    assert q_measured.exactness == QuantityExactness.MEASURED_SPOKEN

    # P2 UNPARSED text -> APPROXIMATE without numeric invention
    q_unparsed = map_p2_quantity(
        spoken_text="andaaze se",
        normalized_value=None,
        unit=None,
        exactness=_MockP2Exactness.UNPARSED,
    )
    assert q_unparsed.exactness == QuantityExactness.APPROXIMATE
    assert q_unparsed.normalized_value is None


def test_p2_evidence_ref_bridge_clears_unrelated_frames_on_speech_only() -> None:
    label, t_refs, f_refs = map_p2_evidence_refs(
        "SPEECH_ONLY", ["span-1"], ["frames/sess-1/unrelated.jpg"]
    )
    assert label == EvidenceLabel.SPEECH_ONLY
    assert t_refs == ["span-1"]
    assert f_refs == []
