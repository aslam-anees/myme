"""Offline utterance-level speaker embeddings. No audio is kept in the profile."""

import re
import time
from functools import lru_cache
import numpy as np

from paths import MODELS

from speakers_model import NAME

MODEL = MODELS / NAME


@lru_cache(maxsize=1)
def extractor():
    import sherpa_onnx as sherpa

    return sherpa.SpeakerEmbeddingExtractor(
        sherpa.SpeakerEmbeddingExtractorConfig(model=str(MODEL), num_threads=2)
    )


def unit(vector):
    vector = np.asarray(vector, dtype="f")
    length = np.linalg.norm(vector)
    if not np.isfinite(length) or length < 1e-6:
        raise ValueError("Please record a clearer sample.")
    return vector / length


def embedding(audio):
    x = np.asarray(audio, dtype="f").reshape(-1)
    if len(x) < 16000:
        return None
    x = x[:160000]
    energy = np.sqrt(np.mean(x[: len(x) // 320 * 320].reshape(-1, 320) ** 2, axis=1))
    voiced = np.flatnonzero(energy > max(0.0006, np.percentile(energy, 95) * 0.09))
    if len(voiced) < 30:
        return None
    x = x[max(0, voiced[0] - 4) * 320 : (voiced[-1] + 5) * 320]
    model = extractor()
    stream = model.create_stream()
    stream.accept_waveform(16000, x)
    stream.input_finished()
    return unit(model.compute(stream)) if model.is_ready(stream) else None


def enroll(stop, notify):
    import sounddevice as sd
    from media_input import input_device
    from speech import make_vad

    vad = make_vad()
    extractor()
    with sd.InputStream(
        device=input_device(sd), samplerate=16000, channels=1, blocksize=640, dtype="float32"
    ) as mic:
        notify("Recording · speak alone for 8 seconds")
        blocks = []
        for _ in range(200):
            if stop.is_set():
                raise InterruptedError
            block, overflow = mic.read(640)
            if overflow:
                raise ValueError("Microphone overflow. Try again.")
            blocks.append(block[:, 0].copy())
    for block in blocks:
        peak = np.max(np.abs(block))
        vad.accept_waveform(block * min(20.0, max(1.0, 0.1 / max(peak, 1e-6))))
    vad.flush()
    speech = []
    while not vad.empty():
        speech.extend(vad.front.samples)
        vad.pop()
    if len(speech) < 64000:
        raise ValueError("I need at least 4 seconds of clear speech. Try again.")
    vectors = [embedding(part) for part in np.array_split(np.asarray(speech), 2)]
    if any(v is None for v in vectors) or vectors[0] @ vectors[1] < 0.42:
        raise ValueError("The samples did not match. Try again in a quieter place.")
    return unit(np.mean(vectors, axis=0))


def address(text):
    # Only a direct greeting by the enrolled owner can suggest a name.
    match = re.match(
        r"^(?:hi|hey|hello|dear|good (?:morning|evening|afternoon))[, ]+([^\W\d_][\w'-]{1,31})(?:[,!?.]|$)",
        text.strip(),
        re.I,
    )
    if not match:
        match = re.match(
            r"^([A-Z][^\W\d_]{1,30}),\s+(?:can|will|how|what|could|would|did|do|are|please)\b",
            text.strip(),
        )
    if match and match[1].casefold() not in {
        "there",
        "everyone",
        "all",
        "you",
        "myme",
        "me",
        "buddy",
        "guys",
        "sir",
        "folks",
    }:
        return match[1].title()


class Profiles:
    def __init__(self, archive):
        self.archive = archive
        self.people = archive.setting("people", {})
        self.pending = None

    @property
    def enabled(self):
        return "me" in self.people

    def save(self):
        self.archive.set_setting("people", self.people)

    def set_owner(self, vector):
        self.people["me"] = dict(name="Me", vector=unit(vector).tolist())
        self.pending = None
        self.save()

    def rename(self, key, name):
        name = " ".join(name.split())
        if not key.isdecimal() or key not in self.people or not 1 <= len(name) <= 48:
            raise ValueError("Choose an existing speaker and enter a name.")
        if name.casefold() in {"me", "myme", "other"}:
            raise ValueError("That label is reserved.")
        self.people[key].update(name=name, inferred=False)
        self.save()

    def label(self, key):
        if key in self.people:
            person = self.people[key]
            return person["name"] + (" ?" if person.get("inferred") else "")
        return {"assistant": "MyMe", "user": "You", "me": "Me"}.get(key, "Other")

    def identify(self, samples, text):
        if not self.enabled or samples is None:
            return ""
        # Do not teach a profile from a segment with two different voices.
        vector = None
        if len(samples) >= 64000:
            a, b = (embedding(part) for part in np.array_split(samples, 2))
            if a is not None and b is not None:
                if a @ b < 0.32:
                    self.pending = None
                    return ""
                vector = unit(a + b)
        if vector is None:
            vector = embedding(samples)
        if vector is None:
            self.pending = None
            return ""
        return self.match(vector, text)

    def match(self, vector, text):
        scores = sorted(
            (
                (float(vector @ np.asarray(p["vector"], dtype="f")), key)
                for key, p in self.people.items()
                if "vector" in p
            ),
            reverse=True,
        )
        score, key = scores[0]
        previous, self.pending = self.pending, None
        if score >= 0.50 and (len(scores) == 1 or score - scores[1][0] >= 0.08):
            if key == "me":
                if name := address(text):
                    self.pending = time.monotonic() + 15, name
                return key
        elif score < 0.30 and len(self.people) < 65:
            # Never reuse an ID after profiles are cleared. Old rows must
            # not acquire an unrelated person's name on re-enrollment.
            number = self.archive.setting("next_voice", 1)
            self.archive.set_setting("next_voice", number + 1)
            key = str(number)
            self.people[key] = dict(name=f"Other {key}", vector=vector.tolist())
            self.save()
        else:
            return ""
        if (
            previous
            and time.monotonic() <= previous[0]
            and self.people[key]["name"] == f"Other {key}"
        ):
            self.people[key].update(name=previous[1], inferred=True)
            self.save()
        return key
