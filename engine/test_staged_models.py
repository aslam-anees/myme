"""Regression tests for the bounded speech profile without loading model files."""

import os
import unittest
from unittest.mock import MagicMock, patch

import numpy as np

from speech import Kitten
import staged


class SpeechChunkTests(unittest.TestCase):
    def test_phonemizes_once_and_bounds_every_model_input(self):
        voice = Kitten.__new__(Kitten)
        voice.name = "Priya"
        voice.max_phones = 8
        phones = "abc def. ghi jklmnopqrstuvwxyz"
        voice.vocab = {c: ord(c) for c in phones}
        voice.phonemes = MagicMock(return_value=phones)
        chunks = []

        def render(tokens, name):
            self.assertEqual(name, "Priya")
            self.assertLessEqual(len(tokens), voice.max_phones)
            chunks.append("".join(map(chr, tokens)))
            return np.ones(len(tokens), dtype="f")

        voice._render = render
        audio = voice.speak("test")
        voice.phonemes.assert_called_once_with("test", "Priya")
        self.assertEqual(chunks[0], "abc def.")
        self.assertEqual("".join(chunks).replace(" ", ""), phones.replace(" ", ""))
        self.assertEqual(len(audio), sum(map(len, chunks)))

    def test_unbroken_word_is_bounded(self):
        voice = Kitten.__new__(Kitten)
        voice.name = "Priya"
        voice.max_phones = 8
        voice.vocab = {"a": 1}
        voice.phonemes = lambda *_: "a" * 25
        sizes = []
        voice._render = lambda tokens, _: sizes.append(len(tokens)) or np.ones(len(tokens))
        self.assertEqual(len(voice.speak("test")), 25)
        self.assertEqual(sizes, [8, 8, 8, 1])

    def test_empty_phonemes_are_rejected(self):
        voice = Kitten.__new__(Kitten)
        voice.name = "Priya"
        voice.vocab = {}
        voice.phonemes = lambda *_: ""
        with self.assertRaises(ValueError):
            voice.speak("")


class StageBudgetTests(unittest.TestCase):
    def test_budget_is_enforced_for_completed_stage(self):
        with (
            patch.dict(os.environ, {"MYME_PI_SIM": "1"}),
            patch("speech.Kitten") as voice,
            patch.object(staged, "peak_mib", return_value=staged.PI_BUDGET_MIB + 1),
        ):
            pipe = MagicMock()
            voice.return_value.speak.return_value = np.zeros(10, "f")
            staged.stage(pipe, "synthesize", ("hello", None))
            pipe.send.assert_called_once_with(("over-budget", "synthesize"))
            pipe.close.assert_called_once()

    def test_budget_boundary_accepts_result(self):
        with (
            patch.dict(os.environ, {"MYME_PI_SIM": "1"}),
            patch("speech.Kitten") as voice,
            patch.object(staged, "peak_mib", return_value=staged.PI_BUDGET_MIB),
        ):
            pipe = MagicMock()
            voice.return_value.speak.return_value = "audio"
            staged.stage(pipe, "synthesize", ("hello", None))
            pipe.send.assert_called_once_with(("result", "audio"))
