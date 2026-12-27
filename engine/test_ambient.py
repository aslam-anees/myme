import os
import queue
import tempfile
import unittest
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np

from ambient import Archive
import worker
import voice


class PrivateContextTests(unittest.TestCase):
    def test_archive_survives_restart_and_ranks_old_speech(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "ambient.sqlite3")
            key = os.urandom(32)
            store = Archive(key, path)
            store.add("The telescope is in the blue cupboard")
            for i in range(8):
                store.add(f"The meeting starts at {i}")
            store.db.close()
            self.assertNotIn(b"telescope", path.read_bytes())
            store = Archive(key, path)
            self.assertIn("blue cupboard", str(store.recall("Where is the telescope?")))
            store.db.close()

    def test_session_only_creates_no_file(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "absent")
            archive = Archive(None, path)
            archive.add("Whiteboard")
            self.assertTrue(archive.recall("Whiteboard"))
            self.assertFalse(path.exists())
            archive.db.close()

    def test_monitor_only_archives_and_releases_before_command(self):
        inbox = queue.Queue()
        archive = Mock()
        archive.add.side_effect = lambda _, **kw: inbox.put("live")
        mic = Mock()
        mic.capture.return_value = unittest.mock.MagicMock()
        mic.read.return_value = np.ones((640, 1), "f"), False
        capture = Mock(started=True)
        capture.finish.return_value = "Search the web for a private conversation"
        with (
            patch("worker.LeadIn", return_value=mic),
            patch("worker.make_vad"),
            patch("worker.Capture", return_value=capture),
            patch("worker.emit") as emit,
            patch("worker.answer") as answer,
            patch("worker.needle.plan") as plan,
            patch("worker.output_stream") as output,
            patch("worker.Speaker") as speaker,
        ):
            worker.monitor(Mock(), archive, inbox)
        archive.add.assert_called_once()
        self.assertEqual(archive.add.call_args.args[0], capture.finish.return_value)
        self.assertEqual([call.args[2] for call in emit.call_args_list], ["on", "off"])
        for action in (answer, plan, output, speaker):
            action.assert_not_called()
        mic.close.assert_called_once()

    def test_cancelled_speaker_suppresses_queued_samples(self):
        from echo import Speaker

        out = Speaker(Mock())
        out.cancel = Event()
        out.pending.append(np.ones(480, "f"))
        out.cancel.set()
        samples = np.ones((480, 1), "f")
        out.callback(
            samples, 480, SimpleNamespace(outputBufferDacTime=0, currentTime=0), None
        )
        self.assertFalse(samples.any())

    def test_voice_selection_is_silent(self):
        with (
            patch("worker.save_voice"),
            patch("worker.output_stream") as output,
            patch("worker.emit"),
        ):
            models = Mock()
            worker.handle(models, dict(op="voice/Priya", id=3), Event())
            models.voice.speak.assert_not_called()
            output.assert_not_called()

    def test_ambient_context_is_separate(self):
        context = voice.context_for(
            [dict(role="ambient", text="The train is delayed")], "What happened?"
        )
        self.assertIn("The train is delayed", context[0]["text"])


class LiveQueries(unittest.TestCase):
    def setUp(self):
        self.lead = SimpleNamespace()
        self.archive = Mock()
        self.archive.recall.return_value = ["private conversation"]

    def ask(self, text, online=True):
        with (
            patch("worker.listen", return_value=text),
            patch("worker.emit") as emit,
            patch("worker.answer") as answer,
            patch("worker.needle.plan", return_value=None),
        ):
            worker.handle(
                object(),
                dict(
                    id=1,
                    op="listen",
                    live=True,
                    internet=online,
                    archive=self.archive,
                    lead=self.lead,
                ),
                Event(),
            )
        queries = [
            (c.args[1], c.args[2])
            for c in emit.call_args_list
            if c.args[1] in ("research", "movie", "fact", "web", "news", "search")
        ]
        return queries, answer

    def test_each_lookup_has_subject_and_refreshes(self):
        for phrase, title in [
            ("Dune3", "Dune 3"),
            ("Tell me about Toy Story four", "Toy Story 4"),
        ]:
            self.assertEqual(self.ask(phrase)[0], [("research", title)])
            for question in ["Release date", "Release date", "Search for release date"]:
                self.assertEqual(
                    self.ask(question)[0], [("movie", title + " movie release date")]
                )
            self.assertEqual(
                self.ask("director")[0], [("movie", title + " movie director")]
            )
        self.archive.recall.assert_not_called()

    def test_general_followup_and_private_recall(self):
        self.assertEqual(self.ask("What is gravity?")[0], [("fact", "what is gravity")])
        self.assertEqual(
            self.ask("How was it discovered?")[0],
            [("research", "how was gravity discovered")],
        )
        queries, answer = self.ask("What did you hear in the room?")
        self.assertFalse(queries)
        self.assertIn("private conversation", answer.call_args.kwargs["reading"])
        self.assertFalse(self.ask("How do solar panels work?", False)[0])
        self.assertFalse(self.ask("What is my password?")[0])
