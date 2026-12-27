import unittest

from movie import movie_turn


def history(*turns):
    return [{"role": "user", "text": turn} for turn in turns]


class MovieTests(unittest.TestCase):
    def test_conversation(self):
        self.assertEqual(
            movie_turn("im going movie tomorrow", []),
            ("reply", "What movie are you going to see?"),
        )
        self.assertEqual(
            movie_turn("Movie", history("im going movie tomorrow")),
            ("reply", "Which movie are you going to see?"),
        )
        self.assertEqual(
            movie_turn("its dune 3", history("im going movie tomorrow", "Movie")),
            ("reply", "What would you like to know about Dune 3?"),
        )
        self.assertEqual(
            movie_turn(
                "when was it released",
                history("im going movie tomorrow", "Movie", "its dune 3"),
            ),
            ("search", "Dune 3 movie release date"),
        )

    def test_explicit_and_followup(self):
        question = "just check when Dune 3 was released"
        self.assertEqual(
            movie_turn(question, []), ("search", "Dune 3 movie release date")
        )
        self.assertEqual(
            movie_turn("who directed it", history(question)),
            ("search", "Dune 3 movie director"),
        )

    def test_unrelated_history_is_not_searched(self):
        self.assertIsNone(
            movie_turn(
                "when was it released",
                history(
                    "im going movie tomorrow",
                    "its dune 3",
                    "let's talk about gardening",
                ),
            )
        )
        self.assertIsNone(
            movie_turn(
                "when was it released", history("my private address is 123 Main")
            )
        )
        self.assertIsNone(movie_turn("when was my private address released", []))

    def test_noisy_correction_keeps_question(self):
        turns = history(
            "One was Doomstay released.", "I mean Doomsday, just looked at it."
        )
        for title, expected in (
            ("Avengers: Doomsday", "Avengers Doomsday"),
            ("Eventure's Doomstay", "Eventure'S Doomstay"),
            ("a venture’s Doomsday", "A Venture'S Doomsday"),
        ):
            self.assertEqual(
                movie_turn("Oh, I mean " + title, turns),
                ("search", expected + " movie release date"),
            )
        self.assertEqual(
            movie_turn("Avengers Doomsday", turns),
            ("search", "Avengers Doomsday movie release date"),
        )
        self.assertIsNone(movie_turn("Let's talk about Doomsday", turns))
        self.assertIsNone(movie_turn("Oh, I mean Avengers Doomsday.", []))

    def test_confirmation_excludes_conversational_aside(self):
        from types import SimpleNamespace

        live = SimpleNamespace()
        self.assertEqual(movie_turn("What was Doomstay released?", [], live)[0], "reply")
        self.assertEqual(
            movie_turn("I mean Doomsday, but just looked at it.", [], live),
            ("search", "Doomsday movie release date"),
        )

    def test_spoken_title_corrections_keep_release_question(self):
        from types import SimpleNamespace

        live = SimpleNamespace()
        turns = (
            ("When was Dune's day released?", "Dune'S Day"),
            ("I mean doomsby.", "Doomsby"),
            ("Rooms, doomsday, I want this doomsday.", "Doomsday"),
            ("I mean Avengers Tombs Day movie.", "Avengers Tombs Day"),
        )
        for utterance, title in turns:
            with self.subTest(utterance=utterance):
                self.assertEqual(
                    movie_turn(utterance, [], live),
                    ("search", f"{title} movie release date"),
                )

    def test_title_requires_context(self):
        self.assertIsNone(movie_turn("Dune 3", []))
        self.assertEqual(
            movie_turn("Dune 3", history("I'm going to the movies")),
            ("reply", "What would you like to know about Dune 3?"),
        )

    def test_user_turns_only(self):
        messages = history("I'm going to the movies", "its dune 3")
        messages.append({"role": "assistant", "text": "Secret address 123 Main"})
        self.assertEqual(
            movie_turn("who stars in it", messages), ("search", "Dune 3 movie cast")
        )
