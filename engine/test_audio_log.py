"""Use only synthetic audio and isolated temporary directories."""

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

import numpy as np

import audio_log
import clear_audio
from moon_stream import PrimarySmall
from preroll import LeadIn
import worker


def read(path):
    data = path.read_bytes()
    assert data[:4] == b"RIFF" and int.from_bytes(data[4:8], "little") == len(data) - 8
    assert int.from_bytes(data[24:28], "little") == 16000
    return np.frombuffer(data, "<f4", offset=data.index(b"data") + 8)


class AudioTest(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()

    def test_local_marker_and_bundle(self):
        bundle = self.root / "bin/macos/MyMe.app/Contents/Resources/engine/audio_log.py"
        folder = self.root / "engine/audio-logs"
        self.assertEqual(audio_log.directory(bundle), folder)
        with patch.object(audio_log, "directory", return_value=folder):
            self.assertIsNone(audio_log.new_turn(3))
            folder.mkdir(parents=True)
            (folder / ".enabled").touch()
            with patch.dict(os.environ, MYME_AUDIO_LOGS="1"):
                self.assertEqual(audio_log.new_turn(3).parent, folder)
            with patch.dict(os.environ, MYME_AUDIO_LOGS="0"):
                self.assertIsNone(audio_log.new_turn(3))

    def test_preroll_before_echo_and_actual_decoder_stream(self):
        lead = LeadIn()
        lead.echo = SimpleNamespace(process=lambda x, clock: x / 2, tail=0)
        x = np.sin(np.arange(640) * 0.2).astype("f")[:, None] * 0.25
        lead.callback(x, 640, None, None)
        lead.interrupt_prefix = True
        lead.handoff = True
        ears = PrimarySmall.__new__(PrimarySmall)
        ears.stream = None
        ears.model = Mock()
        stream = ears.model.create_stream.return_value
        stream.stop.return_value = SimpleNamespace(
            lines=[SimpleNamespace(text="hello")]
        )
        ears.vad = Mock()
        ears.vad.is_speech_detected.return_value = True
        ears.vad.empty.return_value = False
        ears.vad.front = SimpleNamespace(start=0, samples=x[:, 0])
        with (
            patch.dict(os.environ, MYME_ASR="moon-small"),
            audio_log.recording(self.root),
        ):
            result = worker.listen(
                SimpleNamespace(ears=ears, lead=lead), 1, Event(), Mock()
            )
            audio_log.recognized(result)
        np.testing.assert_array_equal(read(self.root / "01-captured.wav"), x[:, 0])
        np.testing.assert_array_equal(
            read(self.root / "02-after-echo.wav"), x[:, 0] / 2
        )
        self.assertEqual(len(read(self.root / "03-processed.wav")), 640)
        actual = np.concatenate(
            [call.args[0] for call in stream.add_audio.call_args_list]
        )
        np.testing.assert_array_equal(read(self.root / "asr-01.wav"), actual)
        self.assertEqual(
            json.loads((self.root / "passes.json").read_text())["final"], "hello"
        )

    def test_clear_outputs_and_retries(self):
        x = np.linspace(-0.2, 0.2, 8000, dtype="f")
        with audio_log.recording(self.root):
            with patch.dict(os.environ, MYME_CLEAR="0"):
                clear_audio.denoise(x)
            with (
                patch.dict(os.environ, MYME_CLEAR="1"),
                patch.object(clear_audio, "MODEL"),
                patch.object(clear_audio, "session"),
                patch.object(clear_audio, "enhance", return_value=x / 2),
            ):
                wet = clear_audio.denoise(x)
            for audio in (x, wet):
                audio_log.feed(audio)
                audio_log.end("hello")
        for name, expected in (
            ("clear-01-bypassed", x),
            ("clear-02-denoised", wet),
            ("asr-01", x),
            ("asr-02", wet),
        ):
            np.testing.assert_array_equal(read(self.root / (name + ".wav")), expected)

    def test_write_failure_is_nonfatal(self):
        with self.assertLogs(level="WARNING"), audio_log.recording(self.root):
            audio_log.block("captured", np.zeros(640, "f"))
            (self.root / "captured.wav").touch()
