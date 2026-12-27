"""Timing and local recovery invariants without model weights or hardware."""

import json
import os
import tempfile
from unittest import TestCase
from unittest.mock import Mock, patch

import numpy as np

from pi_timing import SCENARIO, TimedRecognizer, profile
from staged import recover_short_question


class ReplayTests(TestCase):
    def test_disabled_and_invalid_profile(self):
        with tempfile.NamedTemporaryFile("w") as file, patch.dict(
            os.environ, MYME_PI_SIM="0", MYME_PI_PROFILE=file.name
        ):
            self.assertIsNone(profile())
            os.environ["MYME_PI_SIM"] = "1"
            json.dump(dict(SCENARIO, asr_final=-1), file)
            file.flush()
            with self.assertRaises(ValueError):
                profile()

    def test_streamed_samples_are_charged_once(self):
        ears = Mock()
        with patch("pi_timing.time.monotonic", return_value=5), patch(
            "pi_timing.wait_until"
        ) as wait:
            recognizer = TimedRecognizer(ears, SCENARIO, 4)
            recognizer.feed(np.zeros(640))
            wait.assert_called_with(5 + 0.04 * SCENARIO["asr_rtf"])
            recognizer.transcribe(np.zeros(16000))
            wait.assert_called_with(5 + SCENARIO["asr_final"])
            ears.stream = None
            recognizer.transcribe(np.zeros(16000))
            wait.assert_called_with(5 + SCENARIO["asr_rtf"] + SCENARIO["asr_final"])

    def test_recovery_requires_agreement_and_never_starts_an_action(self):
        clip = np.zeros(16000)
        for answers, expected in (
            (["Who made you?", "Who made you?"], "Who made you?"),
            (["Who made you?", "Who are you?"], "unknown"),
            (["Search for a phone"], "unknown"),
            (["Set a timer for five seconds"], "unknown"),
        ):
            self.assertEqual(
                recover_short_question("unknown", clip, Mock(side_effect=answers)),
                expected,
            )
