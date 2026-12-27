import unittest

from local_tools import answer


class LocalToolTests(unittest.TestCase):
    def test_safe_arithmetic(self):
        self.assertEqual(answer("what is 2 plus 2?"), "4.")
        self.assertEqual(answer("calculate 9 divided by 4"), "2.25.")
        self.assertEqual(answer("7 times 8"), "56.")
        self.assertEqual(answer("1 divided by 0"), "Division by zero is undefined.")

    def test_common_unit_conversions(self):
        self.assertEqual(answer("convert 5 miles to kilometers"), "5 mi is 8.04672 km.")
        self.assertEqual(answer("how many inches in 2 feet"), "2 ft is 24 in.")
        self.assertEqual(answer("convert 0 celsius to fahrenheit"), "0 °C is 32 °F.")

    def test_unknown_or_incompatible_requests_are_not_guessed(self):
        self.assertIsNone(answer("convert 4 cats to dogs"))
        self.assertIsNone(answer("convert 4 kg to miles"))
        self.assertIsNone(answer("what is the weather"))
        self.assertIsNone(answer("2 ** 100"))


if __name__ == "__main__":
    unittest.main()
