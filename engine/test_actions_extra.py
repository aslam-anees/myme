import unittest

from actions import action


class ExtraActionTests(unittest.TestCase):
    def test_forecasts(self):
        for text in (
            "will it rain in london",
            "is it going to rain in london tomorrow",
            "what is the weather in london tomorrow",
            "what's the temperature in london tomorrow",
        ):
            with self.subTest(text=text):
                self.assertEqual(action(text), ("forecast", "london"))

    def test_web_suffix(self):
        self.assertEqual(action("look up cats on the internet"), ("web", "cats"))
        self.assertEqual(action("search for cats on the internet"), ("web", "cats"))

    def test_negation_and_context_are_not_actions(self):
        for text in (
            "do not set a timer for five minutes",
            "do not ask will it rain in london",
            "what about paris",
        ):
            with self.subTest(text=text):
                self.assertIsNone(action(text))


class DailyRoutingTests(unittest.TestCase):
    def test_conversational_weather(self):
        for phrase in (
            "hey myme can you check the weather in chennai for me",
            "how's chennai weather today",
            "tell me what the temperature is in chennai",
            "what's the current weather like in chennai right now",
            "how hot is it in chennai",
            "can you check chennai's weather",
            "what is the weather of chennai",
        ):
            with self.subTest(phrase=phrase):
                self.assertEqual(action(phrase), ("weather", "chennai"))
        self.assertEqual(
            action("will it rain and chennai to morrow"), ("forecast", "chennai")
        )
        self.assertEqual(
            action("what will the weather be like tomorrow in chennai"),
            ("forecast", "chennai"),
        )
        for phrase in (
            "don't check the weather in chennai",
            "what causes weather",
            "i love cold weather",
        ):
            self.assertIsNone(action(phrase))

    def test_device_phrasings(self):
        for phrase, expected in (
            ("how do we get to the airport", ("maps", "the airport")),
            ("put on jazz on youtube", ("youtube", "jazz")),
            ("put a timer for five minutes", ("timer", "300")),
            ("catch me up on robotics", ("news", "robotics")),
            ("what's the latest news about space", ("news", "space")),
            ("search online for orbit diagrams", ("web", "orbit diagrams")),
        ):
            self.assertEqual(action(phrase), expected)

    def test_live_city_clarification_and_follow_up(self):
        import worker
        from types import SimpleNamespace
        from threading import Event
        from unittest.mock import patch

        lead = SimpleNamespace()
        with (
            patch.object(
                worker,
                "listen",
                side_effect=[
                    "What's the weather?",
                    "Chennai",
                    "Will it rain tomorrow?",
                ],
            ),
            patch.object(worker, "emit") as emit,
            patch.object(worker, "answer") as answer,
        ):
            for turn in range(3):
                worker.handle(
                    object(), dict(id=turn, op="listen", live=True, lead=lead), Event()
                )
            answer.assert_called_once()
            self.assertIn("city", answer.call_args.kwargs["reading"])
            emit.assert_any_call(1, "weather", "chennai")
            emit.assert_any_call(2, "forecast", "chennai")


if __name__ == "__main__":
    unittest.main()
