"""Internal P2 value types; P3 owns the public/shared schemas."""

from enum import Enum


class EvidenceLabel(str, Enum):
    CORROBORATED = "CORROBORATED"
    PARTIALLY_CORROBORATED = "PARTIALLY_CORROBORATED"
    SPEECH_ONLY = "SPEECH_ONLY"
    VISUAL_ONLY = "VISUAL_ONLY"
    CONFLICT = "CONFLICT"
    UNOBSERVABLE = "UNOBSERVABLE"


class GestureClass(str, Enum):
    PINCH = "PINCH"
    SMALL_SPOON = "SMALL_SPOON"
    LARGE_SPOON_OR_LADLE = "LARGE_SPOON_OR_LADLE"
    HANDFUL = "HANDFUL"
    POUR = "POUR"
    SPRINKLE = "SPRINKLE"
    SCOOP = "SCOOP"
    UNCLEAR = "UNCLEAR"
