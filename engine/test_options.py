import os
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import options
import region
import worker
from ambient import Archive
from schedule import due_time


class DeviceOptions(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.key = os.urandom(32)
        self.path = Path(self.dir.name) / "speech.sqlite3"
        self.open()
        self.owner, self.guest, self.third = np.eye(3, dtype="f")

    def open(self):
        self.archive = Archive(self.key, self.path)
        options.initialize(self.archive)
        self.profiles = self.archive.profiles

    def tearDown(self):
        region.select("Device")
        self.archive.db.close()
        self.dir.cleanup()

    def request(self, action, **fields):
        return options.respond(
            self.archive, dict(action=action, **fields), Event(), lambda _: None
        )

    def test_naming_correction_restart_and_search(self):
        self.profiles.set_owner(self.owner)
        self.assertEqual(
            self.profiles.match(self.owner, "Hey Thabassum, do you want lunch?"), "me"
        )
        key = self.profiles.match(self.guest, "Let's get pasta.")
        self.archive.add("Let's get pasta.", key, stamp=1700000000)
        self.assertEqual(self.profiles.label(key), "Thabassum ?")
        self.request("rename", key=key, name="Tabassum")
        self.archive.db.close()
        self.open()
        self.assertNotIn(b"Tabassum", self.path.read_bytes())
        self.assertNotIn(b"pasta", self.path.read_bytes())
        self.profiles.match(self.owner, "Hey somebody, what did you order?")
        self.assertEqual(self.profiles.match(self.guest, "More pasta."), key)
        self.archive.add("More pasta.", key, stamp=1700000001)
        rows = self.request("search", query="Tabassum pasta")["rows"]
        self.assertEqual([r["text"] for r in rows], ["More pasta.", "Let's get pasta."])
        self.assertEqual([r["who"] for r in rows], ["Tabassum", "Tabassum"])
        self.assertIn(
            "Tabassum said More pasta.", self.archive.recall("What did Tabassum say?")
        )
        self.archive.add("Unrelated private message", "me")
        with (
            patch("worker.listen", return_value="What did Tabassum say?"),
            patch("worker.emit"),
            patch("worker.needle.plan") as plan,
            patch("worker.answer") as answer,
        ):
            worker.handle(
                object(),
                dict(id=3, op="listen", internet=True, archive=self.archive),
                Event(),
            )
            plan.assert_not_called()
            reading = answer.call_args.kwargs["reading"]
            self.assertIn("Tabassum said More pasta.", reading)
            self.assertNotIn("Unrelated", reading)
        self.request("forget")
        self.profiles.set_owner(self.owner)
        self.assertNotEqual(self.profiles.match(self.third, "new person"), key)
        self.assertEqual(
            self.request("search", query="pasta")["rows"][0]["who"], "Other"
        )

    def test_owner_only_hints_and_confidence(self):
        self.profiles.set_owner(self.owner)
        self.profiles.match(self.guest, "Hello Maria!")
        key = self.profiles.match(self.third, "Yes?")
        self.assertNotIn("Maria", self.profiles.label(key))
        self.assertEqual(
            self.profiles.match((self.guest + self.owner) / np.sqrt(2), "unclear"), ""
        )
        with patch("speakers.time.monotonic", side_effect=[5, 60]):
            self.profiles.match(self.owner, "Hello Maria!")
            self.profiles.match(self.guest, "Hello")
        self.assertNotIn("Maria", self.profiles.label("1"))

    def test_nonowner_live_turn_never_executes(self):
        self.profiles.set_owner(self.owner)
        lead = SimpleNamespace(identify=True, voice_sample=np.zeros(32000))
        with (
            patch("worker.listen", return_value="Search for hummingbirds"),
            patch("speakers.embedding", return_value=self.guest),
            patch("worker.needle.plan") as plan,
            patch("worker.emit") as emit,
            patch("worker.answer") as reply,
        ):
            worker.handle(
                object(),
                dict(
                    id=1,
                    op="listen",
                    lead=lead,
                    ambient=True,
                    live=True,
                    archive=self.archive,
                ),
                Event(),
            )
        emit.assert_called_once_with(1, "retry")
        plan.assert_not_called()
        reply.assert_not_called()
        self.assertTrue(self.request("search", query="hummingbirds")["rows"])

    def test_time_search_and_migration(self):
        self.request("region", zone="Asia/Kolkata")
        self.archive.db.close()
        self.open()
        self.assertEqual(region.selected, "Asia/Kolkata")
        self.archive.add("Bicycle repair", stamp=1700000000)
        chat = [
            dict(role="user", text="Old chat"),
            dict(role="assistant", text="Bicycle tire", stamp=1700000001),
        ]
        rows = self.request("search", chat=chat)["rows"]
        self.assertEqual([r["source"] for r in rows], ["Chat", "Nearby", "Chat"])
        self.assertIn("2023-11-15  03:43:20", rows[1]["when"])
        self.assertEqual(rows[-1]["when"], "Time unavailable")
        self.assertEqual(
            len(self.request("search", query="bicycle 03:43", chat=chat)["rows"]), 2
        )
        self.assertEqual(
            len(self.request("search", source="Chat", chat=chat)["rows"]), 2
        )
        self.assertEqual(self.request("search", query="Me", chat=chat)["rows"], [])
        self.assertEqual(
            due_time("at 4 AM", 1700000000),
            int(datetime(2023, 11, 14, 22, 30, tzinfo=timezone.utc).timestamp()),
        )
        with self.assertRaises(ValueError):
            self.request("region", zone="/etc/passwd")

    def test_dst_gap_and_date(self):
        self.request("region", zone="America/New_York")
        now = datetime(2026, 3, 8, 5, 0, tzinfo=timezone.utc).timestamp()
        self.assertIsNone(due_time("today at 2:30 AM", now))
        self.assertEqual(due_time("in 2 hours", now), now + 7200)
        for q in [
            "time",
            "Can you tell me what time it is?",
            "What time is it now?",
            "What's the time right now?",
            "What is the date today?",
            "Time in London",
        ]:
            with (
                patch("worker.listen", return_value=q),
                patch("worker.emit"),
                patch("worker.needle.plan") as plan,
                patch("worker.answer") as answer,
            ):
                worker.handle(object(), dict(id=3, op="listen", internet=True), Event())
                plan.assert_not_called()
                self.assertTrue(answer.call_args.kwargs["reading"])
        for q in [
            "Set a timer",
            "Release date",
            "Time remaining on the timer",
            "What is time dilation?",
        ]:
            self.assertIsNone(region.clock_answer(q))

    def test_pagination(self):
        for i in range(44):
            self.archive.add(f"message {i}", stamp=1700000000 + i)
        page = self.request("search")
        self.assertTrue(page["more"])
        self.assertEqual(len(page["rows"]), 40)
        self.assertEqual(
            self.request("search", offset=40)["rows"][0]["text"], "message 3"
        )
