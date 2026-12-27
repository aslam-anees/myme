import unittest
from unittest.mock import patch

from engine import online


class OnlineTests(unittest.TestCase):
    def test_bing_rss_returns_bounded_local_results(self):
        class Response:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                pass

            def read(self, limit):
                return b"""<rss><channel><item><title>Example</title><link>https://example.org/a</link><description>Short summary</description></item></channel></rss>"""

        with patch("engine.online.blocked", return_value=Response()):
            hits = online.live_search("weather tomorrow", news=True)
        self.assertEqual(
            hits,
            [
                {
                    "title": "Example",
                    "page": 1,
                    "body": "Short summary",
                    "source": "example.org",
                    "url": "https://example.org/a",
                }
            ],
        )

    def test_spoken_release_names_the_match(self):
        sentence = "The film was released on 14 March 2008 in Canada."
        self.assertEqual(online._release_line("Doomsday", sentence),
                         "Doomsday was released on 14 March 2008 in Canada.")

    def test_bad_query_rejected(self):
        with self.assertRaises(ValueError):
            online.live_search("find https://private.example/path")

    def test_news_hit_has_unwrapped_url(self):
        class Response:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                pass

            def read(self, limit):
                return (
                    b"<rss><channel><item><title>News</title><link>"
                    b"https://www.bing.com/news/apiclick?url=https%3A%2F%2Fexample.org%2Fx"
                    b"</link></item></channel></rss>"
                )

        with patch("engine.online.blocked", return_value=Response()):
            hit = online.live_search("test", news=True)[0]
        self.assertEqual(hit["url"], "https://example.org/x")
        self.assertEqual(hit["source"], "example.org")

    def test_article_blocks_private_dns_and_bad_urls(self):
        private = [(2, 1, 6, "", ("127.0.0.1", 443))]
        with patch("engine.online.socket.getaddrinfo", return_value=private):
            self.assertEqual(online.article("https://example.org/"), [])
        for url in (
            "http://example.org/",
            "https://127.0.0.1/",
            "https://u:p@example.org/",
        ):
            self.assertEqual(online.article(url), [])

    def test_no_external_requests_even_for_public_addresses(self):
        with patch("socket.getaddrinfo") as dns, patch("urllib.request.urlopen") as network:
            self.assertEqual(online.article("https://example.org/story"),[])
            with self.assertRaises(PermissionError):
                online.live_search("public question")
            dns.assert_not_called()
            network.assert_not_called()


if __name__ == "__main__":
    unittest.main()
