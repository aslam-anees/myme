"""Clear processing at streaming finalization without native models."""

import unittest
from unittest.mock import Mock, patch

import numpy as np
from moon_stream import PrimarySmall


class MoonClearTests(unittest.TestCase):
    def test_clean_stream_is_not_replayed(self):
        ears = PrimarySmall.__new__(PrimarySmall)
        ears._finalize = Mock(return_value="hello")
        audio = np.zeros(8000, dtype="f")
        with patch("clear_audio.denoise", side_effect=lambda x, **kwargs: x):
            self.assertEqual(ears.transcribe(audio), "hello")
        ears._finalize.assert_called_once()

    def test_noisy_stream_is_replayed_after_original(self):
        ears = PrimarySmall.__new__(PrimarySmall)
        ears._finalize = Mock(side_effect=["hello", "hello"])
        audio = np.zeros(8000, dtype="f")
        clean = audio.copy()
        with patch("clear_audio.denoise", return_value=clean):
            self.assertEqual(ears.transcribe(audio), "hello")
        self.assertEqual(ears._finalize.call_count, 2)

    def test_moderate_noise_still_checks_sensitive_turns(self):
        ears = PrimarySmall.__new__(PrimarySmall)
        audio = np.ones(8000, dtype="f")
        for text, ratio in [
            ("Nice day", 0.04),
            ("Set a timer", 0.0025),
            ("Room 3", 0.0025),
            ("", 0.0025),
        ]:
            ears._finalize = Mock(return_value=text)
            with patch("clear_audio.denoise", side_effect=lambda x, **kwargs: x) as run:
                ears.transcribe(audio)
                self.assertEqual(run.call_args.kwargs["floor_ratio"], ratio)

    def test_sensitive_disagreement_is_rejected(self):
        ears = PrimarySmall.__new__(PrimarySmall)
        ears._finalize = Mock(side_effect=["set timer 5", "set timer 9"])
        audio = np.zeros(8000, dtype="f")
        with patch("clear_audio.denoise", return_value=audio.copy()):
            self.assertEqual(ears.transcribe(audio), "")
