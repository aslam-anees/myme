import json
import unittest
from threading import Event
from unittest.mock import Mock, patch

import numpy as np
from types import SimpleNamespace
from movie import movie_turn
import artwork
import needle
import online
import staged
import worker


class WorkflowTests(unittest.TestCase):
    def test_pause_before_movie_question_is_local(self):
        session = SimpleNamespace()
        first = movie_turn("I'm planning to watch Dune three tonight", [], session)
        self.assertEqual(first[0], "reply")
        self.assertEqual(
            movie_turn("When it release?", [], session),
            ("search", "Dune 3 movie release date"),
        )
        self.assertIsNone(movie_turn("I'm going to see my friends", [], session))
        self.assertIsNone(movie_turn("When it release?", [], session))

    def test_ambiguous_clipped_title_requires_two_agreeing_questions(self):
        audio = np.zeros(31000, dtype="f")
        raw = "Luma's Toy Story 3 released."
        question = "When was Toy Story 3 released?"
        decode = Mock(return_value=question)
        self.assertEqual(staged.recover_short_question(raw, audio, decode), question)
        self.assertEqual(decode.call_count, 2)
        for other in ("When was Toy Story 2 released?", "Delete everything", ""):
            decode = Mock(side_effect=[question, other])
            self.assertEqual(staged.recover_short_question(raw, audio, decode), raw)
        private = "My Toy Story 3 released"
        decode = Mock()
        self.assertEqual(staged.recover_short_question(private, audio, decode), private)
        decode.assert_not_called()

    def test_preview_respects_boundaries(self):
        self.assertIsNone(needle.proposal(("news", "art"), "find articles"))
        self.assertIsNone(needle.proposal(("news", "art"), "Don’t search art"))
        self.assertEqual(
            needle.proposal(("movie_lookup", "Arrival"), "Arrival release?"),
            ("web", "Arrival movie release date"),
        )

    def test_one_film_request_includes_extract(self):
        page = dict(
            title="Toy Story 3",
            pageid=123,
            index=1,
            extract="Toy Story 3 is a film. It was released on June 18, 2010.",
        )
        with patch.object(online, "blocked") as request:
            request.return_value.__enter__.return_value.read.return_value = json.dumps(
                {"query": {"pages": [page]}}
            ).encode()
            result = online.film_answer("Toy Story 3 movie release date")
            self.assertIn("June 18, 2010", result[0]["body"])
            request.assert_called_once()

    def test_mirage_observations_are_compact(self):
        data = {
            "scene": {"background": "red", "style": "poster"},
            "objects": [{"name": "book", "mask": [42] * 500}],
        }
        result = artwork.observation(data)
        self.assertIn("book", result)
        self.assertIn("poster", result)
        self.assertNotIn("42", result)

    def test_thumbnail_skips_unrelated_and_stale_images(self):
        prefix = "https://thumb.wikimedia.org/wikipedia/commons/"
        pages = [
            dict(title=title, thumbnail={"source": prefix + str(i)})
            for i, title in enumerate(["Unrelated", "Dune", "Dune Messiah"])
        ]
        with patch.object(
            artwork,
            "fetch",
            side_effect=[
                json.dumps({"query": {"pages": pages}}).encode(),
                TimeoutError(),
                b"picture",
            ],
        ) as fetch:
            self.assertEqual(artwork.thumbnail("Dune 3")[1], "Dune Messiah")
            self.assertEqual(fetch.call_args_list[1].args[0], prefix + "1")

    def test_weather_retains_temperature_and_rain(self):
        models = Mock()
        models.tokens.return_value = ["1"]
        text = "It is 23 degrees. Rain is likely."
        history = [dict(role="user", text="What is the weather?")]
        hit = dict(action="weather", source="Open-Meteo")
        self.assertEqual(worker.grounded(models, history, hit, text, Event()), text)

    def test_article_selection_preserves_abbreviations(self):
        models = Mock()
        models.tokens.return_value = ["2"]
        text = "Warner Bros. released the film. It opens in July."
        history = [dict(role="user", text="When does it open?")]
        hit = dict(action="web", source="Example")
        self.assertEqual(
            worker.grounded(models, history, hit, text, Event()), "It opens in July."
        )
