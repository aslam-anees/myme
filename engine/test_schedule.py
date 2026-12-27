import json
import unittest
from datetime import datetime
from threading import Event
from unittest.mock import patch

import needle
import worker
from schedule import schedule_turn


class ScheduleTests(unittest.TestCase):
    now = datetime(2026, 7, 6, 12, 15).timestamp()

    def add(self, phrase, tasks=()):
        reply, change = schedule_turn(phrase, [], tasks, self.now)
        self.assertIsNotNone(change, reply)
        self.assertEqual(change[0], "alert-add")
        return change[1]

    def test_local_clock_and_relative_times(self):
        cases = [
            ("Set an alarm for seven thirty a.m.", (7, 7, 30)),
            ("Wake me up at 7 oh five PM", (6, 19, 5)),
            ("Set an alarm for 12 AM", (7, 0, 0)),
            ("Alarm tomorrow at noon", (7, 12, 0)),
            ("Remind me at 14:03 to call Ali", (6, 14, 3)),
            ("Remind me to call Ali tomorrow at 4 pm", (7, 16, 0)),
            ("Set a reminder for Friday at nine to call Ali", (10, 9, 0)),
            ("Remind me in twenty-five minutes to call Ali", (6, 12, 40)),
            ("Hey MyMe, remind me to call Ali in an hour", (6, 13, 15)),
        ]
        for phrase, (day, hour, minute) in cases:
            with self.subTest(phrase=phrase):
                item = self.add(phrase)
                self.assertEqual(
                    item["due"], datetime(2026, 7, day, hour, minute).timestamp()
                )
                if not item["alarm"]:
                    self.assertEqual(item["label"], "call ali")

    def test_task_snapshot(self):
        q = "Remind me about my next task in ten minutes"
        self.assertIsNone(schedule_turn(q, [], [], self.now)[1])
        entry = self.add(q, ["Book tickets", "Call Ali"])
        self.assertEqual(entry["label"], "Book tickets")
        self.assertEqual(entry["due"], self.now + 600)

    def test_cancel_one_in_due_order(self):
        late = self.add("set an alarm for 8 pm")
        early = self.add("set an alarm for 5 pm")
        items = [late, self.add("Remind me to read in five minutes"), early]
        reply, change = schedule_turn("List my alarms", items, [], self.now)
        self.assertLess(reply.index("5:00"), reply.index("8:00"))
        self.assertIsNone(change)
        self.assertIsNone(schedule_turn("cancel my alarm", items, [], self.now)[1])
        self.assertEqual(
            schedule_turn("Cancel alarm number one", items, [], self.now)[1],
            ("alert-remove", str(early["id"])),
        )
        self.assertEqual(
            schedule_turn("Cancel my reminder", items, [], self.now)[1],
            ("alert-remove", str(items[1]["id"])),
        )

    def test_no_schedule_for_unsupported_or_unsafe_input(self):
        for text in (
            "Set an alarm for 25:99",
            "Remind me to call today at 10 am",
            "Set an alarm for 7 am every day",
            "Remind me to call",
            "Remind me to share my password in five minutes",
            "Alarm in zero minutes",
        ):
            self.assertIsNone(schedule_turn(text, [], [], self.now)[1], text)
        for text in (
            "Don't set an alarm for 7 am",
            "What is an alarm?",
            "Remind me in five minutes",
            "Take a note set an alarm at noon",
        ):
            self.assertIsNone(schedule_turn(text, [], [], self.now))
        item = self.add("Alarm at 8 pm")
        self.assertIsNone(schedule_turn("Alarm at 8 pm", [item], [], self.now)[1])

    def test_model_cannot_choose_time_or_task(self):
        with (
            patch.object(
                worker, "listen", return_value="Remind me to call Sam in one hour"
            ),
            patch.object(needle, "plan", return_value=("set_alarm", "midnight")),
            patch.object(worker, "emit") as emit,
            patch.object(worker, "answer") as answer,
        ):
            worker.handle(
                object(), dict(id=1, op="listen", alerts=[], internet=True), Event()
            )
            events = {c.args[1]: c.args[2:] for c in emit.call_args_list}
            item = json.loads(events["alert-add"][0])
            self.assertEqual(item["label"], "call sam")
            self.assertFalse(item["alarm"])
            self.assertNotIn("web", events)
            self.assertIn("session only", answer.call_args.kwargs["reading"])

    def test_visual_alerts_only(self):
        self.assertFalse(hasattr(worker, "chime"))
