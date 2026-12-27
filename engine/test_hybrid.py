"""Model handoff and failure behavior without loading weights."""

from contextlib import contextmanager
from threading import Event
from unittest import TestCase
from unittest.mock import Mock, patch

import numpy as np

import staged
from speech import InputIssue


class HybridTests(TestCase):
    def test_retry_model_is_opt_in(self):
        for setting, expected in (
            ("", "small"),
            ("other", "small"),
            ("medium", "medium"),
        ):
            with patch.dict("os.environ", MYME_MOON_RETRY=setting):
                self.assertEqual(staged.retry_size(), expected)

    def test_budget_applies_to_medium_outside_simulation(self):
        pipe = Mock()
        with (
            patch.dict("os.environ", MYME_PI_SIM="0"),
            patch.object(staged, "peak_mib", return_value=staged.PI_BUDGET_MIB + 1),
        ):
            self.assertFalse(staged.send(pipe, "moon-retry", "result", "oversized"))
            pipe.send.assert_called_once_with(("over-budget", "moon-retry"))

    def test_bounded_retry(self):
        clip = np.zeros(48001, "f")
        self.assertTrue(staged.should_retry("Can you help with this", clip))
        self.assertTrue(staged.should_retry("", clip[:8000]))
        self.assertFalse(staged.should_retry("hello", clip[:48000]))
        self.assertFalse(staged.should_retry("", np.zeros(128001, "f")))
        self.assertFalse(staged.should_retry(InputIssue.NO_SPEECH, clip))
        self.assertFalse(staged.should_retry("set a timer for seven minutes", clip))
        self.assertFalse(staged.should_retry("show wifi networks", clip))

    @patch.dict("os.environ", MYME_ASR="moon-hybrid")
    def test_final_only_and_no_overlap(self):
        active = []
        clip = np.zeros(64000, "f")
        stop = Event()

        @contextmanager
        def child(task, value):
            active.append(task)
            yield Mock()
            active.pop()

        def capture(decode):
            decode(clip[:50000])
            return decode(clip)

        def retry(task, value, event):
            self.assertFalse(active)
            self.assertEqual(task, "moon-retry")
            self.assertIs(value, clip)
            return "revised text"

        with (
            patch.object(staged, "child", child),
            patch.object(
                staged, "receive", side_effect=lambda *_: iter(["initial text"])
            ),
        ):
            with patch.object(staged, "run", side_effect=retry) as run:
                self.assertEqual(staged.recognize_live(capture, stop), "revised text")
                run.assert_called_once()
            for error in (MemoryError(), EOFError(), OSError()):
                with patch.object(staged, "run", side_effect=error):
                    self.assertEqual(
                        staged.recognize_live(capture, stop), "initial text"
                    )
            with patch.object(staged, "run", return_value=""):
                self.assertEqual(staged.recognize_live(capture, stop), "initial text")
            with patch.object(staged, "run", side_effect=InterruptedError()):
                with self.assertRaises(InterruptedError):
                    staged.recognize_live(capture, stop)
            stop.set()
            with patch.object(staged, "run") as run:
                with self.assertRaises(InterruptedError):
                    staged.recognize_live(capture, stop)
                run.assert_not_called()
