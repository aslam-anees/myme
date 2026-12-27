import unittest

from context import greeting_answer


class GreetingTests(unittest.TestCase):
    def test_first_turn_greetings(self):
        for text, answer in (
            ("Hello!", "Hi! How's your day going?"),
            ("Hey My Me", "Hi! How's your day going?"),
            ("Good morning.", "Good morning! How's your day starting?"),
            ("Good afternoon", "Good afternoon! How's your day going?"),
            ("Good evening", "Good evening! How's your evening going?"),
        ):
            with self.subTest(text=text):
                self.assertEqual(greeting_answer(text, []), answer)

    def test_social_questions_and_transcript_repair(self):
        for text in (
            "How are you?",
            "Hello, how’s it going so far?",
            "Hey, how are you doing today?",
            "Hello, I was going so far.",
            "hello i was going so far",
        ):
            with self.subTest(text=text):
                self.assertEqual(
                    greeting_answer(text, []), "I'm doing well, thanks! How about you?"
                )

    def test_returning_greeting(self):
        history = [{"role": "user", "text": "Tell me about tea"}]
        self.assertEqual(
            greeting_answer("Hi", history), "Hi again! What's on your mind?"
        )

    def test_mood_reply_needs_a_social_question(self):
        history = [{"role": "assistant", "text": greeting_answer("hello", [])}]
        self.assertIn("best part", greeting_answer("I'm good, thanks!", history))
        self.assertIn("talk about it", greeting_answer("Not great", history))
        self.assertIsNone(greeting_answer("good", []))
        self.assertIsNone(greeting_answer("I'm good at math", history))

    def test_what_is_up(self):
        self.assertEqual(
            greeting_answer("Hey, what's up?", []), "Hey! What's on your mind?"
        )

    def test_real_questions_and_statements_are_left_to_normal_routing(self):
        for text in (
            "Hello, what is the capital of France?",
            "Hey, how are you calculating this?",
            "Hello, how is the project going so far?",
            "Hello, I was going so far away.",
            "I was going so far",
            "How are you doing the calculation?",
        ):
            with self.subTest(text=text):
                self.assertIsNone(greeting_answer(text, []))

    def test_ambiguous_status_is_not_repaired_after_a_conversation(self):
        history = [{"role": "user", "text": "Explain the project"}]
        self.assertEqual(
            greeting_answer("Hello, I was going so far.", history),
            "I'm doing well, thanks! How about you?",
        )
        self.assertIsNone(greeting_answer("I was going so far.", history))
        self.assertIsNone(greeting_answer("How's it going so far?", history))


if __name__ == "__main__":
    unittest.main()
