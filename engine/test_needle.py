import io
import unittest
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock, patch

import artwork
import needle
import worker
from movie import movie_turn


class AgentTests(unittest.TestCase):
    def test_viewing_plan_and_followup(self):
        q = "I'm planning to watch Dune 3, when it release?"
        session = SimpleNamespace()
        self.assertEqual(
            movie_turn(q, [], session), ("search", "Dune 3 movie release date")
        )
        self.assertEqual(
            movie_turn("who directed it", [], session),
            ("search", "Dune 3 movie director"),
        )
        self.assertIsNone(
            movie_turn("I'm planning to watch my private video when it release", [])
        )

    def test_model_route_is_previewed_and_bounded(self):
        call = ("news", "Venus")
        self.assertEqual(needle.proposal(call, "Any updates on Venus?"), call)
        self.assertIsNone(needle.proposal(call, "What's new?"))
        self.assertIsNone(needle.proposal(call, "Don't search Venus"))
        self.assertIsNone(needle.proposal(("remember", "Venus"), "Venus"))
        self.assertIsNone(needle.proposal(("timer", "ten"), "ten"))

    def test_needle_failure_and_low_confidence(self):
        with patch.object(needle, "engine") as engine:
            engine.return_value.complete.return_value = {
                "function_calls": [
                    {"name": "news", "arguments": {"query": "football"}}
                ],
                "confidence": 0.01,
            }
            self.assertIsNone(needle.plan("football", []))
            engine.side_effect = ImportError
            self.assertIsNone(needle.plan("football", []))

    def test_grounding_rejects_changed_date(self):
        models = Mock()
        models.tokens.return_value = ["The film opens in 2028."]
        source = "The film opens in 2026. Production began in 2024."
        hit = dict(
            action="web", query="Dune 3", source="Wikipedia", vision="orange desert"
        )
        history = [dict(role="user", text="When does it release?")]
        self.assertEqual(worker.grounded(models, history, hit, source, Event()), source)
        context, prompt = models.tokens.call_args.args
        self.assertIn("orange desert", str(context))
        self.assertIn("When does it release?", prompt)
        self.assertIn("[1] The film opens in 2026. [2] Production began in 2024.", prompt)
        models.tokens.return_value = ["1"]
        self.assertEqual(
            worker.grounded(models, history, hit, source, Event()),
            "The film opens in 2026.",
        )

    def test_artwork_restricts_origin_and_normalizes_jpeg(self):
        from PIL import Image

        with patch.object(
            artwork,
            "fetch",
            return_value=b'{"query":{"pages":[{"thumbnail":{"source":"https://bad.test/x.png"}}]}}',
        ) as fetch:
            self.assertIsNone(artwork.thumbnail("Dune"))
            self.assertEqual(fetch.call_count, 1)
        image = io.BytesIO()
        Image.new("RGB", (120, 150), "orange").save(image, "JPEG")
        with (
            patch.object(
                artwork, "thumbnail", return_value=(image.getvalue(), "Dune", "url")
            ),
            patch.object(artwork, "describe", return_value="desert"),
        ):
            hit = artwork.lookup("Dune")[0]
        self.assertEqual(hit["detail"], "desert")
        self.assertEqual(
            Image.open(io.BytesIO(bytes.fromhex(hit["body"]))).size, (320, 320)
        )
