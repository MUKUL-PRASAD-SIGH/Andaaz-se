import unittest

from services.processor.transcript_segmenter import (
    TranscriptParseError,
    segment_transcribe_batch,
)


def pronunciation(content, start, end, confidence=None):
    alternative = {"content": content}
    if confidence is not None:
        alternative["confidence"] = str(confidence)
    return {
        "start_time": str(start),
        "end_time": str(end),
        "alternatives": [alternative],
        "type": "pronunciation",
    }


def punctuation(content):
    return {
        "alternatives": [{"content": content}],
        "type": "punctuation",
    }


def payload(items, language_code="hi-IN"):
    return {"results": {"language_code": language_code, "items": items}}


class TranscriptSegmenterTests(unittest.TestCase):
    def test_preserves_word_timings_confidence_and_punctuation_references(self):
        raw = payload(
            [
                pronunciation("thoda", "0.101", "0.449", "0.95"),
                pronunciation("sa", "0.450", "0.620", "0.91"),
                pronunciation("elaichi", "0.621", "1.100", "0.62"),
                punctuation("."),
            ]
        )

        segments = segment_transcribe_batch(raw)

        self.assertEqual(len(segments), 1)
        segment = segments[0]
        self.assertEqual(segment.text, "thoda sa elaichi.")
        self.assertEqual((segment.start_ms, segment.end_ms), (101, 1100))
        self.assertEqual(segment.language_code, "hi-IN")
        self.assertEqual([word.start_ms for word in segment.words], [101, 450, 621])
        self.assertEqual([word.end_ms for word in segment.words], [449, 620, 1100])
        self.assertEqual([word.confidence for word in segment.words], [0.95, 0.91, 0.62])
        self.assertEqual([word.is_low_confidence for word in segment.words], [False, False, True])
        self.assertEqual(segment.raw_item_refs, tuple(f"results.items[{i}]" for i in range(4)))

    def test_splits_on_configured_pause_without_sentence_punctuation(self):
        raw = payload(
            [
                pronunciation("stir", 0.0, 0.3, 0.9),
                pronunciation("now", 1.0, 1.2, 0.9),
            ],
            language_code="en-IN",
        )

        segments = segment_transcribe_batch(raw, max_pause_ms=500)

        self.assertEqual([segment.text for segment in segments], ["stir", "now"])
        self.assertEqual([segment.language_code for segment in segments], ["en-IN", "en-IN"])

    def test_uses_requested_language_when_transcribe_does_not_return_one(self):
        raw = {"results": {"items": [pronunciation("mix", 0, 0.2, 0.99)]}}

        segments = segment_transcribe_batch(raw, language_code="en-IN")

        self.assertEqual(segments[0].language_code, "en-IN")

    def test_keeps_missing_confidence_as_unknown_and_threshold_is_strict(self):
        raw = payload(
            [
                pronunciation("unknown", 0, 0.2),
                pronunciation("boundary", 0.3, 0.5, 0.8),
            ]
        )

        segments = segment_transcribe_batch(raw, max_pause_ms=1000)

        self.assertIsNone(segments[0].words[0].confidence)
        self.assertFalse(segments[0].words[0].is_low_confidence)
        self.assertEqual(segments[0].words[1].confidence, 0.8)
        self.assertFalse(segments[0].words[1].is_low_confidence)

    def test_empty_items_produce_no_segments(self):
        self.assertEqual(segment_transcribe_batch(payload([])), ())

    def test_rejects_missing_word_timestamps(self):
        malformed = {"alternatives": [{"content": "missing-time"}], "type": "pronunciation"}
        with self.assertRaisesRegex(TranscriptParseError, "start_time"):
            segment_transcribe_batch(payload([malformed]))

    def test_rejects_out_of_range_confidence(self):
        with self.assertRaisesRegex(TranscriptParseError, "between 0 and 1"):
            segment_transcribe_batch(payload([pronunciation("bad", 0, 0.2, 1.2)]))

    def test_rejects_out_of_order_words(self):
        raw = payload(
            [
                pronunciation("first", 1.0, 1.2, 0.9),
                pronunciation("second", 0.9, 1.1, 0.9),
            ]
        )
        with self.assertRaisesRegex(TranscriptParseError, "out of order"):
            segment_transcribe_batch(raw)

    def test_rejects_non_object_payload(self):
        with self.assertRaisesRegex(TranscriptParseError, "payload must be an object"):
            segment_transcribe_batch(None)


if __name__ == "__main__":
    unittest.main()
