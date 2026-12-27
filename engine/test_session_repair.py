"""Replay conversational repair without a microphone, network or personal logs."""

import json
import unittest
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np

from dialogue import Fact, fact_route, spoken_repeat
from moon_stream import PrimarySmall
from movie import movie_turn
import voice
import worker


class RecognitionTests(unittest.TestCase):
    def setUp(self):
        self.ears = PrimarySmall.__new__(PrimarySmall)
        self.ears.model = Mock()
        self.ears.set_title("Avengers Doomsday")
        self.audio = np.zeros(30000, "f")

    def test_agreement_and_reset(self):
        reply = "I mean Avengers Doomsday."
        self.ears._finalize = Mock(return_value=reply)
        self.assertEqual(self.ears._repair("I've been just moved.", self.audio), reply)
        self.assertEqual(self.ears._finalize.call_count, 2)
        self.ears.model.set_keyterms.assert_called_with([])
        self.ears._finalize.side_effect = [reply, "I just moved."]
        self.assertEqual(
            self.ears._repair("I've just moved.", self.audio), "I've just moved."
        )

    def test_fragment_requires_cached_answer_and_agreement(self):
        original = "Steve invoice released"
        question = "When was it released?"
        self.ears._finalize = Mock(return_value=question)
        self.assertEqual(self.ears._repair(original, self.audio), original)
        self.ears._finalize.assert_not_called()
        self.ears.set_title("Avengers Doomsday", cached_release=True)
        self.assertEqual(self.ears._repair(original, self.audio), question)
        self.ears._finalize.side_effect = [question, "Where was it released?"]
        self.assertEqual(self.ears._repair(original, self.audio), original)

    def test_no_hint_leakage_or_new_actions(self):
        self.ears._finalize = Mock(return_value="Set a timer")
        for phrase in (
            "Don't look that up",
            "I mean Dune 3",
            "How are you?",
            "Cancel my timer",
            "I mean my address",
        ):
            self.assertEqual(self.ears._repair(phrase, self.audio), phrase)
        self.ears._finalize.assert_not_called()
        self.assertEqual(self.ears._repair("I mean tea", self.audio), "I mean tea")
        self.ears.set_title(None)
        self.assertEqual(self.ears._repair("I mean tea", self.audio), "I mean tea")
        self.ears._finalize.assert_called_once()

    def test_local_name_needs_agreement_and_confirmation(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path

        with TemporaryDirectory() as folder, patch("moon_stream.DATA", Path(folder)):
            Path(folder, "speech-names.txt").write_text("Kara Reed\n")
            self.ears._finalize = Mock(return_value="Who is Kara Reed?")
            answer = self.ears._repair("Who is Kara Read?", self.audio)
            self.assertEqual(answer, "Who is Kara Reed?")
            self.assertEqual(
                fact_route(answer, None, False, True, None)[0], "fact-confirm"
            )
            self.assertEqual(
                self.ears._repair("Who is Neil Armstrong?", self.audio),
                "Who is Neil Armstrong?",
            )
            self.assertEqual(self.ears._finalize.call_count, 2)


class RepairTests(unittest.TestCase):
    def test_short_reply_preserves_territory_and_tense(self):
        hit = Fact(
            "",
            title="Arrival",
            body="Arrival was released in Canada on November 11, 2016.",
        )
        self.assertEqual(
            spoken_repeat(hit, "when was it released"), "November 11, 2016, in Canada."
        )
        hit.body = "Arrival is scheduled to be released in Canada on November 11, 2016."
        self.assertEqual(spoken_repeat(hit, "when was it released"), hit.body)

    def test_topic_change_drops_prior_movie(self):
        lead = SimpleNamespace(film_focus=(True, "Avengers Doomsday", "release date"))
        self.assertEqual(
            movie_turn("Okay, leave that part. When was Doomsday released?", [], lead),
            ("search", "Doomsday movie release date"),
        )
        self.assertIsNone(movie_turn("Don't search for that movie", [], lead))
        self.assertFalse(lead.film_focus[0])

    def test_spelled_person(self):
        prior = Fact("who is Kara Read")
        self.assertEqual(
            fact_route("K-A-R-A space R-E-E-D", prior, False, True, None),
            ("fact-confirm", "who is Kara Reed"),
        )

    def test_subtitle_and_explicit_switch(self):
        lead = SimpleNamespace()
        movie_turn("When was Blade Runner Black Lotus released?", [], lead)
        self.assertEqual(
            movie_turn("When was Black Lotus released?", [], lead),
            ("search", "Blade Runner Black Lotus movie release date"),
        )
        self.assertIsNone(movie_turn("Let's talk about gardening", [], lead))
        self.assertEqual(
            movie_turn("When was Black Lotus released?", [], lead),
            ("search", "Black Lotus movie release date"),
        )

    @patch("worker.needle.plan", return_value=None)
    @patch("worker.emit")
    @patch("worker.answer")
    def test_source_refresh_and_unclear_fragment(self, answer, emit, plan):
        lead = SimpleNamespace()
        request = dict(id=1, op="listen", live=True, internet=True, lead=lead)

        def ask(text):
            with patch("worker.listen", return_value=text):
                worker.handle(object(), request, Event())

        ask("Okay, leave that part. When was Avengers Doomsday released?")
        query = "Avengers Doomsday movie release date"
        emit.assert_any_call(1, "movie", query)
        hit = dict(
            action="movie",
            title="Avengers: Doomsday",
            query=query,
            source="Wikipedia",
            body="Verified release sentence.",
        )
        worker.handle(
            object(), dict(request, op="read-fact", body=json.dumps(hit)), Event()
        )
        emit.reset_mock()
        for text in (
            "I mean Doomsday.",
            "When was Doomsday released?",
            "I mean Avengers Doomsday.",
            "Doomsday when was it released?",
        ):
            ask(text)
            emit.assert_any_call(1, "movie", query)
            emit.reset_mock()
        ask("Steve invoice released")
        self.assertIn("Avengers Doomsday", answer.call_args.kwargs["reading"])
        ask("Yes")
        emit.assert_any_call(1, "movie", query)
        ask("Who directed it?")
        emit.assert_any_call(1, "movie", "Avengers Doomsday movie director")

    def test_release_disclaimer(self):
        tokens = voice.guarded_tokens(
            lambda *_: iter(
                ["I don't have access to the specific release date for the movie."]
            ),
            [],
            "When did it come out?",
        )
        self.assertNotIn("access", "".join(tokens))
