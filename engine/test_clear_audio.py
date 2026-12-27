"""Denoising must preserve microphone alignment and tolerate absent weights."""

import os
import unittest
from unittest.mock import patch, Mock
from threading import Event
import numpy as np
import clear_audio as clear
from worker import phrases


class ClearTests(unittest.TestCase):
    def test_noisy_command_disagreement_never_routes(self):
        from speech import reconcile_speech

        self.assertEqual(reconcile_speech("Don't start a timer", "Start a timer"), "")
        self.assertEqual(
            reconcile_speech(
                "Set a timer for five minutes", "Set a timer for nine minutes"
            ),
            "",
        )
        self.assertEqual(
            reconcile_speech("Who are you?", "Who will you?"), "Who are you?"
        )
        self.assertEqual(
            reconcile_speech("What time is it?", "what time is it"), "what time is it"
        )

    def test_overlapping_chunks_preserve_timing(self):
        model = Mock()
        model.run.side_effect = lambda out, inputs: [inputs["spec"]]
        for length in (3841, 32001, 61000, 160007):
            t = np.arange(length) / 16000
            x = (0.2 * np.sin(2 * np.pi * 440 * t)).astype("f")
            y = clear.enhance(x, model)
            self.assertEqual(len(y), length)
            np.testing.assert_allclose(x[40:-40], y[40:-40], atol=0.0001)
        self.assertEqual(model.run.call_args.args[1]["feat_erb"].shape, (1, 1, 200, 32))

    @patch.dict(os.environ, MYME_CLEAR="auto", MYME_PI_SIM="0")
    def test_clean_audio_bypasses_model(self):
        with patch.object(clear, "session") as session:
            x = np.pad(np.full(8000, 0.1, dtype="f"), 4000)
            self.assertIs(clear.denoise(x), x)
            session.assert_not_called()

    @patch.dict(os.environ, MYME_CLEAR="1")
    def test_failed_model_and_invalid_output_keep_input(self):
        x = np.full(16000, 0.1, dtype="f")
        with (
            patch.object(clear, "MODEL") as path,
            patch.object(clear, "session"),
            patch.object(clear, "enhance") as run,
        ):
            path.is_file.return_value = True
            run.side_effect = [OSError(), np.full_like(x, np.nan), np.zeros_like(x)]
            with self.assertLogs("clear_audio"):
                self.assertIs(clear.denoise(x), x)
            for _ in range(2):
                self.assertIs(clear.denoise(x), x)
            path.is_file.return_value = False
            self.assertIs(clear.denoise(x), x)
            self.assertEqual(run.call_count, 3)

    def test_trailing_quote_never_creates_speech_buffer(self):
        self.assertEqual(
            list(phrases(iter("Say 'hello!'"), Event(), lambda _: None)),
            ["Say 'hello!"],
        )

    @unittest.skipUnless(os.getenv("MYME_TEST_CLEAR"), "requires installed Clear model")
    def test_studio_attenuates_noise_margin(self):
        x = np.random.default_rng(9).normal(0, 0.008, 48000).astype("f")
        x[8000:40000] += 0.2 * np.sin(2 * np.pi * 200 * np.arange(32000) / 16000)
        before = x.copy()
        self.assertTrue(clear.noisy(x))
        y = clear.denoise(x)
        np.testing.assert_array_equal(x, before)
        self.assertTrue(np.isfinite(y).all())
        self.assertLess(np.std(y[:6000]), np.std(x[:6000]))
