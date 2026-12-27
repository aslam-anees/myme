import unittest
from unittest.mock import patch, Mock
from threading import Event
import time
import numpy as np
from ambient import Archive
import options
import camera
import public_feed
import worker


class PrivateFeatures(unittest.TestCase):
    def setUp(self):
        self.store = Archive(None, None)
        options.initialize(self.store)
        self.addCleanup(self.store.db.close)

    def request(self, op, **kw):
        return options.respond(
            self.store, dict(action=op, **kw), Event(), lambda x: None
        )

    def test_inferred_name_teaches_recognition(self):
        p = self.store.profiles
        p.set_owner([1, 0])
        p.match(np.array([1, 0]), "Hey Fabersham, can you help?")
        key = p.match(np.array([0, 1]), "Sure.")
        self.request("rename", key=key, name="Thabassum")
        options.initialize(self.store)
        v = self.store.vocabulary
        self.assertIn("Thabassum", v.hints)
        self.assertEqual(v.correct("Hi Fabersham!"), "Hi Thabassum!")
        self.assertEqual(v.correct("Hey Thabisham!"), "Hey Thabassum!")
        self.assertEqual(v.correct("Fabershams"), "Fabershams")
        self.request("remove", heard="Fabersham")
        self.assertEqual(v.correct("Hey Fabersham"), "Hey Fabersham")
        self.assertEqual(v.hints, ())

    def test_any_words_and_boundaries(self):
        self.request("correct", heard="pie", spelling="Pi")
        self.request("correct", heard="raspberry pie", spelling="Raspberry Pi")
        self.assertEqual(
            self.store.vocabulary.correct("raspberry pie or pie, not pieces."),
            "Raspberry Pi or Pi, not pieces.",
        )
        with self.assertRaises(ValueError):
            self.request("correct", heard="hi", spelling="hello\u0000you")
        with (
            patch("worker.listen", return_value="raspberry pie"),
            patch("worker.emit") as emit,
        ):
            worker.handle(
                object(), dict(op="mic-test", id=1, archive=self.store), Event()
            )
            emit.assert_called_with(1, "mic-result", "Raspberry Pi")

    def test_camera_private_and_fresh(self):
        c = camera.Camera(Mock())
        c.enabled = True
        c.frame = (time.monotonic() - 3, np.zeros((16, 16, 3), dtype=np.uint8))
        with patch("camera.mirage") as model:
            self.assertIn("fresh", c.observe())
            model.assert_not_called()
            c.frame = (time.monotonic(), c.frame[1])
            model.return_value.describe.return_value = {
                "objects": [
                    dict(name="bottle", description={"color": "red"}),
                    dict(name="cup"),
                ]
            }
            with (
                patch("worker.listen", return_value="What color is the bottle?"),
                patch("worker.answer") as answer,
                patch("worker.needle.plan") as plan,
                patch("worker.emit"),
            ):
                worker.handle(object(), dict(id=4, op="listen", camera=c), Event())
                self.assertIn("red bottle", answer.call_args.kwargs["reading"])
                self.assertEqual(
                    answer.call_args.kwargs["evidence"]["action"], "camera"
                )
                plan.assert_not_called()
            c.close()
            self.assertIsNone(c.frame)

    def test_read_only_feed(self):
        valid = b"<rss><item><title><![CDATA[Public title]]></title></item><item><title>https://bad.example</title></item></rss>"
        for data in (b"<!DOCTYPE rss>" + valid, b"x" * (public_feed.LIMIT + 1)):
            with self.assertRaises(ValueError):
                public_feed.headlines(data)
        from search_web import Transport

        with patch("http.client.HTTPSConnection") as https:
            conn = https.return_value
            res = conn.getresponse.return_value
            res.status = 200
            res.getheader.side_effect = lambda key, default: {
                "Content-Type": "text/xml"
            }.get(key, default)
            res.read1.side_effect = [valid, b""]
            self.assertEqual(public_feed.read(Transport()), ["Public title"])
            self.assertEqual(
                conn.request.call_args.args, ("GET", "/news/world/rss.xml")
            )
            with self.assertRaises(ValueError):
                Transport()("https://feeds.bbci.co.uk/news/world/rss.xml?q=private")
            self.assertEqual(conn.request.call_count, 1)
            res.status = 302
            with self.assertRaises(ValueError):
                public_feed.read(Transport())
            self.assertEqual(conn.request.call_count, 2)
