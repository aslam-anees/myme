import unittest

from memory import memory_turn, relevant_memories, MAX_MEMORIES


class MemoryTests(unittest.TestCase):
    def test_remember_recall_forget(self):
        reply, items = memory_turn("Remember that I like coffee", [])
        self.assertTrue(reply)
        self.assertEqual(items, ["I like coffee"])
        self.assertIn("coffee", memory_turn("What do you remember?", items)[0])
        self.assertEqual(memory_turn("Forget I like coffee", items)[1], [])
        self.assertEqual(items, ["I like coffee"])

    def test_sensitive_and_duplicates(self):
        self.assertEqual(memory_turn("Remember that my password is abc", [])[1], [])
        self.assertEqual(
            memory_turn("Remember that I like coffee", ["I like coffee"])[1],
            ["I like coffee"],
        )

    def test_bound_and_unrelated(self):
        items = [str(i) for i in range(MAX_MEMORIES)]
        self.assertEqual(memory_turn("Remember that I like coffee", items)[1], items)
        self.assertIsNone(memory_turn("Do you remember coffee?", items)[0])
        self.assertEqual(
            relevant_memories("Tell me about coffee", ["I like coffee", "I like tea"]),
            ["I like coffee"],
        )

    def test_forget_requires_exact_match(self):
        items = ["I like coffee", "I like tea"]
        self.assertEqual(memory_turn("Forget coffee", items)[1], items)
        self.assertEqual(memory_turn("Forget everything", items)[1], [])


if __name__ == "__main__":
    unittest.main()
