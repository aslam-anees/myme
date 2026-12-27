"""Live dialogue routing without microphone, models or network."""
import json
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import worker


class DialogueTests(unittest.TestCase):
    def setUp(self):
        self.lead = SimpleNamespace()
        self.models = SimpleNamespace(lead=self.lead)
        self.history = []
        self.turn = 0

    def ask(self, question, internet=True):
        self.turn += 1
        with (
            patch.object(worker, "listen", return_value=question),
            patch.object(worker, "emit") as emit,
            patch.object(worker, "answer") as answer,
        ):
            worker.handle(
                self.models,
                dict(id=self.turn, op="listen", live=True, internet=internet,
                     lead=self.lead, history=list(self.history), memories=[]),
                threading.Event(),
            )
        calls = [(call.args[1], call.args[2:] or ("",)) for call in emit.call_args_list]
        self.history.append({"role": "user", "text": question})
        return calls, answer

    @staticmethod
    def facts(calls):
        return [args[0] for event, args in calls if event == "fact"]

    def deliver(self, query):
        payload = json.dumps(dict(title="France", source="Wikidata",
                                  body="Paris is the capital of France.",
                                  detail="Paris is in Europe."))
        with (patch.object(worker, "answer") as answer,
              patch.object(worker, "emit"),
              patch.object(worker, "listen") as listen):
            worker.handle(self.models, dict(id=self.turn, op="read-fact",
                          lead=self.lead, body=payload), threading.Event())
        listen.assert_not_called()
        self.assertIn("Paris", answer.call_args.kwargs["reading"])

    @patch("worker.needle.plan", return_value=None)
    def test_schedule_preview_without_tool_prediction(self, _plan):
        for q in (
            "When is the next World Cup?",
            "When will the FIFA World Cup 2026 start?",
            "What's the schedule for the Olympics?",
            "What is the release date of iPhone 17?",
            "Find when was the game Halo released?",
        ):
            calls, answer = self.ask(q)
            self.assertIn("web", [name for name, _ in calls], q)
            answer.assert_not_called()
        calls, answer = self.ask("When is the World Cup?", internet=False)
        self.assertNotIn("web", [name for name, _ in calls])
        self.assertIn("Internet is off", answer.call_args.kwargs["reading"])
        for q in ("When is my match?", "When is the event at my home?",
                  "Don't look up the World Cup", "When is the concert 5551234?"):
            self.assertIsNone(worker.event_preview(q))

    @patch("worker.needle.plan", return_value=None)
    def test_director_after_release_uses_active_movie(self, _plan):
        self.ask("Dune three.")
        calls, _ = self.ask("When is it releasing?")
        self.assertIn(("movie", ("Dune 3 movie release date",)), calls)
        payload = json.dumps(dict(action="movie", title="Dune: Part Three",
                                  query="Dune 3 movie release date", source="Wikipedia",
                                  body="Dune: Part Three was released on December 18, 2026."))
        with patch.object(worker, "answer"), patch.object(worker, "emit"):
            worker.handle(self.models, dict(id=2, op="read-fact", lead=self.lead,
                          body=payload), threading.Event())
        calls, _ = self.ask("Who was the director?")
        self.assertIn(("movie", ("Dune 3 movie director",)), calls)
        self.assertFalse(any(name == "fact-confirm" for name, _ in calls))

    @patch("worker.needle.plan", return_value=None)
    def test_live_release_repair_and_source(self, _plan):
        calls, _ = self.ask("When was Doomsday released?")
        self.assertIn(("movie", ("Doomsday movie release date",)), calls)
        payload = json.dumps(dict(action="movie", title="Doomsday (2008 film)",
                                  body="The film was released in 2008.", source="Wikipedia"))
        with patch.object(worker, "answer"), patch.object(worker, "emit"):
            worker.handle(self.models, dict(id=2, op="read-fact", lead=self.lead,
                          body=payload), threading.Event())
        _, answer = self.ask("What's your source?")
        self.assertIn("Wikipedia", answer.call_args.kwargs["reading"])
        _, answer = self.ask("I mean doomsday. I just looked at it.")
        self.assertIn("full title", answer.call_args.kwargs["reading"])
        calls, answer = self.ask("Oh, I mean Avengers Doomsday.")
        lookup = ("movie", ("Avengers Doomsday movie release date",))
        self.assertIn(lookup, calls)
        answer.assert_not_called()
        calls, answer = self.ask("Find when was Avengers: Tombs were released.")
        self.assertIn("Avengers Doomsday", answer.call_args.kwargs["reading"])
        self.assertFalse(any(k in ("movie", "web") for k, _ in calls))
        self.assertIn(lookup, self.ask("Yes.")[0])
        self.assertIn(("movie", ("Avengers Doomsday movie director",)),
                      self.ask("Who directed it?")[0])
        self.assertIn(("news", ("Avengers Doomsday movie",)),
                      self.ask("Any updates on it?")[0])

    @patch("worker.needle.plan", return_value=None)
    def test_release_topic_boundaries(self, _plan):
        self.ask("When was Arrival released?")
        calls, _ = self.ask("Oh, I mean Dune.")
        self.assertIn(("movie", ("Dune movie release date",)), calls)
        _, answer = self.ask("Who directed it?", internet=False)
        self.assertIn("Internet is off", answer.call_args.kwargs["reading"])
        self.ask("Set a timer for five minutes.")
        for q in ("Oh, I mean Avengers Doomsday.", "When was my private report released?",
                  "When was the patient released?", "When was it released?"):
            self.assertNotIn("movie", [k for k, _ in self.ask(q)[0]])

    @patch("worker.needle.plan", return_value=None)
    def test_live_updates_and_corrections(self, _plan):
        self.ask("What is the capital of France?")
        self.assertEqual(self.facts(self.ask("Oh, I mean Japan.")[0]),
                         ["what is the capital of Japan"])
        self.assertIn(("news", ("nasa",)), self.ask("Any updates on NASA?")[0])
        _, answer = self.ask("Any updates on NASA?", internet=False)
        self.assertIn("Internet is off", answer.call_args.kwargs["reading"])

    def test_country_followups(self):
        calls, answer = self.ask("What is the capital of France?")
        self.assertEqual(self.facts(calls), ["what is the capital of France"])
        answer.assert_not_called()
        self.deliver("France")
        calls, answer = self.ask("Source?")
        self.assertFalse(self.facts(calls))
        self.assertIn("Wikidata", answer.call_args.kwargs["reading"])
        calls, answer = self.ask("Tell me more")
        self.assertFalse(self.facts(calls))
        self.assertTrue(answer.called)
        for question, country in (("What about Japan?", "Japan"), ("No, I meant Germany", "Germany")):
            calls, _ = self.ask(question)
            self.assertEqual(self.facts(calls), ["what is the capital of " + country])

    def test_offline_and_private(self):
        calls, answer = self.ask("What is the capital of France?", internet=False)
        self.assertFalse(self.facts(calls))
        self.assertIn("Paris", answer.call_args.kwargs["reading"])
        calls, answer = self.ask("What about Japan?", internet=False)
        self.assertFalse(self.facts(calls))
        self.assertIn("Tokyo", answer.call_args.kwargs["reading"])
        calls, _ = self.ask("What is my password?")
        self.assertFalse(self.facts(calls))

    def test_unknown_name_requires_confirmation(self):
        calls, answer = self.ask("Who is John Smith?")
        self.assertFalse(self.facts(calls))
        self.assertIn(("fact-confirm", ("who is John Smith",)), calls)

    def test_math_is_local_and_topic_switch_clears(self):
        self.ask("What is the capital of France?")
        calls, answer = self.ask("What is 2 plus 2?")
        self.assertFalse(self.facts(calls))
        self.assertTrue(answer.called)
        calls, _ = self.ask("Tell me more")
        self.assertFalse(self.facts(calls))

    def test_memory_closes_topic(self):
        self.ask("What is the capital of France?")
        calls, _ = self.ask("Remember that I like tea")
        self.assertFalse(self.facts(calls))
        calls, _ = self.ask("Tell me more")
        self.assertFalse(self.facts(calls))


if __name__ == "__main__":
    unittest.main()
