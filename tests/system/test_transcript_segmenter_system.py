import json
from pathlib import Path
import unittest

from services.processor.transcript_segmenter import segment_transcribe_batch


class TranscribeBatchSystemTests(unittest.TestCase):
    def test_raw_batch_fixture_becomes_reviewable_timed_segments(self):
        fixture_path = Path(__file__).parents[1] / "fixtures" / "transcribe_batch_hindi.json"
        raw_json = fixture_path.read_text(encoding="utf-8")
        payload = json.loads(raw_json)
        original_payload = json.dumps(payload, sort_keys=True)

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


if __name__ == "__main__":
    unittest.main()
