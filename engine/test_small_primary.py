"""Default Small, backwards-compatible explicit modes and no hybrid handoff."""

import os
import tempfile
from pathlib import Path
from threading import Event
from unittest import TestCase
from unittest.mock import patch

import speech
import staged


class PrimaryTests(TestCase):
    @patch.dict(os.environ, MYME_ASR="")
    def test_auto_selection_needs_the_model_and_right_runtime(self):
        with tempfile.TemporaryDirectory() as directory:
            data = Path(directory)
            models = data / "models"
            runtime = data / "moon-phased/moonshine_voice"
            runtime.mkdir(parents=True)
            (runtime / "__init__.py").touch()
            (runtime / "libmoonshine.so").touch()
            model = models / speech.SMALL_FOLDER
            model.mkdir(parents=True)
            (models / "whistle.cact").touch()
            with (
                patch.object(speech, "DATA", data),
                patch.object(speech, "MODELS", models),
                patch.object(speech.sys, "platform", "linux"),
            ):
                self.assertIs(speech.recognizer_class(), speech.Moonshine)
                for file in speech.SMALL_FILES:
                    (model / file).touch()
                self.assertEqual(speech.recognizer_class().size, "small")
                self.assertTrue(speech.recognizer_class().phased)
                medium = models / speech.SMALL_FOLDER.replace("small-", "medium-")
                medium.mkdir(parents=True)
                for file in speech.SMALL_FILES:
                    (medium / file).touch()
                self.assertEqual(speech.recognizer_class().size, "medium")
                self.assertTrue(speech.recognizer_class().phased)
                with patch.object(speech.sys, "platform", "darwin"):
                    self.assertIs(speech.recognizer_class(), speech.Moonshine)
                for mode in ("moon-tiny", "moon-hybrid", "futo", "moon"):
                    with patch.dict(os.environ, MYME_ASR=mode):
                        self.assertEqual(speech.asr_mode(), mode)

    @patch.dict(os.environ, MYME_ASR="")
    def test_installed_tinyasr_takes_priority_and_can_be_overridden(self):
        from tinyasr_backend import TinyASR

        with patch("tinyasr_backend.ready", return_value=True):
            self.assertIs(speech.recognizer_class(), TinyASR)
            with patch.dict(os.environ, MYME_ASR="moon"):
                self.assertIs(speech.recognizer_class(), speech.Moonshine)

    @patch.dict(os.environ, MYME_ASR="moon-small")
    def test_no_retry_even_for_blank_long_turn(self):
        with (
            patch.object(staged, "child"),
            patch.object(staged, "receive", return_value=iter([""])),
            patch.object(staged, "should_retry") as gate,
            patch.object(staged, "run") as retry,
        ):
            self.assertEqual(
                staged.recognize_live(lambda decode: decode(bytes(64000)), Event()), ""
            )
            gate.assert_not_called()
            retry.assert_not_called()
