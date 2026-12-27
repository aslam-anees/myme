"""Replay live turn boundaries without opening audio devices."""
from threading import Event
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

import numpy as np

from preroll import LeadIn
import worker


class LiveHandoffTests(TestCase):
    def setUp(self):
        self.lead = LeadIn()
        self.lead.session = True
        self.lead.capture_vad = Mock()
        self.lead.echo = SimpleNamespace(process=lambda x, clock: x, tail=0)

    def feed(self, level):
        self.lead.callback(np.full((640, 1), level, "f"), 640, None, None)

    def test_short_correction_buffered_during_inference(self):
        for i in range(40):
            self.feed(.05 if i < 7 else 0)
        self.lead.arm()
        self.assertTrue(self.lead.interrupted())
        self.lead.mute(False)
        capture = Mock(started=True, last=None, peak=.05)
        capture.push.side_effect = [False] * 29 + [True]
        capture.finish.return_value = "Stop"
        models = SimpleNamespace(lead=self.lead, ears=Mock())
        with patch.object(worker, "Capture", return_value=capture):
            self.assertEqual(worker.listen(models, 1, Event(), Mock()), "Stop")
        self.assertAlmostEqual(capture.push.call_args_list[0].args[0][0], .05)
        self.assertFalse(self.lead.handoff)

    def test_rearming_keeps_echo_threshold(self):
        self.lead.echo.tail = 1
        for _ in range(8):
            self.feed(.0007)
        self.lead.arm()
        self.assertFalse(self.lead.interrupted())

    def test_lookup_result_racing_interruption(self):
        self.lead.handoff = True
        req = dict(op="read", id=7, lead=self.lead, body="Stale result")
        with patch.object(worker, "emit") as emit, patch.object(worker, "answer") as answer:
            worker.handle(Mock(), req, Event())
            emit.assert_called_once_with(7, "interrupt")
            answer.assert_not_called()

    def test_structured_result_needs_no_generation(self):
        models = Mock()
        history = [dict(role="user", text="Weather?")]
        text = "Sunny. High of 20 degrees."
        result = worker.grounded(models, history, dict(action="weather"), text, Event())
        self.assertEqual(result, text)
        models.tokens.assert_not_called()

    def test_interrupt_during_evidence_selection(self):
        started, finished, stop = Event(), Event(), Event()
        lead = Mock()
        lead.interrupted.side_effect = started.is_set

        def select(*args):
            started.set()
            stop.wait(1)
            finished.set()
            return ["1"]

        models = SimpleNamespace(lead=lead, tokens=select, voice=Mock())
        with patch.object(worker, "emit") as emit:
            worker.answer(models, 2, "", [dict(role="user", text="When?")], stop,
                          reading="In July. In August.", evidence=dict(action="web", source="Test"))
            self.assertTrue(finished.wait(1))
            emit.assert_called_once_with(2, "interrupt")
            models.voice.speak_chunks.assert_not_called()

    def test_empty_stream_cannot_commit_a_phrase(self):
        models = SimpleNamespace(voice=SimpleNamespace(speak_chunks=lambda _: iter(())))
        with patch.object(worker, "emit") as emit, self.assertRaises(RuntimeError):
            worker.answer(models, 3, "", [], Event(), silent=True, reading="Hello.")
        self.assertNotIn("delivered", [call.args[1] for call in emit.call_args_list])
