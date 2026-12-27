"""Streaming lifecycle tests without an audio device or model downloads."""

import os
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

import numpy as np

from speech import Capture, pause_ms


class StreamingCaptureTests(TestCase):
    def setUp(self):
        self.vad = Mock()
        self.vad.empty.return_value = True
        self.vad.is_speech_detected.return_value = True
        self.vad.front = SimpleNamespace(start=0, samples=np.zeros(640))
        self.ears = SimpleNamespace(
            vad=self.vad, feed=Mock(), discard=Mock(), transcribe=Mock()
        )
        self.capture = Capture(self.ears, adaptive=True)
        self.block = np.sin(np.arange(640) * 0.1).astype("f") * 0.1

    @patch.dict(os.environ, MYME_ASR="moon-small")
    def test_idle_audio_is_bounded_and_pauses_keep_speech_gain(self):
        capture = Capture(self.ears, adaptive=True)
        self.vad.is_speech_detected.return_value = False
        for _ in range(100):
            capture.push(self.block * 0.0001)
        self.ears.feed.assert_not_called()
        self.vad.is_speech_detected.return_value = True
        capture.push(self.block * 0.1)
        prefix = self.ears.feed.call_args.args[0]
        self.assertEqual(len(prefix), 16000)
        self.assertGreater(np.max(abs(prefix[-640:])), 0.05)
        self.assertLess(np.max(abs(prefix[:-640])), 0.001)
        self.vad.is_speech_detected.return_value = False
        for _ in range(20):
            capture.push(self.block * 0.0001)
        self.assertLess(np.max(abs(self.ears.feed.call_args.args[0])), 0.001)
        capture.clear()

    def test_failed_feed_discards_once(self):
        self.capture.push(self.block)
        self.ears.feed.side_effect = RuntimeError("failed")
        with self.assertRaises(RuntimeError):
            self.capture.push(self.block)
        self.capture.clear()
        self.ears.discard.assert_called_once()

    @patch.dict(os.environ, MYME_ASR="whistle")
    def test_whistle_receives_unamplified_filtered_audio(self):
        capture = Capture(self.ears)
        capture.push(self.block * 0.01)
        np.testing.assert_array_equal(capture._samples(0, 640), capture.filtered[0])

    def test_cancel_discards_open_stream_once(self):
        self.capture.push(self.block)
        self.capture.clear()
        self.capture.clear()
        self.ears.discard.assert_called_once()
        self.ears.transcribe.assert_not_called()

    def test_resume_replays_prefix_once(self):
        self.ears.transcribe.side_effect = ["directions to", "directions to Paris"]
        self.capture.push(self.block)
        self.vad.is_speech_detected.return_value = False
        self.vad.empty.return_value = False
        self.assertFalse(self.capture.push(self.block))
        self.assertEqual(self.ears.feed.call_count, 2)
        self.vad.empty.return_value = True
        self.assertFalse(self.capture.push(self.block))
        self.assertEqual(self.ears.feed.call_count, 2)
        self.vad.is_speech_detected.return_value = True
        self.assertFalse(self.capture.push(self.block))
        self.assertEqual(self.ears.feed.call_count, 6)
        self.vad.empty.return_value = False
        self.assertEqual(self.capture.finish(), "directions to Paris")
        self.assertFalse(self.capture.filtered)

    @patch.dict(os.environ, MYME_ASR="moon-tiny", MYME_ENDPOINT="adaptive")
    def test_pause_guard(self):
        self.assertEqual(pause_ms("Hello."), 480)
        self.assertEqual(pause_ms("Show me directions, too."), 1400)
        self.assertEqual(pause_ms("Set a timer for one minute."), 1400)
