import unittest

from services.processor.alignment.evidence_classifier import (
    EvidenceSignals,
    classify_evidence,
)
from services.processor.types import EvidenceLabel


class EvidenceClassifierTests(unittest.TestCase):
    def test_assigns_all_six_labels_from_explicit_signals(self):
        cases = (
            (
                EvidenceSignals(True, True, True, speech_visual_match=True),
                EvidenceLabel.CORROBORATED,
            ),
            (
                EvidenceSignals(True, True, True, partial_match=True),
                EvidenceLabel.PARTIALLY_CORROBORATED,
            ),
            (EvidenceSignals(True, True, False), EvidenceLabel.SPEECH_ONLY),
            (EvidenceSignals(False, True, True), EvidenceLabel.VISUAL_ONLY),
            (
                EvidenceSignals(True, True, True, conflict=True),
                EvidenceLabel.CONFLICT,
            ),
            (EvidenceSignals(False, False, False), EvidenceLabel.UNOBSERVABLE),
        )

        for signals, expected_label in cases:
            with self.subTest(expected_label=expected_label):
                self.assertEqual(classify_evidence(signals).label, expected_label)

    def test_unusable_visual_context_is_unobservable_even_when_speech_exists(self):
        decision = classify_evidence(EvidenceSignals(True, False, False))
        self.assertEqual(decision.label, EvidenceLabel.UNOBSERVABLE)

    def test_preserves_provenance_references_and_explains_decision(self):
        decision = classify_evidence(
            EvidenceSignals(
                speech_present=True,
                visual_observable=True,
                visual_evidence_present=True,
                speech_visual_match=True,
                transcript_refs=("results.items[1]", "results.items[2]"),
                frame_refs=("frame-7",),
            )
        )

        self.assertEqual(decision.transcript_refs, ("results.items[1]", "results.items[2]"))
        self.assertEqual(decision.frame_refs, ("frame-7",))
        self.assertTrue(decision.reason)

    def test_rejects_conflicting_or_impossible_signals(self):
        with self.assertRaisesRegex(ValueError, "requires speech"):
            classify_evidence(EvidenceSignals(True, True, False, conflict=True))
        with self.assertRaisesRegex(ValueError, "mutually exclusive"):
            classify_evidence(
                EvidenceSignals(True, True, True, speech_visual_match=True, conflict=True)
            )


if __name__ == "__main__":
    unittest.main()
