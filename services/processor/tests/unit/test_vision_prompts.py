import unittest

from services.processor.vision.prompts import (
    OBSERVATION_SYSTEM_PROMPT,
    build_frame_prompt,
)


class VisionPromptTests(unittest.TestCase):
    def test_system_prompt_limits_output_to_observable_facts(self):
        prompt = " ".join(OBSERVATION_SYSTEM_PROMPT.split())
        self.assertIn("Report only facts directly visible", prompt)
        self.assertIn("never convert it to a measurement", prompt)
        self.assertIn("Do not provide food-safety", prompt)

    def test_frame_prompt_identifies_source_without_adding_speech_context(self):
        prompt = build_frame_prompt("frame-17", 54_000)

        self.assertIn('"frame-17"', prompt)
        self.assertIn("54000 ms", prompt)
        self.assertIn("Do not repeat either value", prompt)
        self.assertNotIn("transcript", prompt.casefold())
        self.assertIn('"gestureClass"', prompt)
        self.assertIn('"visibleContainers"', prompt)

    def test_rejects_invalid_frame_metadata(self):
        with self.assertRaisesRegex(ValueError, "frame_key"):
            build_frame_prompt("  ", 0)
        with self.assertRaisesRegex(ValueError, "timestamp_ms"):
            build_frame_prompt("frame-1", -1)


if __name__ == "__main__":
    unittest.main()
