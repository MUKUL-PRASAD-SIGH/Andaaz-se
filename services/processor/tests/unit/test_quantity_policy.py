import unittest
from decimal import Decimal

from services.processor.quantity.quantity_policy import interpret_quantity
from services.processor.types import GestureClass, QuantityExactness


class QuantityPolicyTests(unittest.TestCase):
    def test_preserves_vague_amount_without_numeric_normalization(self):
        quantity = interpret_quantity("Thoda sa elaichi", gesture_class=GestureClass.PINCH)

        self.assertEqual(quantity.spoken_text, "Thoda sa elaichi")
        self.assertIsNone(quantity.normalized_value)
        self.assertIsNone(quantity.unit)
        self.assertEqual(quantity.exactness, QuantityExactness.APPROXIMATE)
        self.assertEqual(quantity.gesture_class, GestureClass.PINCH)

    def test_preserves_spoken_pinch_spoon_and_handful_counts_without_conversion(self):
        cases = (
            ("Ek chutki elaichi", Decimal("1"), "pinch"),
            ("Do chammach ghee", Decimal("2"), "spoon"),
            ("Ek mutthi badam", Decimal("1"), "handful"),
        )
        for phrase, expected_value, expected_unit in cases:
            with self.subTest(phrase=phrase):
                quantity = interpret_quantity(phrase)
                self.assertEqual(quantity.normalized_value, expected_value)
                self.assertEqual(quantity.unit, expected_unit)
                self.assertEqual(quantity.exactness, QuantityExactness.APPROXIMATE)

    def test_records_only_explicit_measurement_in_its_spoken_unit(self):
        quantity = interpret_quantity("half teaspoon sugar")
        self.assertEqual(quantity.normalized_value, Decimal("0.5"))
        self.assertEqual(quantity.unit, "teaspoon")
        self.assertEqual(quantity.exactness, QuantityExactness.SPOKEN_MEASURE)

    def test_gesture_without_spoken_amount_never_creates_quantity(self):
        quantity = interpret_quantity(None, gesture_class="POUR")
        self.assertIsNone(quantity.normalized_value)
        self.assertIsNone(quantity.unit)
        self.assertEqual(quantity.exactness, QuantityExactness.GESTURE_ONLY)
        self.assertEqual(quantity.gesture_class, GestureClass.POUR)

    def test_keeps_unrecognized_speech_without_guessing(self):
        quantity = interpret_quantity("add a generous amount")
        self.assertEqual(quantity.spoken_text, "add a generous amount")
        self.assertIsNone(quantity.normalized_value)
        self.assertEqual(quantity.exactness, QuantityExactness.UNPARSED)

    def test_empty_quantity_and_invalid_gesture_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "spoken_text"):
            interpret_quantity(" ")
        with self.assertRaisesRegex(ValueError, "gesture_class"):
            interpret_quantity(None, gesture_class="GRAMS_FROM_PINCH")


if __name__ == "__main__":
    unittest.main()
