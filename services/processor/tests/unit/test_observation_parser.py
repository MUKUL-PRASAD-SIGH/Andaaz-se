import json
import unittest

from services.processor.types import GestureClass
from services.processor.vision.observation_parser import (
    FrameObservation,
    ObservationParseError,
    parse_observation,
)


def valid_output():
    return {
        "visibleIngredients": ["cardamom"],
        "visibleContainers": ["small bowl"],
        "visibleAction": "sprinkling",
        "textureCues": ["fine powder"],
        "gestureClass": "PINCH",
        "limitations": ["fingertips partly occluded"],
    }


class ObservationParserTests(unittest.TestCase):
    def test_parses_structured_observation_and_binds_trusted_frame_metadata(self):
        observation = parse_observation(
            json.dumps(valid_output()),
            frame_key="frame-12",
            timestamp_ms=1_200,
        )

        self.assertIsInstance(observation, FrameObservation)
        self.assertEqual(observation.frame_key, "frame-12")
        self.assertEqual(observation.timestamp_ms, 1_200)
        self.assertEqual(observation.visible_ingredients, ("cardamom",))
        self.assertEqual(observation.gesture_class, GestureClass.PINCH)

    def test_rejects_invalid_json(self):
        with self.assertRaisesRegex(ObservationParseError, "not valid JSON"):
            parse_observation("not-json", frame_key="frame-1", timestamp_ms=0)

    def test_rejects_missing_and_unexpected_fields(self):
        malformed = valid_output()
        del malformed["limitations"]
        malformed["amountGrams"] = 2
        with self.assertRaisesRegex(ObservationParseError, "missing fields") as error:
            parse_observation(malformed, frame_key="frame-1", timestamp_ms=0)
        self.assertIn("unexpected fields", str(error.exception))

    def test_rejects_unknown_gesture(self):
        malformed = valid_output()
        malformed["gestureClass"] = "GRAMS_FROM_PINCH"
        with self.assertRaisesRegex(ObservationParseError, "gestureClass"):
            parse_observation(malformed, frame_key="frame-1", timestamp_ms=0)

    def test_rejects_wrong_field_types(self):
        malformed = valid_output()
        malformed["visibleIngredients"] = "cardamom"
        with self.assertRaisesRegex(ObservationParseError, "array of text"):
            parse_observation(malformed, frame_key="frame-1", timestamp_ms=0)

    def test_rejects_model_supplied_timestamp_and_invalid_source_timestamp(self):
        malformed = valid_output()
        malformed["timestampMs"] = 5
        with self.assertRaisesRegex(ObservationParseError, "unexpected fields"):
            parse_observation(malformed, frame_key="frame-1", timestamp_ms=0)
        with self.assertRaisesRegex(ValueError, "timestamp_ms"):
            parse_observation(valid_output(), frame_key="frame-1", timestamp_ms=-1)


if __name__ == "__main__":
    unittest.main()
