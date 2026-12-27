import os
from types import SimpleNamespace
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import unittest
from unittest.mock import Mock, patch

import numpy as np
import speech


class WhistleTests(unittest.TestCase):
    @patch.dict(os.environ, MYME_ASR="whistle", MYME_ASR_TERMS="")
    def test_selected_backend_is_offline_and_checks_input(self):
        cactus = Mock()
        cactus.Whistle.return_value.transcribe.return_value = {"text": "  Hello.  "}
        with patch.dict(sys.modules, cactus=cactus):
            ears = speech.make_recognizer(with_vad=False)
            self.assertIsInstance(ears, speech.Whistle)
            self.assertEqual(os.environ["HF_HUB_OFFLINE"], "1")
            self.assertEqual(ears.transcribe([]), "")
            self.assertEqual(ears.transcribe([np.nan]), "")
            self.assertEqual(ears.transcribe([1.1, -2]), "Hello.")
            args, kwargs = ears.model.transcribe.call_args
            self.assertEqual(kwargs["language"], "en")
            self.assertIn("When is", kwargs["keywords"])
            np.testing.assert_allclose(args[0], [0.66, -1])
            ears.model.transcribe.assert_called_once()

    def test_installed_whistle_requires_explicit_selection(self):
        with (
            TemporaryDirectory() as folder,
            patch.object(speech, "MODELS", Path(folder)),
            patch.dict(os.environ, MYME_ASR=""),
        ):
            (Path(folder) / "whistle.cact").touch()
            self.assertIs(speech.recognizer_class(), speech.Moonshine)
            os.environ["MYME_ASR"] = "whistle"
            self.assertIs(speech.recognizer_class(), speech.Whistle)

    def test_gain_is_constant_bounded_and_does_not_modify_input(self):
        with patch.dict(sys.modules, cactus=Mock()):
            ears = speech.Whistle(False)
            for silence in (np.zeros(640), np.full(640, 1e-7)):
                self.assertEqual(ears.transcribe(silence), "")
            ears.model.transcribe.assert_not_called()
            ears.model.transcribe.return_value = {"text": "Hello"}
            x = np.linspace(-0.013, 0.013, 640, dtype="f")
            copy = x.copy()
            ears.transcribe(x)
            np.testing.assert_allclose(
                ears.model.transcribe.call_args.args[0], copy * 6
            )
            np.testing.assert_array_equal(x, copy)

    def test_correction_requires_matching_spelling_and_number(self):
        with patch.dict(sys.modules, cactus=Mock()):
            ears = speech.Whistle(False)
            ears.context(SimpleNamespace(film_focus=(True, "Halo 2", "director")))
            a = np.full(24000, 0.25, dtype="f")
            original = {"text": "I meant a LO2."}
            ears.model.transcribe.side_effect = [
                original,
                {"text": "I meant H-A-L-O3."},
                {"text": "I meant H-A-L-O2."},
            ]
            self.assertEqual(ears.transcribe(a), "I meant H-A-L-O 2.")
            ears.model.transcribe.side_effect = [
                original,
                {"text": "I met H-A-L-O2."},
                original,
                original,
                original,
            ]
            self.assertEqual(ears.transcribe(a), "")
            ears.model.transcribe.side_effect = [
                original,
                {"text": "I met H-A-L-O2."},
                {"text": "I met H-A-L-O2."},
            ]
            self.assertEqual(ears.transcribe(a), "I meant H-A-L-O 2.")
            ears.model.transcribe.side_effect = [original] * 5
            self.assertEqual(ears.transcribe(a), "")
            ears.context(None)
            ears.model.transcribe.side_effect = [original]
            self.assertEqual(ears.transcribe(a), original["text"])
            self.assertEqual(ears.topic, "")

    @patch.dict(os.environ, MYME_ASR="whistle", MYME_ENDPOINT="adaptive")
    def test_complete_and_incomplete_turns(self):
        self.assertLess(speech.pause_ms("Who directed it?"), 700)
        for phrase in (
            "I was going to say actually.",
            "Let me think.",
            "What I mean is...",
        ):
            self.assertEqual(speech.pause_ms(phrase), 1400)
        self.assertEqual(speech.pause_ms("Actually, who directed it yesterday?"), 480)
        self.assertGreaterEqual(speech.pause_ms("Set a timer for"), 1400)
        self.assertGreaterEqual(speech.pause_ms("What is the weather in"), 1400)

    @patch.dict(
        os.environ, MYME_ASR_TERMS="Aurora 2\nAurora 2\nhttps://bad.example\nOrion"
    )
    def test_bounded_local_vocabulary(self):
        self.assertEqual(speech.public_vocabulary(), ("Aurora 2", "Orion"))
        with patch.dict(os.environ, MYME_ASR_TERMS=""):
            self.assertEqual(speech.public_vocabulary(), ())
