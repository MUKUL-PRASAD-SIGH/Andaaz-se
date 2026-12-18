import unittest

from services.processor.alignment.frame_selector import select_frames


def frame(frame_key, timestamp_ms):
    return {"frameKey": frame_key, "timestampMs": timestamp_ms}


class FrameSelectorTests(unittest.TestCase):
    def test_applies_context_window_and_includes_exact_boundaries(self):
        selection = select_frames(
            10_000,
            12_000,
            [
                frame("before", 4_999),
                frame("start", 5_000),
                frame("end", 20_000),
                frame("after", 20_001),
            ],
        )

        self.assertEqual((selection.window_start_ms, selection.window_end_ms), (5_000, 20_000))
        self.assertEqual({item.frame_key for item in selection.frames}, {"start", "end"})

    def test_semantic_hint_can_rank_a_nearby_frame_above_the_closest_frame(self):
        selection = select_frames(
            10_000,
            12_000,
            [frame("closest", 11_000), frame("ingredient", 11_500)],
            semantic_query_terms=["cardamom", "sprinkle"],
            frame_semantics={"ingredient": ["cardamom", "sprinkle"]},
        )

        self.assertEqual(selection.frames[0].frame_key, "ingredient")
        self.assertGreater(selection.frames[0].semantic_score, 0)
        self.assertGreater(selection.frames[0].ranking_score, selection.frames[1].ranking_score)

    def test_defaults_to_temporal_ranking_when_no_hints_exist(self):
        selection = select_frames(
            10_000,
            12_000,
            [frame("farther", 8_000), frame("near", 11_000)],
            utterance_text="add cardamom",
        )

        self.assertEqual(selection.frames[0].frame_key, "near")
        self.assertEqual([item.semantic_score for item in selection.frames], [0, 0])

    def test_returns_empty_selection_when_no_frames_are_in_window(self):
        selection = select_frames(10_000, 12_000, [frame("far", 30_000)])
        self.assertEqual(selection.frames, ())

    def test_limits_selected_frames(self):
        selection = select_frames(
            10_000,
            12_000,
            [frame(f"f{index}", 9_000 + index * 500) for index in range(8)],
            max_frames=3,
        )
        self.assertEqual(len(selection.frames), 3)

    def test_rejects_duplicate_frame_keys(self):
        with self.assertRaisesRegex(ValueError, "duplicate frameKey"):
            select_frames(1_000, 1_000, [frame("same", 1_000), frame("same", 1_100)])


if __name__ == "__main__":
    unittest.main()
