import unittest
from types import SimpleNamespace

from calculate_turn import calculate_turn


class CalculateTurnTests(unittest.TestCase):
    def test_bill_split(self):
        self.assertEqual(calculate_turn("$184 dinner 4 people 20% tip", None),
                         "$55.20 each for 4 people.")
        self.assertEqual(calculate_turn("split ten dollars between three people", None),
                         "One person pays $3.34. 2 people pay $3.33.")
        self.assertEqual(calculate_turn("split a 10.05 bill for two people with a ten percent tip", None),
                         "$5.53 each for 2 people.")
        self.assertIn("at least", calculate_turn("split 40 for zero people", None))
        self.assertIsNone(calculate_turn("remind me to split 40 for two people", None))

    def test_conversion_followups(self):
        lead = SimpleNamespace()
        self.assertEqual(
            calculate_turn("convert five miles to kilometers", lead),
            "5 mi is 8.04672 km.",
        )
        self.assertEqual(
            calculate_turn("what about ten?", lead), "10 mi is 16.09344 km."
        )
        self.assertEqual(calculate_turn("in meters?", lead), "10 mi is 16093.44 m.")

    def test_arithmetic_followups(self):
        lead = SimpleNamespace()
        self.assertEqual(calculate_turn("what is 12 times 3", lead), "36.")
        self.assertEqual(calculate_turn("plus five", lead), "41.")
        self.assertEqual(calculate_turn("divide that by two", lead), "20.5.")

    def test_reset_and_invalid(self):
        lead = SimpleNamespace()
        calculate_turn("2 times 3", lead)
        self.assertIsNone(calculate_turn("what is the weather", lead))
        self.assertIsNone(calculate_turn("plus five", lead))
        self.assertEqual(
            calculate_turn("4 divided by zero", lead), "Division by zero is undefined."
        )
        self.assertIsNone(lead.calculation)
        self.assertIsNone(calculate_turn("convert 4 kg to miles", lead))


if __name__ == "__main__":
    unittest.main()
