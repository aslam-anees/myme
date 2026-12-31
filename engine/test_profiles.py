import os
import unittest

from voice import Brain, MODEL_LABEL
from worker import local_answer
from profile_myme import perspective


class ProfileTests(unittest.TestCase):
    def test_profile(self):
        for q in (
            "Who made you?",
            "Hey MyMe, who created you?",
            "Who is your creator?",
            "Who are you?",
        ):
            reply = local_answer(q, [])
            self.assertIn("Myme", reply)
            self.assertIn("Anees Aslam", reply)
        self.assertIn("Palestinian", local_answer("Do you support Palestine?", []))
        self.assertIn("Islam", local_answer("Do you support Islam?", []))
        self.assertIn("alaikum", local_answer("Assalamu alaikum", []))
        self.assertIsNone(local_answer("Who made your favorite song?", []))
        self.assertEqual(perspective("I missed the bus."), "")

    def test_identity_repairs_stay_local(self):
        from profile_myme import IDENTITY
        from recall import select_context
        history = [
            dict(role="user", text="Introduce yourself"),
            dict(role="assistant", text="I am Qwen3.5, a large language model developed by Tongyi Lab."),
        ]
        for question in ("Aren’t we called by me?", "Aren’t we called Miami?",
                         "Aren’t you called by me?", "Thought your name is Maimi...",
                         "I thought your name was My Me.", "Who exactly are you?",
                         "Are you Qwen3.5?", "What should I call you?"):
            self.assertEqual(local_answer(question, history), IDENTITY)
            self.assertEqual("".join(Brain().tokens(history, question)), IDENTITY)
        self.assertEqual(select_context(history, "Tell me more"), [])
        self.assertIsNone(local_answer("Where is Miami?", history))
        self.assertIsNone(local_answer("What is Qwen3.5?", history))
        self.assertIsNone(local_answer("Who are you talking about?", history))

    def test_split_self_attribution_does_not_reach_speech(self):
        from voice import guarded_tokens
        from profile_myme import IDENTITY
        for chunks in (["I am Q", "wen3", ".5, a large language model."],
                       ["I’m ", "Maimi."], ["I was developed by Tongyi Lab."]):
            self.assertEqual("".join(guarded_tokens(lambda *_: iter(chunks), [], "Hello")), IDENTITY)
        def later(*_):
            yield from ("Happy to help.", " I am Q", "wen3.5.")
        self.assertEqual("".join(guarded_tokens(later, [], "Hello")), "Happy to help.")

    def test_default_is_independent_of_download_history(self):
        from unittest.mock import patch
        from model_config import chat_model, SMALL, DESKTOP
        with patch.dict(os.environ, MYME_STAGED="0", MYME_CHAT_MODEL=""):
            self.assertEqual(chat_model().name, SMALL)
            os.environ["MYME_CHAT_MODEL"] = "1.7b"
            self.assertEqual(chat_model().name, DESKTOP)
            os.environ["MYME_STAGED"] = "1"
            self.assertEqual(chat_model().name, SMALL)

    def test_sole_model(self):
        from model_config import chat_label
        self.assertEqual(MODEL_LABEL, chat_label())
        self.assertIn(MODEL_LABEL, local_answer("What model do you use?", []))
        self.assertIn("Q4_K_M", local_answer("What model do you use?", []))

    @unittest.skipUnless(
        os.getenv("MYME_TEST_QWEN"), "requires installed private Qwen model"
    )
    def test_evidence_selection_is_a_single_valid_digit(self):
        brain = Brain()
        for size in (2, 5):
            choices = " ".join(f"[{n}] Example {n}." for n in range(1, size + 1))
            output = list(
                brain.tokens(
                    [dict(role="assistant", text="Source", evidence=size)],
                    "Question: Which example?\nEvidence: " + choices,
                )
            )
            self.assertIn("".join(output).strip(), [str(i) for i in range(1, size + 1)])

    def test_greeting_guidance_preserves_specific_questions(self):
        from profile_myme import voice_prompt

        for question in ("How do I say hi in Arabic?", "How do I say hello to Ana?"):
            self.assertEqual(voice_prompt(question), question)

    @unittest.skipUnless(
        os.getenv("MYME_TEST_QWEN"), "requires installed private Qwen model"
    )
    def test_spoken_greeting_prompt(self):
        brain = Brain()
        answer = "".join(brain.tokens([], "What do I say hi?"))
        self.assertTrue(answer.strip())
        self.assertNotIn("[Name]", answer)
        self.assertIn("Myme", "".join(brain.tokens([], "Who are you?")))

    def test_split_placeholder_is_rejected_before_playback(self):
        from voice import guarded_tokens

        def generate(history, question, retry):
            if retry:
                yield "Try saying hello."
            else:
                yield from ("Hey", "!", " I’m [", "Name", "] here.")

        answer = "".join(guarded_tokens(generate, [], "Any advice?"))
        self.assertEqual(answer, "Try saying hello.")

    def test_stream_removes_split_reasoning_and_markdown(self):
        from voice import spoken_tokens

        parts = ["<thi", "nk>private", " reasoning</th", "ink>**Paris**."]
        self.assertEqual("".join(spoken_tokens(parts)), "Paris.")
        self.assertEqual("".join(spoken_tokens(["Hello</th", "ink> there."])), "Hello there.")
        self.assertEqual("".join(spoken_tokens(["2 < ", "3 and 2*", "3"])), "2 < 3 and 2*3")

    def test_comparisons(self):
        self.assertEqual(
            local_answer("which is larger, 9.9 or 9.11", []), "9.9 is larger."
        )
        self.assertEqual(local_answer("which is smaller -3 or 4", []), "-3 is smaller.")

    @unittest.skipUnless(
        os.getenv("MYME_TEST_QWEN"), "requires installed private Qwen model"
    )
    def test_native_reference_and_reset(self):
        brain = Brain()
        for _ in range(2):
            answer = "".join(brain.tokens([], "What is the capital of France?"))
            self.assertIn("paris", answer.lower())
