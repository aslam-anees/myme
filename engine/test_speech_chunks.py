import unittest

import numpy as np

from speech import Kitten


class SpeechChunkTests(unittest.TestCase):
    def test_stream_matches_speak_without_extra_splits(self):
        synth = Kitten.__new__(Kitten)
        synth.name = "Priya"
        synth.max_phones = 10
        synth.vocab = {c: i for i, c in enumerate("abc .")}
        synth.phonemes = lambda phrase, name: phrase
        calls = []

        def render(tokens, name):
            calls.append((tokens, name))
            return np.array(tokens, dtype="f")

        synth._render = render
        phrase = "abc abc. abc abc."
        stream = synth.speak_chunks(phrase, "Serena")
        self.assertEqual(calls, [])
        chunks = list(stream)
        streamed_calls = calls[:]
        calls.clear()
        np.testing.assert_array_equal(
            np.concatenate(chunks), synth.speak(phrase, "Serena")
        )
        self.assertEqual(calls, streamed_calls)
        self.assertEqual([len(tokens) for tokens, _ in calls], [8, 8])
        self.assertTrue(all(name == "Serena" for _, name in calls))

    def test_unpronounceable(self):
        synth = Kitten.__new__(Kitten)
        synth.name = "Priya"
        synth.vocab = {}
        synth.phonemes = lambda phrase, name: phrase
        with self.assertRaises(ValueError):
            list(synth.speak_chunks("!"))


if __name__ == "__main__":
    unittest.main()
