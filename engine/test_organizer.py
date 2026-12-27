import json
import unittest
from threading import Event
from unittest.mock import patch

import needle
import organizer
import worker


class OrganizerTests(unittest.TestCase):
    def setUp(self):
        self.state = dict(tasks=[], shopping=[], notes=[])

    def say(self, text, proposal=None):
        intent = organizer.command(text, proposal)
        self.assertIsNotNone(intent, text)
        self.assertIn(intent[0], needle.TOOLS)
        reply, change = organizer.run(intent, self.state)
        if change is not None:
            self.state = change
        return reply

    def test_tasks(self):
        self.say("Hey MyMe, please add call Sam to my to-do list.")
        self.say("Create a task to book tickets")
        self.assertIn("call Sam", self.say("What's my next task?"))
        self.assertIn("book tickets", self.say("Show my tasks"))
        self.say("Mark call as done")
        self.assertEqual(len(self.state["tasks"]), 2)
        self.say("Mark call Sam as done")
        self.assertIn("book tickets", self.say("What's my next task?"))
        self.say("Complete task book tickets")
        self.assertEqual(self.state["tasks"], [])

    def test_shopping_and_briefing(self):
        self.say("Add milk, eggs and bread to my shopping list")
        self.say("Add Milk to my grocery list")
        self.assertEqual(self.state["shopping"], ["milk", "eggs", "bread"])
        self.assertIn("eggs", self.say("What’s on my shopping list?"))
        self.say("Remove eggs from my shopping list")
        self.say("Add a task to call Sam")
        brief = self.say("Give me my daily briefing")
        self.assertIn("call Sam", brief)
        self.assertIn("bread", brief)
        self.assertNotIn("eggs", brief)

    def test_notes(self):
        self.say("Take a note that parking is on level two.")
        self.say("Save a note: buy flowers")
        self.assertIn("parking", self.say("Search my notes for level"))
        self.assertNotIn("flowers", self.say("Find notes about parking"))
        self.say("Delete the note parking is on level two")
        self.assertEqual(self.state["notes"], ["buy flowers"])
        self.assertIn("flowers", self.say("Read my notes"))

    def test_limits_and_pages(self):
        self.say("Take a note my password is hello")
        self.say("Take a note " + "a" * 241)
        self.assertEqual(self.state["notes"], [])
        self.state["shopping"] = [str(n) for n in range(63)]
        self.say("Add tea and coffee to my shopping list")
        self.assertEqual(len(self.state["shopping"]), 63)
        self.assertIn("9.", self.say("Read my shopping list, page two"))
        self.assertIn("62.", self.say("Show my shopping list page 13"))

    def test_proposals_alone_cannot_edit_or_recall(self):
        for q in (
            "Don't delete note hello",
            "Never add a task to run",
            "Tell me a joke",
        ):
            self.assertIsNone(organizer.command(q, ("delete_note", "hello")))
            self.assertIsNone(organizer.command(q, ("list_notes", "")))
        self.assertIn("empty", self.say("Walk me through my tasks", ("list_tasks", "")))
        with (
            patch.object(needle, "engine") as engine,
            patch.dict("os.environ", MYME_NEEDLE="1"),
        ):
            engine.return_value.complete.return_value = dict(
                confidence=0.8, function_calls=[dict(name="list_tasks", arguments={})]
            )
            self.assertEqual(needle.plan("Read my tasks"), ("list_tasks", ""))

    def test_worker_uses_spoken_text_and_avoids_online_routes(self):
        with (
            patch.object(
                worker, "listen", return_value="Take a note: search the web for Paris"
            ),
            patch.object(needle, "plan", return_value=("web_search", "Paris")),
            patch.object(worker, "answer") as answer,
            patch.object(worker, "emit") as emit,
        ):
            worker.handle(
                object(),
                dict(id=3, op="listen", internet=True, organizer=self.state),
                Event(),
            )
            events = {c.args[1]: c.args[2:] for c in emit.call_args_list}
            self.assertNotIn("web", events)
            self.assertEqual(
                json.loads(events["organizer-update"][0])["notes"],
                ["search the web for Paris"],
            )
            self.assertIn("session only", answer.call_args.kwargs["reading"])
