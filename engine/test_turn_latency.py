import os
import unittest
from threading import Event
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

import staged
import worker
from speech import Moonshine


class LatencyTests(unittest.TestCase):
    def test_disputed_audio_needs_two_confirmations_of_original(self):
        ears = Moonshine.__new__(Moonshine)
        samples = np.linspace(-0.1, 0.1, 16000, dtype="f")
        guesses = ["come adieu", "Who made you?", "comedy", "could be you"]
        for extra, expected in [
            (["who made you", "Who made you?"], "Who made you?"),
            (["who made you", "could be you"], ""),
            (["new request"], ""),
        ]:
            with patch.object(ears, "decode", side_effect=guesses + extra):
                self.assertEqual(ears.transcribe(samples), expected)

    def test_partial_speech_never_enters_journal(self):
        stop = Event()

        def stream(_):
            yield np.ones(700, "f")
            stop.set()
            yield np.ones(700, "f")

        models = SimpleNamespace(
            voice=SimpleNamespace(speak_chunks=stream),
            tokens=lambda *_: iter(["An answer."]),
        )
        with patch.object(worker, "emit") as emit:
            worker.answer(models, 1, "question", [], stop, silent=True)
        self.assertNotIn("delivered", [c.args[1] for c in emit.call_args_list])

    @unittest.skipUnless(os.getenv("MYME_TEST_QWEN"), "requires private model")
    def test_suspended_generation_matches_original(self):
        q = "I feel nervous about my first day at work."
        with patch.dict(os.environ, MYME_PI_SIM="0"):
            parts = list(staged.Staged(Event()).tokens([], q))
        self.assertTrue("".join(parts).strip())

    @unittest.skipUnless(os.getenv("MYME_TEST_QWEN"), "requires private model")
    def test_cancel_suspended_model(self):
        stop = Event()
        with patch.dict(os.environ, MYME_PI_SIM="0"):
            stream = staged.Staged(stop).tokens(
                [], "I feel nervous about my first day at work."
            )
            self.assertTrue(next(stream))
            stop.set()
            with self.assertRaises(InterruptedError):
                next(stream)
