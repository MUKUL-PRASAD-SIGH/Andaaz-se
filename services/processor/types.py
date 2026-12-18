"""Internal P2 value types; P3 owns the public/shared schemas."""

from enum import Enum


class GestureClass(str, Enum):
    PINCH = "PINCH"
    SMALL_SPOON = "SMALL_SPOON"
    LARGE_SPOON_OR_LADLE = "LARGE_SPOON_OR_LADLE"
    HANDFUL = "HANDFUL"
    POUR = "POUR"
    SPRINKLE = "SPRINKLE"
    SCOOP = "SCOOP"
    UNCLEAR = "UNCLEAR"
