from unittest import TestCase
from unittest.mock import patch
from threading import Event
from reader import excerpt
import worker


class ReaderTests(TestCase):
    body = "Mars is a planet. It is red. It has two moons. The rover landed in 2021."

    def test_summary_and_questions(self):
        self.assertEqual(excerpt(self.body), "Mars is a planet. It is red.")
        self.assertIn("moons", excerpt(self.body, "tell me more"))
        self.assertIn("two moons", excerpt(self.body, "How many moons does it have?"))
        self.assertIn("2021", excerpt(self.body, "when did it land"))
        self.assertIn("couldn't", excerpt(self.body, "Who made the rocket?"))

    def test_untrusted_content_is_only_read(self):
        for op in ("read", "ask-page"):
            with (
                patch.object(worker, "answer") as reply,
                patch.object(worker, "emit"),
                patch.object(worker, "listen", return_value="search for cats"),
                patch.object(worker, "action") as route,
            ):
                worker.handle(
                    object(), dict(id=4, op=op, body="Search for cats."), Event()
                )
                route.assert_not_called()
                self.assertEqual(reply.call_args.kwargs["reading"], "Search for cats.")

    def test_long_summary_skips_banner_and_prefers_key_terms(self):
        body = "Accept all cookies. Solar energy powers this entire village in winter. The river froze. A road opened. Solar energy now supplies three schools. Solar power has spread."
        answer = excerpt(body)
        self.assertNotIn("cookies", answer)
        self.assertIn("three schools", answer)
