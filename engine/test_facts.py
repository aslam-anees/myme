import unittest

from engine.facts import fact_query, needs_confirmation, same_subject, fallback_web


class FactsTest(unittest.TestCase):
    def test_public_questions(self):
        for question, expected in [
            (
                "Could you please tell me what is photosynthesis?",
                "what is photosynthesis",
            ),
            ("Well, who is Albert Einstein?", "who is Albert Einstein"),
            ("How many people live in Japan?", "what is the population of Japan"),
            ("Who invented the telephone?", "who invented The Telephone"),
        ]:
            self.assertEqual(fact_query(question), expected)

    def test_followups(self):
        history = [{"role": "user", "text": "Who is Albert Einstein?"}]
        self.assertEqual(
            fact_query("When was he born?", history), "when was Albert Einstein born"
        )
        history = [{"role": "user", "text": "What is the capital of France?"}]
        for question in (
            "How about Japan?",
            "And Japan?",
            "Japan?",
            "No, I meant Japan",
        ):
            self.assertEqual(
                fact_query(question, history), "what is the capital of Japan"
            )
        self.assertEqual(
            fact_query("What is its population?", history),
            "what is the population of France",
        )

    def test_private_and_local(self):
        for question in (
            "Who is my boss?",
            "What is my password?",
            "What is the weather?",
            "What is the current time?",
            "What is my IP address?",
            "What is cancer?",
            "What is the diagnosis of Jane?",
            "Do not search online for gravity",
            "What is 2 plus 2?",
        ):
            self.assertIsNone(fact_query(question), question)

    def test_country_and_titles(self):
        self.assertEqual(
            fact_query("What's France's capital?"), "what is the capital of France"
        )
        self.assertEqual(fact_query("Where is France?"), "where is France")
        self.assertFalse(needs_confirmation("what is the capital of France"))
        self.assertTrue(needs_confirmation("who is John Smith"))
        self.assertEqual(fact_query("Tell me about gravity"), "what is gravity")
        self.assertIsNotNone(fact_query("Who wrote Pride and Prejudice?"))
        history = [{"role": "user", "text": "Who is Albert Einstein?"}]
        for text in ("Thanks?", "Stop?", "What else?", "What about thanks?"):
            self.assertIsNone(fact_query(text, history))
        self.assertTrue(
            same_subject("who is Albert Einstein", "when was Albert Einstein born")
        )
        self.assertFalse(same_subject("who is Albert Einstein", "who is Isaac Newton"))

    def test_web_preview(self):
        for q in ("Who is the current president of France?", "Who won the World Cup?",
                  "How many moons does Jupiter have?", "Which is the largest city in Japan?",
                  "When did the French Revolution happen?", "Why is the sky blue?"):
            self.assertIsNotNone(fallback_web(q), q)
        for q in ("Who is my current president?", "Who won my game?",
                  "Why is my phone slow?", "Don't search why is the sky blue",
                  "Why is my password wrong?", "What is two plus two?",
                  "Why is cancer dangerous?", "Why is my router offline?",
                  "Stop", "Who won the lottery in my town?"):
            self.assertIsNone(fallback_web(q), q)

    def test_confirmation(self):
        self.assertFalse(needs_confirmation(fact_query("What is gravity?")))
        self.assertTrue(needs_confirmation(fact_query("Who is John Smith?")))
        self.assertTrue(needs_confirmation(None))


if __name__ == "__main__":
    unittest.main()
