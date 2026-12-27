"""Deterministic tests for local context and encrypted retrieval."""
import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from ambient import Archive
from memory import memory_turn
from recall import PreparedContext, Retriever, complete_pairs, cosine, select_context
from worker import history_for, select_turn_context


class RecallTests(unittest.TestCase):
    def test_corrected_fact_replaces_old_value(self):
        reply, facts = memory_turn("Actually my favorite drink is coffee", ["my favorite drink is tea"])
        self.assertIn("updated", reply)
        self.assertEqual(facts, ["my favorite drink is coffee"])
        self.assertEqual(memory_turn("Actually my password is hello", [])[1], [])
        self.assertEqual(memory_turn("Remember that my favorite drink is water", facts)[1],
                         ["my favorite drink is water"])
        self.assertEqual(memory_turn("Actually my hobby is chess", facts)[1], facts)

    def test_context_preserves_complete_recent_and_retrieves_old(self):
        history = []
        for topic in ("Saturn", "bread", "coffee", "Mars"):
            history += [{"role": "user", "text": "Tell me about " + topic},
                        {"role": "assistant", "text": topic + " is interesting."}]
        history += [{"role": "user", "text": "unfinished"}]
        result = select_context(history, "What about Saturn?")
        self.assertIsInstance(result, PreparedContext)
        self.assertIn("Saturn", " ".join(m["text"] for m in result))
        self.assertNotIn("unfinished", " ".join(m["text"] for m in result))
        self.assertEqual(len(complete_pairs(history)), 4)

    def test_interrupted_answer_is_marked(self):
        pairs = complete_pairs([{"role": "user", "text": "Why?"},
                                {"role": "assistant", "text": "Because", "interrupted": True}])
        self.assertIn("interrupted", pairs[0][1]["text"])

    def test_unrelated_context_does_not_displace_question(self):
        result = select_context([{"role": "user", "text": "Saturn rings"},
                                 {"role": "assistant", "text": "Ice."}],
                                "How do I bake sourdough bread?")
        self.assertEqual(result, [])

    def test_encrypted_vector_cache_and_model_scope(self):
        with tempfile.TemporaryDirectory() as d:
            archive = Archive(bytes(range(32)), Path(d) / "archive.db")
            archive.put_vector("hash", "model", (0.5, -0.5))
            self.assertEqual(archive.get_vector("hash", "model"), (0.5, -0.5))
            self.assertIsNone(archive.get_vector("hash", "other"))
            raw = archive.db.execute("SELECT data FROM vectors").fetchone()[0]
            self.assertNotIn(b"hash", raw)
            archive.clear_vectors()
            self.assertIsNone(archive.get_vector("hash", "model"))
            archive.db.close()

    def test_semantic_ranking_and_cache(self):
        calls = []
        def encode(texts, query=False, stop=None):
            calls.append((texts, query))
            return [(1.0, 0.0) if any(w in t for w in ("tea", "drink")) else (0.0, 1.0)
                    for t in texts]
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "model.gguf"
            path.write_bytes(b"test model")
            with patch("recall.model_path", return_value=path):
                retriever = Retriever(encoder=encode)
                scores = retriever.rank("What drink?", ["tea", "Saturn"], 2)
                self.assertGreater(scores[0], scores[1])
                retriever.rank("What drink?", ["tea", "Saturn"], 2)
                self.assertEqual(len(calls), 1)
                retriever.clear()
                self.assertFalse(retriever.cache)

    def test_model_failure_falls_back_and_cancellation_propagates(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "model.gguf"
            path.write_bytes(b"test")
            with patch("recall.model_path", return_value=path):
                def fail(*args, **kwargs):
                    raise ValueError("bad model")
                self.assertGreater(Retriever(encoder=fail).rank("Saturn", ["Saturn"])[0], 0)
                def cancel(*args, **kwargs):
                    raise InterruptedError()
                with self.assertRaises(InterruptedError):
                    Retriever(encoder=cancel).rank("Saturn", ["Saturn"])

    def test_rpc_timeout_and_cancel(self):
        stop = threading.Event()
        stop.set()
        request = {"id": 1, "history": ["fallback"], "context_ready": threading.Event()}
        self.assertEqual(history_for(request, "question", stop), ["fallback"])

    def test_live_retrieval_interrupt(self):
        stop = threading.Event()
        lead = type("Lead", (), {"session": True, "arm": lambda self: None,
                                 "interrupted": lambda self: True})()
        def slow(*args):
            stop.wait(1)
            return []
        with patch("recall.select_context", side_effect=slow), patch("worker.emit") as emit:
            select_turn_context([], "question", None, stop, lead, 8)
            self.assertTrue(stop.is_set())
            emit.assert_called_once_with(8, "interrupt")
