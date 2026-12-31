from threading import Event
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import needle
import voice
import worker


class ConversationTests(unittest.TestCase):
    intro = "Who are you? What can you do?"

    def test_two_questions_one_turn(self):
        for q in (
            self.intro,
            "Hey MyMe, who are you and how can you help me?",
            "What can you do for me? What's your name?",
            "who are you what can you do",
        ):
            reply = worker.local_answer(q, [])
            self.assertIn("Myme", reply)
            self.assertIn("timers", reply)
            self.assertIn("internet access", reply)
        self.assertIsNone(worker.local_answer("Who are you talking about?", []))
        self.assertIsNone(
            worker.local_answer("What can you do about my broken phone?", [])
        )

    def test_context_repair(self):
        history = [
            dict(role="user", text=self.intro),
            dict(role="assistant", text=voice.CLARIFY),
        ]
        q = "Why should I just refer to it?"
        self.assertIn("timers", worker.local_answer(q, history))
        self.assertEqual(voice.context_for(history, q), [])
        history[-1]["text"] = worker.local_answer(self.intro, [])
        self.assertIn("what to call me", worker.local_answer(q, history))
        self.assertIn(
            "five minutes", worker.local_answer("Give me an example.", history)
        )
        self.assertIsNone(worker.local_answer(q, []))

    def test_profile_turn_clears_context_and_next_command_still_routes(self):
        lead = SimpleNamespace(
            film_focus=(True, "Dune 3", "director"), weather_turn=("weather", "London")
        )
        request = dict(id=1, op="live", live=True, lead=lead, internet=True)
        with (
            patch.object(
                worker,
                "listen",
                side_effect=[self.intro, "Set a timer for five minutes."],
            ),
            patch.object(worker, "answer") as answer,
            patch.object(worker, "emit") as emit,
            patch.object(needle, "plan", return_value=("timer", "5 minutes")) as plan,
        ):
            worker.handle(object(), request, Event())
            plan.assert_not_called()
            answer.assert_called_once()
            self.assertFalse(lead.film_focus[0])
            self.assertIsNone(lead.weather_turn)
            worker.handle(object(), dict(request, id=2), Event())
            plan.assert_called_once()
            emit.assert_any_call(2, "timer", "300")

    def test_needle_uses_active_slots_only(self):
        session = SimpleNamespace(film_focus=(True, "Arrival", "cast"))
        self.assertEqual(
            needle.planning_text("Who directed it?", session),
            "Look up the director of the movie Arrival.",
        )
        self.assertEqual(
            needle.planning_text("Who directed it?", None), "Who directed it?"
        )
        session.weather_turn = ("weather", "Tokyo")
        self.assertIn("Tokyo", needle.planning_text("What about tomorrow?", session))
        self.assertEqual(
            needle.planning_text("Don't search for it", session), "Don't search for it"
        )

    def test_generated_network_claim_is_not_spoken(self):
        def generate(*args):
            yield "I don’t have access to real-"
            yield "time data or specific game releases."

        answer = "".join(voice.guarded_tokens(generate, [], "When did it launch?"))
        self.assertIn("look up", answer)
        self.assertNotIn("real-time", answer)

    def test_reference_retry_keeps_subject(self):
        history = [
            dict(role="user", text="Tell me about Mars"),
            dict(role="assistant", text="Mars is red."),
        ]
        seen = []

        def generate(context, question, retry):
            seen.append(context)
            yield "Iron oxide." if retry else "My name is Robot."

        self.assertEqual(
            "".join(voice.guarded_tokens(generate, history, "Why is it red?")),
            "Iron oxide.",
        )
        self.assertEqual(seen, [history, history])
