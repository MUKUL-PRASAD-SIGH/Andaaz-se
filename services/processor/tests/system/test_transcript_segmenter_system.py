import json
from pathlib import Path
import unittest

from services.processor.transcript.segmenter import segment_transcribe_batch
from services.processor.alignment.frame_selector import select_frames
from services.processor.alignment.evidence_classifier import (
    EvidenceSignals,
    classify_evidence,
)
from services.processor.quantity.quantity_policy import interpret_quantity
from services.processor.vision.prompts import build_frame_prompt
from services.processor.vision.observation_parser import parse_observation


class TranscribeBatchSystemTests(unittest.TestCase):
    def test_mock_transcript_and_frames_select_relevant_context(self):
        fixture_path = Path(__file__).parents[2] / "fixtures" / "mock_transcript.json"
        raw_json = fixture_path.read_text(encoding="utf-8")
        payload = json.loads(raw_json)
        original_payload = json.dumps(payload, sort_keys=True)
        frames_path = Path(__file__).parents[2] / "fixtures" / "mock_frames.json"
        frame_manifest = json.loads(frames_path.read_text(encoding="utf-8"))

        segments = segment_transcribe_batch(payload, language_code="hi-IN")

        self.assertEqual(json.dumps(payload, sort_keys=True), original_payload)
        self.assertEqual(len(segments), 2)
        self.assertEqual(segments[0].text, "Thoda sa elaichi daal do.")
        self.assertEqual((segments[0].start_ms, segments[0].end_ms), (100, 1750))
        self.assertEqual(segments[0].words[2].text, "elaichi")
        self.assertTrue(segments[0].words[2].is_low_confidence)
        self.assertEqual(segments[0].words[2].raw_item_refs, ("results.items[2]",))
        self.assertEqual(segments[0].raw_item_refs[-1], "results.items[5]")
        self.assertEqual(segments[1].text, "Ab gas band karo!")
        self.assertEqual((segments[1].start_ms, segments[1].end_ms), (3600, 5100))
        self.assertEqual(segments[1].language_code, "hi-IN")

        selection = select_frames(
            segments[0].start_ms,
            segments[0].end_ms,
            frame_manifest,
            semantic_query_terms=["cardamom", "sprinkle"],
            frame_semantics={"frame-cardamom": ["cardamom", "sprinkle"]},
        )
        self.assertEqual((selection.window_start_ms, selection.window_end_ms), (0, 9750))
        self.assertEqual(selection.frames[0].frame_key, "frame-cardamom")

        frame_prompt = build_frame_prompt(
            selection.frames[0].frame_key,
            selection.frames[0].timestamp_ms,
        )
        self.assertIn("frame-cardamom", frame_prompt)
        self.assertIn("1200 ms", frame_prompt)

        observations_path = Path(__file__).parents[2] / "fixtures" / "mock_observations.json"
        observation_fixtures = json.loads(observations_path.read_text(encoding="utf-8"))
        raw_observation = next(
            item for item in observation_fixtures
            if item["frameKey"] == selection.frames[0].frame_key
        )
        observation = parse_observation(
            raw_observation["modelOutput"],
            frame_key=selection.frames[0].frame_key,
            timestamp_ms=selection.frames[0].timestamp_ms,
        )
        self.assertEqual(observation.visible_action, "sprinkling")
        self.assertEqual(observation.gesture_class.value, "PINCH")

        decision = classify_evidence(
            EvidenceSignals(
                speech_present=True,
                visual_observable=True,
                visual_evidence_present=True,
                speech_visual_match=True,
                transcript_refs=segments[0].raw_item_refs,
                frame_refs=(observation.frame_key,),
            )
        )
        self.assertEqual(decision.label.value, "CORROBORATED")
        self.assertEqual(decision.frame_refs, ("frame-cardamom",))

        quantity = interpret_quantity(
            segments[0].text,
            gesture_class=observation.gesture_class,
        )
        self.assertEqual(quantity.exactness.value, "APPROXIMATE")
        self.assertIsNone(quantity.normalized_value)
        self.assertIsNone(quantity.unit)


if __name__ == "__main__":
    unittest.main()
