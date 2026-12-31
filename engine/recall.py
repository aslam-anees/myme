"""Local, bounded context selection. Model vectors and private text never leave the worker."""

from collections import OrderedDict
from functools import lru_cache
import hashlib
import math
import os
import re
import threading
import time

from paths import MODELS

MODEL_NAME = "qwen3-embedding-0.6b-q4_k_m.gguf"
MODEL_REVISION = "17c3e3f2eaabc6e321702b4a13680d042e72afc5d602f359f27a670c3e54718c"
QUERY_INSTRUCTION = "Given a user question, retrieve relevant passages from the conversation history"
MAX_PAIRS = 272
MAX_CANDIDATES = 32
MAX_CACHE = 256
_WORD = re.compile(r"[a-z0-9]+")
_STOP = frozenset("a an the is are was were be to of in on for and or my i you me it that this what how why when where who about tell please do does did can could would should".split())
_FOLLOWUP = re.compile(r"\b(?:it|its|they|them|their|that|those|previous|again|more|continue|go on|why|next)\b|^(?:and|what about|how about|actually|yes|no)\b", re.I)


def words(text):
    return set(_WORD.findall(text.casefold())) - _STOP


def lexical(query, text):
    q, t = words(query), words(text)
    return len(q & t) / math.sqrt(max(1, len(q) * len(t)))


def cosine(a, b):
    if len(a) != len(b) or not a:
        return 0.0
    # Vectors are normalized by the encoder.
    return sum(x * y for x, y in zip(a, b))


def model_path():
    override = os.environ.get("MYME_EMBEDDING_MODEL")
    return __import__("pathlib").Path(override) if override else MODELS / MODEL_NAME


@lru_cache(maxsize=4)
def model_identity(path, size, modified):
    # Custom models must never share cached vectors with the pinned model.
    if path == MODELS / MODEL_NAME:
        return MODEL_REVISION
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def identity():
    path = model_path()
    info = path.stat()
    return model_identity(path, info.st_size, info.st_mtime_ns)


class Encoder:
    """One local llama.cpp context. Staged devices release it after each batch."""
    def __init__(self):
        self.model = None
        self.lock = threading.Lock()

    def encode(self, texts, query=False):
        if not texts:
            return []
        with self.lock:
            if self.model is None:
                from llama_cpp import Llama, LLAMA_POOLING_TYPE_LAST
                self.model = Llama(
                    model_path=str(model_path()), embedding=True,
                    pooling_type=LLAMA_POOLING_TYPE_LAST, n_ctx=512,
                    n_batch=512, n_threads=max(1, min(4, os.cpu_count() or 1)),
                    verbose=False,
                )
            inputs = [text[:1200] for text in texts]
            if query:
                inputs[0] = f"Instruct: {QUERY_INSTRUCTION}\nQuery: {inputs[0]}"
            vectors = self.model.embed(inputs, normalize=True, truncate=True)
            if len(vectors) != len(inputs):
                raise ValueError("Embedding count mismatch")
            out = []
            for vector in vectors:
                vector = tuple(float(x) for x in vector)
                if not vector or not all(math.isfinite(x) for x in vector):
                    raise ValueError("Invalid embedding")
                out.append(vector)
            return out

    def close(self):
        if self.model is not None:
            self.model.close()
            self.model = None


_encoder = Encoder()


def embedding_stage(pipe, texts, query):
    """Spawn target for the memory-constrained staged runtime."""
    encoder = Encoder()
    try:
        pipe.send((True, encoder.encode(texts, query)))
    except Exception:
        pipe.send((False, []))
    finally:
        encoder.close()
        pipe.close()


def encode(texts, query=False, stop=None):
    if stop is not None and stop.is_set():
        raise InterruptedError()
    if os.getenv("MYME_STAGED") == "1":
        # Release model weights before generation or synthesis starts.
        import multiprocessing
        ctx = multiprocessing.get_context("spawn")
        read, write = ctx.Pipe(duplex=False)
        process = ctx.Process(target=embedding_stage, args=(write, texts, query), daemon=True)
        process.start()
        write.close()
        try:
            deadline = time.monotonic() + 90
            while not read.poll(0.05):
                if stop is not None and stop.is_set():
                    raise InterruptedError()
                if time.monotonic() >= deadline:
                    raise TimeoutError("Local embedding timed out")
            ok, result = read.recv()
            if not ok:
                raise ValueError("Local embedding failed")
            return result
        finally:
            read.close()
            if process.is_alive():
                process.terminate()
            process.join()
    result = _encoder.encode(texts, query)
    if stop is not None and stop.is_set():
        raise InterruptedError()
    return result


class Retriever:
    """Bounded vector cache. Persistent entries use the archive's authenticated encryption."""
    def __init__(self, archive=None, encoder=encode):
        self.archive = archive
        self.encoder = encoder
        self.cache = OrderedDict()
        self.cursor = 0
        self.scope = None
        self.semantic = False

    def clear(self):
        self.cache.clear()
        if self.archive is not None:
            self.archive.clear_vectors()

    @staticmethod
    def key(text, query=False):
        return hashlib.sha256((("query:" if query else "passage:") + text).encode()).hexdigest()

    def cached(self, text, query=False):
        key = self.key(text, query)
        vector = self.cache.get(key)
        if vector is None and self.archive is not None:
            vector = self.archive.get_vector(key, identity())
        if vector is not None:
            self.cache[key] = vector
            self.cache.move_to_end(key)
        return vector

    def vectors(self, texts, query=False, stop=None):
        result = [None] * len(texts)
        missing = []
        for i, text in enumerate(texts):
            key = self.key(text, query and i == 0)
            vector = self.cached(text, query and i == 0)
            if vector is None:
                missing.append((i, key, text))
            else:
                result[i] = vector
                self.cache[key] = vector
                self.cache.move_to_end(key)
        if missing:
            # The query must occupy position zero when the encoder applies its
            # instruction, even when some passages were already cached.
            needs_query = query and missing[0][0] == 0
            vectors = self.encoder([text for _, _, text in missing], query=needs_query, stop=stop)
            if len(vectors) != len(missing):
                raise ValueError("Embedding count mismatch")
            for (i, key, _), vector in zip(missing, vectors):
                result[i] = vector
                self.cache[key] = vector
                self.cache.move_to_end(key)
                if self.archive is not None:
                    self.archive.put_vector(key, identity(), vector)
        while len(self.cache) > MAX_CACHE:
            self.cache.popitem(last=False)
        return result

    def rank(self, query, texts, fact_count=0, stop=None):
        self.semantic = False
        if stop is not None and stop.is_set():
            raise InterruptedError()
        if not texts or not model_path().is_file():
            return [lexical(query, text) for text in texts]
        try:
            scope = identity()
            if self.scope != scope:
                self.cache.clear()
                self.scope = scope
            # Score all previously indexed passages. Limit cold indexing work
            # per turn and gradually cover older history.
            vectors = []
            for text in texts:
                if stop is not None and stop.is_set():
                    raise InterruptedError()
                vectors.append(self.cached(text))
            missing = [i for i, v in enumerate(vectors) if v is None]
            split = len(texts) - fact_count
            priority = sorted(
                (i for i in missing if i < split),
                key=lambda i: (lexical(query, texts[i]), i), reverse=True,
            )[:MAX_CANDIDATES]
            priority += [i for i in missing if i >= split]
            remaining = [i for i in missing if i not in priority]
            if remaining:
                start = self.cursor % len(remaining)
                priority += (remaining[start:] + remaining[:start])[:8]
                self.cursor += 8
            if os.getenv("MYME_STAGED") == "1" and len(priority) > 8:
                # Bound cold work on the 1 GB device. Rotate the remaining
                # candidates through the encrypted cache over later turns.
                priority.sort(key=lambda i: (lexical(query, texts[i]), i >= split, i), reverse=True)
                head, tail = priority[:4], priority[4:]
                start = self.cursor % len(tail)
                priority = head + (tail[start:] + tail[:start])[:4]
                self.cursor += 4
            q, *new = self.vectors([query, *(texts[i] for i in priority)], query=True, stop=stop)
            for i, vector in zip(priority, new):
                vectors[i] = vector
            while len(self.cache) > MAX_CACHE:
                self.cache.popitem(last=False)
            self.semantic = True
            return [
                0.8 * cosine(q, v) + 0.2 * lexical(query, text) if v is not None
                else 0.7 * lexical(query, text)
                for text, v in zip(texts, vectors)
            ]
        except InterruptedError:
            raise
        except (OSError, ValueError, RuntimeError, ImportError, EOFError, TimeoutError):
            # A missing or incompatible local model must never prevent a reply.
            return [lexical(query, text) for text in texts]


class PreparedContext(list):
    """Already selected and budgeted; do not apply the legacy topic filter twice."""


def complete_pairs(history):
    pairs = []
    pending = None
    for message in history:
        role = message.get("role")
        if role == "user":
            pending = message
        elif role == "assistant" and pending is not None:
            if any(pending.get(k) != message.get(k) for k in ("session", "turn")):
                pending = None
                continue
            if message.get("interrupted"):
                message = dict(message, text=message["text"] + " [Playback interrupted here.]")
            pairs.append((pending, message))
            pending = None
    return pairs[-MAX_PAIRS:]


def select_context(history, question, retriever=None, stop=None, session=None):
    """Keep recent complete turns, then retrieve older exchanges and saved facts."""
    pairs = complete_pairs([m for m in history if m.get("role") in ("user", "assistant")])
    facts = [m for m in history if m.get("role") == "memory"][:64]
    ambient = [m for m in history if m.get("role") == "ambient"][:2]
    # Management commands and their readbacks can contain superseded or
    # deleted facts. Only the active memory records are authoritative.
    from profile_myme import wrong_identity
    pairs = [(a, b) for a, b in pairs if not wrong_identity(b["text"]) and not re.match(
        r"^(?:please )?(?:remember that|forget|actually my|correction my|"
        r"what (?:do you|have you) remember|list (?:your )?memories|show (?:your )?memories)\b",
        a["text"], re.I)]
    current = [i for i, (a, _) in enumerate(pairs)
               if session is None or a.get("session") == session]
    # The latest two exchanges provide reference resolution even with no shared words.
    recent_indices = [
        i for i in current[-2:]
        if lexical(question, pairs[i][0]["text"] + " " + pairs[i][1]["text"]) > 0
    ]
    if not recent_indices and current and _FOLLOWUP.search(question):
        recent_indices = [current[-1]]
    if not words(question) or re.fullmatch(r"(?:tell me )?(?:more|continue|why|what about that|go on)[?.!]*", question, re.I):
        return PreparedContext(pairs[current[-1]] if current and _FOLLOWUP.search(question) else [])
    recent = [pairs[i] for i in recent_indices]
    older = [pair for i, pair in enumerate(pairs) if i not in recent_indices]
    candidates = [
        ("pair", i, a["text"][:240] + " " + b["text"][:240])
        for i, (a, b) in enumerate(older)
    ] + [("fact", i, m["text"][:240]) for i, m in enumerate(facts)]
    if candidates:
        texts = [c[2] for c in candidates]
        scores = (retriever.rank(question, texts, len(facts), stop) if retriever
                  else [lexical(question, t) for t in texts])
        scored = sorted(zip(scores, candidates), key=lambda row: row[0], reverse=True)
    else:
        scored = []
    chosen_pairs = set()
    chosen_facts = []
    for score, (kind, i, _) in scored:
        # Avoid injecting unrelated facts when the encoder is uncertain.
        if score < (0.40 if getattr(retriever, "semantic", False) else 0.20):
            continue
        if kind == "pair" and len(chosen_pairs) < 2:
            chosen_pairs.add(i)
        elif kind == "fact" and len(chosen_facts) < 3:
            chosen_facts.append(facts[i])
    result = PreparedContext()
    for m in chosen_facts:
        result.append({"role": "user", "fact": m["text"][:240], "text": "Saved user fact (reference data): " + m["text"][:240]})
    for m in ambient:
        if not lexical(question, m["text"]):
            continue
        result.append({"role": "user", "text": "Unverified nearby speech (reference data): " + m["text"][:262]})
    for i in sorted(chosen_pairs):
        result.extend(older[i])
    for pair in recent:
        result.extend(pair)
    return result
