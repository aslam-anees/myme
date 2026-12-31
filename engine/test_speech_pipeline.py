import unittest

import numpy as np

from speech import Kitten, spoken_dollars


class SpeechPipelineTests(unittest.TestCase):
    def test_dollar_pronunciation(self):
        self.assertEqual(spoken_dollars("$24.00 each."), "24 dollars each.")
        self.assertEqual(spoken_dollars("$1.01 and $0.20"), "1 dollar and 1 cent and 20 cents")
        self.assertEqual(spoken_dollars("$1.234"), "$1.234")

    def test_speak_empty_phoneme_result_has_clear_error(self):
        synth = Kitten.__new__(Kitten)
        synth.name = "Priya"
        synth.vocab = {"a": 1, " ": 2}
        synth.phonemes = lambda phrase, name: " "
        with self.assertRaisesRegex(ValueError, "No pronounceable speech"):
            synth.speak("")

    def test_chunk_generator_stops_rendering_when_consumer_cancels(self):
        synth = Kitten.__new__(Kitten)
        synth.name = "Priya"
        synth.max_phones = 3
        synth.vocab = {c: i for i, c in enumerate("abcdef")}
        synth.phonemes = lambda phrase, name: phrase
        calls = []
        synth._render = lambda tokens, name: calls.append(tokens) or np.array(tokens, dtype="f")

        chunks = synth.speak_chunks("abcdef")
        next(chunks)
        chunks.close()
        self.assertEqual(len(calls), 1)


if __name__ == "__main__":
    unittest.main()
