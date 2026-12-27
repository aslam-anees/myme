from unittest import TestCase
from unittest.mock import patch
from threading import Event
from types import SimpleNamespace
import numpy as np
from actions import action
from preroll import LeadIn
import worker


class PipelineTests(TestCase):
    def test_buffer_is_bounded_and_erased(self):
        mic = LeadIn()

        def feed(i):
            mic.callback(np.full((640, 1), i, "f"), 640, None, None)

        for i in range(60):
            feed(i)
        self.assertEqual(len(mic.ring), 50)
        first = mic.ring[0][1]
        with mic.capture(True):
            self.assertEqual(mic.prefix, 50)
            self.assertFalse(first.any())
            feed(60)
            self.assertEqual(
                [int(mic.read(640)[0][0, 0]) for _ in range(51)], list(range(10, 61))
            )
        feed(61)
        self.assertFalse(mic.ring)
        mic.mute(False)
        feed(62)
        mic.close()
        self.assertFalse(mic.ring)

    def test_stale_and_disabled(self):
        lead = LeadIn()
        with patch("preroll.time.monotonic", return_value=0):
            lead.callback(np.ones((640, 1), "f"), 640, None, None)
        with patch("preroll.time.monotonic", return_value=10), lead.capture(True):
            self.assertEqual(lead.prefix, 0)
        lead.mute(False)
        lead.callback(np.ones((640, 1), "f"), 640, None, None)
        with lead.capture(False):
            self.assertEqual(lead.prefix, 0)

    def test_actions_stop_before_generation_or_network(self):
        examples = {
            "Please set a timer for five minutes.": ("timer", "300"),
            "Start a 10-second timer": ("timer", "10"),
            "Show my timer": ("timer", "status"),
            "Cancel the timer": ("timer", "cancel"),
            "What's the weather like in London?": ("weather", "london"),
            "Show me a map of New Delhi": ("maps", "new delhi"),
            "Search the web for solar panels": ("web", "solar panels"),
            "Play jazz on YouTube": ("youtube", "jazz"),
            "Search DuckDuckGo for Mars": ("instant", "mars"),
            "Forecast for London": ("forecast", "london"),
            "Show me pictures of Saturn": ("images", "saturn"),
            "Latest news about robots": ("news", "robots"),
            "Look up Mars": ("search", "mars"),
        }
        for text, expected in examples.items():
            with (
                self.subTest(text=text),
                patch.object(worker, "listen", return_value=text),
                patch.object(worker, "emit") as emit,
                patch.object(worker, "answer") as answer,
                patch("urllib.request.urlopen") as network,
            ):
                worker.handle(SimpleNamespace(), dict(id=12, op="listen"), Event())
                emit.assert_called_with(12, *expected)
                network.assert_not_called()
                answer.assert_not_called()
        self.assertIsNone(action("do not search for cats"))
        self.assertEqual(action("weather here")[0], "error")
        self.assertEqual(action("set a timer for 25 hours")[0], "error")

    def test_local_spoken_tools(self):
        self.assertEqual(
            worker.local_answer("convert five miles to kilometers", []),
            "5 mi is 8.04672 km.",
        )
        self.assertEqual(
            worker.local_answer("convert 32 degrees fahrenheit to celsius", []),
            "32 °F is 0 °C.",
        )
        self.assertIn("temperature", worker.local_answer("convert 12 kg to miles", []))
        self.assertIn("Today", worker.local_answer("what day is it", []))

    def test_conflicting_short_decodes_require_agreement(self):
        from speech import Moonshine

        samples = np.ones(16000, "f")
        ears = Moonshine.__new__(Moonshine)
        with patch.object(
            ears, "decode", side_effect=["search for x", "hello", "timer", "cancel"]
        ):
            self.assertEqual(ears.transcribe(samples), "")
        with patch.object(
            ears, "decode", side_effect=["search for x", "hello", "timer", "Hello!"]
        ):
            self.assertEqual(ears.transcribe(samples), "hello")

    def test_near_match_and_single_usable_transcript(self):
        from speech import Moonshine

        ears = Moonshine.__new__(Moonshine)
        for guesses, expected in [
            (
                [
                    "What time is it?",
                    "What time is it now?",
                    "what time is it please",
                    "",
                ],
                "what time is it",
            ),
            (["", "Hello!", "", ""], "hello"),
            (["", "", "", ""], ""),
        ]:
            with patch.object(ears, "decode", side_effect=guesses):
                self.assertEqual(
                    worker.command_text(ears.transcribe(np.zeros(640, "f"))), expected
                )

    def test_input_issues_do_not_start_a_turn(self):
        from speech import InputIssue

        for input_value, issue in [
            (InputIssue.SILENT, InputIssue.SILENT),
            (InputIssue.NO_SPEECH, InputIssue.NO_SPEECH),
            ("", InputIssue.UNCLEAR),
        ]:
            with (
                patch.object(worker, "listen", return_value=input_value),
                patch.object(worker, "emit") as emit,
            ):
                worker.handle(object(), dict(id=8, op="listen"), Event())
                emit.assert_called_once_with(8, "error", issue.value)
