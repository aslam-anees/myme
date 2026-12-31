"""Shared offline speech. All input stays in memory and model files are local."""

import os
import sys
from enum import Enum
from difflib import SequenceMatcher
import re
import tempfile
from pathlib import Path

import numpy as np
import audio_log

from paths import DATA, KITTEN, ASR, VAD, MODELS, cactus_cache

# Priya uses the Hindi voice style with English phonemes.
VOICES = {"Priya": "hi", "Serena": "en", "Grace": "en", "Danny": "en"}
PREFERENCE = DATA / "voice.txt"


def selected_voice():
    name = os.getenv("MYME_VOICE", "").title()
    if name not in VOICES:
        try:
            name = PREFERENCE.read_text(encoding="ascii").strip()
        except (OSError, UnicodeError):
            pass
    return name if name in VOICES else "Priya"


def save_voice(name):
    if name not in VOICES:
        raise ValueError("Unknown voice")
    with tempfile.NamedTemporaryFile(dir=DATA, delete=False) as f:
        f.write(name.encode("ascii"))
    Path(f.name).replace(PREFERENCE)


def spoken_dollars(text):
    """Expand decimal dollar amounts for speech without changing display text."""
    def expand(match):
        dollars, cents = map(int, match.groups())
        parts = []
        if dollars or not cents:
            parts.append(f"{dollars} dollar" + ("" if dollars == 1 else "s"))
        if cents:
            parts.append(f"{cents} cent" + ("" if cents == 1 else "s"))
        return " and ".join(parts)

    return re.sub(r"(?<!\w)\$(\d{1,7})\.(\d{2})(?!\w)", expand, text)


class Kitten:
    """Phonemize the whole sentence so names, inflections and numbers survive."""

    def __init__(self):
        import onnxruntime as ort
        from misaki.espeak import EspeakFallback

        self.name = selected_voice()
        self.espeak = EspeakFallback
        self.english = {}
        # Bound activation memory by splitting long phoneme sequences.
        # The board profile also runs this limit on the desktop simulator.
        self.max_phones = 180 if os.getenv("MYME_STAGED") == "1" else 300
        options = ort.SessionOptions()
        options.add_session_config_entry("session.disable_prepacking", "1")
        # Reuse the CPU arena across chunks on the staged profile. Disabling
        # it caused the system allocator to retain a new set of activation
        # pages on each chunk, pushing long replies over the stage limit.
        options.enable_cpu_mem_arena = os.getenv("MYME_STAGED") == "1"
        options.enable_mem_pattern = False
        options.intra_op_num_threads = 3 if os.getenv("MYME_STAGED") == "1" else 4
        options.inter_op_num_threads = 1
        options.add_session_config_entry("session.intra_op.allow_spinning", "0")
        self.model = ort.InferenceSession(
            str(KITTEN / "kitten_tts_2_mini_int4.onnx"), options, providers=["CPUExecutionProvider"]
        )
        import json
        self.vocab = json.loads((KITTEN / "vocab.json").read_text(encoding="utf-8"))
        self.styles = {}
        for language in set(VOICES.values()):
            with np.load(KITTEN / f"voices_{language}.npz") as pack:
                self.styles.update({key: pack[key].astype("f") for key in pack.files})

    def phonemes(self, phrase, name):
        from types import SimpleNamespace

        british = False
        if british not in self.english:
            self.english[british] = self.espeak(british=british)
        text = re.sub(r"\bmyme\b", "My Me", phrase, flags=re.I)
        text = re.sub(r"\bwi-?fi\b", "Wi-Fi", text, flags=re.I)
        text = re.sub(r"[*_`#]", "", text).replace("’", "'").strip()
        result, _ = self.english[british](SimpleNamespace(text=spoken_dollars(text)))
        return result or ""

    def speak(self, phrase, name=None):
        audio = list(self.speak_chunks(phrase, name))
        return np.concatenate(audio) if len(audio) > 1 else audio[0]

    def speak_chunks(self, phrase, name=None):
        name = name or self.name
        phones = self.phonemes(phrase, name)
        symbols = [c for c in phones if c in self.vocab]
        if not symbols or all(c.isspace() for c in symbols):
            raise ValueError("No pronounceable speech")
        # Phonemize once. Prefer sentence or word boundaries when splitting
        # bounded model inputs, including a hard split for an unusually long word.
        while symbols:
            end = min(len(symbols), self.max_phones)
            if end < len(symbols):
                candidates = range(end, self.max_phones // 2, -1)
                punctuation = next(
                    (i for i in candidates if symbols[i - 1] in ".,!?;:"), None
                )
                space = next((i for i in candidates if symbols[i - 1] == " "), None)
                end = punctuation or space or end
            tokens = [self.vocab[c] for c in symbols[:end]]
            audio = self._render(tokens, name)
            if end < len(symbols) and symbols[end - 1] not in ".,!?;:":
                # A model input limit is not a sentence break. Keep 35 ms
                # after the last audible sample at a plain word boundary.
                active = np.flatnonzero(np.abs(audio) > 0.002)
                if active.size and active[-1] + 841 < len(audio):
                    audio = audio[: active[-1] + 841]
                    audio[-240:] *= np.linspace(1, 0, 240, dtype="f")
            yield audio
            symbols = symbols[end:]
            while symbols and symbols[0] == " ":
                symbols.pop(0)

    def _render(self, tokens, name):
        ids = [0, *tokens, 10, 0]
        style = self.styles[name.lower()]
        samples, durations = self.model.run(
            None,
            {
                "input_ids": np.array([ids], dtype=np.int64),
                "style": style[min(len(ids) - 1, len(style) - 1)][None, :],
                "speed": np.array([0.98], dtype="f"),
            },
        )
        samples = np.clip(samples.astype("f").reshape(-1), -1, 1)
        total = max(1, int(durations.sum()))
        trail = max(0, int(durations.reshape(-1)[-1]) - 1) * max(1, round(len(samples) / total))
        if 0 < trail < len(samples):
            samples = samples[:-trail]
        if not samples.size:
            raise ValueError("Empty speech")
        # Keep natural pauses but avoid long gaps between synthesized sentences.
        indices = np.flatnonzero(abs(samples) > 0.002)
        if len(indices):
            samples = samples[max(0, indices[0] - 1200) : indices[-1] + 3600]
        # Match the nominal gain of cached greetings. Round off only loud
        # peaks instead of turning down a whole chunk for one transient.
        samples *= 1.8
        loud = np.abs(samples) > 0.8
        peaks = samples[loud]
        samples[loud] = np.sign(peaks) * (
            0.8 + 0.13 * np.tanh((abs(peaks) - 0.8) / 0.13)
        )
        # A slightly longer edge ramp suppresses clicks at chunk joins while
        # remaining short enough not to soften consonants.
        ramp = np.linspace(0, 1, min(240, len(samples) // 2), dtype="f")
        if len(ramp):
            samples[: len(ramp)] *= ramp
            samples[-len(ramp) :] *= ramp[::-1]
        return samples


# Older diagnostic scripts import this name.
Kokoro = Kitten


def command_text(text):
    # The previous English recognizer returned bare lowercase words. Preserve
    # that contract for local routing while retaining internal punctuation.
    text = text.lower().replace("’", "'").strip(" \t\n.!?,")
    text = re.sub(
        r"(?<=\d)\s*([+×÷=−-])\s*(?=\d)",
        lambda m: (
            " "
            + {
                "+": "plus",
                "×": "times",
                "÷": "divided by",
                "−": "minus",
                "-": "minus",
                "=": "equals",
            }[m[1]]
            + " "
        ),
        text,
    )
    return re.sub(r"\s+", " ", text.replace(", ", " ")).strip()


def make_vad(silence=0.8):
    import sherpa_onnx as sherpa

    config = sherpa.VadModelConfig(
        silero_vad=sherpa.SileroVadModelConfig(
            model=str(VAD),
            threshold=0.40,
            min_silence_duration=silence,
            min_speech_duration=0.16,
            window_size=512,
            max_speech_duration=20,
        )
    )
    return sherpa.VoiceActivityDetector(config, buffer_size_in_seconds=30)


class InputIssue(Enum):
    SILENT = "No mic signal. Check microphone access, mute and input device."
    NO_SPEECH = "Audio received, but no speech detected. Try speaking closer."
    UNCLEAR = "I heard speech but couldn't make out the words. Please repeat."


class Moonshine:
    name = "Moonshine"

    def __init__(self, with_vad=True):
        import sherpa_onnx as sherpa

        self.model = sherpa.OfflineRecognizer.from_moonshine_v2(
            encoder=str(ASR / "encoder_model.ort"),
            decoder=str(ASR / "decoder_model_merged.ort"),
            tokens=str(ASR / "tokens.txt"),
            num_threads=3,
        )
        self.vad = make_vad() if with_vad else None

    def transcribe(self, samples):
        samples = np.asarray(samples, dtype=np.float32).reshape(-1)
        if not samples.size or not np.all(np.isfinite(samples)):
            return ""
        samples = np.clip(samples, -1.0, 1.0)
        # Prefer exact agreement. Recover minor variations without accepting
        # arbitrary words from four unrelated guesses.
        first = self.decode(samples)
        # Long utterances are decoded once to keep interaction latency bounded.
        if len(samples) > 4 * 16000:
            return first
        seen = {command_text(first): first}
        votes = {command_text(first): 1}
        for offset in (800, 1600, 2400):
            candidate = self.decode(np.pad(samples, (offset, offset)))
            key = command_text(candidate)
            votes[key] = votes.get(key, 0) + 1
            if key and (votes[key] >= 3 or (offset == 800 and votes[key] == 2)):
                return seen[key]
            seen.setdefault(key, candidate)
        candidates = [key for key in seen if key]
        # After a disagreement, finish the vote. Avoid picking the first
        # repeated guess in a 2–2 split (especially numbers and negations).
        winners = [key for key in candidates if votes[key] >= 2]
        if len(winners) == 1:
            return seen[winners[0]]
        if len(winners) > 1:
            return ""
        if len(candidates) == 1:
            return seen[candidates[0]]

        def similarity(a, b):
            return SequenceMatcher(None, a.split(), b.split(), autojunk=False).ratio()

        if candidates:
            best = max(
                candidates, key=lambda a: sum(similarity(a, b) for b in candidates)
            )
            if any(similarity(best, b) >= 0.72 for b in candidates if b != best):
                return seen[best]
            # Only retry rejected short speech. Two independent rate changes
            # must corroborate the same original hypothesis.
            if 8000 <= len(samples) <= 32000 and np.ptp(samples) > 0.02:
                axis = np.arange(len(samples))

                def adjusted(rate):
                    audio = np.interp(np.arange(0, len(samples), rate), axis, samples)
                    return command_text(self.decode(audio.astype("f")))

                key = adjusted(0.95)
                if key in candidates and adjusted(1.05) == key:
                    return seen[key]
        return ""

    def decode(self, samples):
        samples = np.asarray(samples, dtype=np.float32).reshape(-1)
        if not samples.size:
            return ""
        stream = self.model.create_stream()
        audio_log.feed(samples)
        stream.accept_waveform(16000, samples)
        self.model.decode_stream(stream)
        audio_log.end(stream.result.text.strip())
        return stream.result.text.strip()


class Futo:
    name = "FUTO Medium INT8 c128r24"

    def __init__(self, with_vad=True):
        from asr_native import native

        self.engine = native(MODELS / "asr4all-m/et", "stream_c128r24")
        self.vad = make_vad() if with_vad else None

    def transcribe(self, samples):
        try:
            audio_log.feed(samples)
            text = self.engine.decode_offline(samples).strip()
            audio_log.end(text)
            return text
        finally:
            # The upstream decoder retains PCM and token history until reset.
            self.engine.reset()


SMALL_FILES = (
    "encoder.ort",
    "adapter.ort",
    "cross_kv.ort",
    "decoder_kv.ort",
    "frontend.model.ort",
    "frontend.weights.ort",
    "streaming_config.json",
    "tokenizer.bin",
)
SMALL_FOLDER = (
    "moon-stream/download.moonshine.ai/model/small-streaming-en/quantized_26_11_02"
)


def public_vocabulary():
    """Optional public words only. Neither chat history nor memory is read here."""
    raw = os.getenv("MYME_ASR_TERMS")
    if raw is None:
        try:
            with (DATA / "speech-terms.txt").open(encoding="utf-8") as source:
                raw = source.read(2048)
        except (OSError, UnicodeError):
            return ()
    terms = (line.strip() for line in raw[:2048].splitlines())
    return tuple(
        dict.fromkeys(
            term for term in terms if re.fullmatch(r"[\w][\w .'-]{1,47}", term)
        )
    )[:16]


def sensitive_speech(text):
    sensitive = r"\b(?:no|never|not|don't|stop|cancel|forget|remember|timer|remind|set|start|send|call|open|delete|search|look up|play|save|turn on|turn off)\b"
    return bool(re.search(sensitive, text))


def reconcile_speech(original, enhanced):
    from profile_myme import companion_answer

    raw, clean = command_text(original), command_text(enhanced)
    if raw == clean:
        return enhanced
    if sensitive_speech(raw) or sensitive_speech(clean):
        return ""
    if re.findall(r"\d+", raw) != re.findall(r"\d+", clean):
        return ""
    if companion_answer(raw, []):
        return original
    return enhanced or original


class Whistle:
    name = "Cactus Whistle"
    # Local decoder hints, never executable instructions or transcript replacements.
    hints = (
        "When is",
        "When was",
        "I meant",
        "I am planning",
        "MyMe",
        "DuckDuckGo",
        "tomorrow",
    )

    def __init__(self, with_vad=True):
        cactus_cache()
        os.environ.update(CACTUS_TELEMETRY="0", HF_HUB_OFFLINE="1")
        import cactus

        weights = MODELS / "whistle.cact"
        self.model = cactus.Whistle(weights=weights if weights.is_file() else None)
        self.vad = make_vad() if with_vad else None
        self.topic = ""
        self.spelling = ""
        self.vocabulary = public_vocabulary()

    def context(self, lead):
        # Only reuse the user's active public title. Drop it on topic changes.
        active, title, _ = getattr(lead, "film_focus", (False, None, None))
        self.topic = title if active and title else ""
        base = self.topic.split(" ", 1)[0]
        self.spelling = base if re.fullmatch(r"[A-Za-z]{3,12}", base) else ""

    def transcribe(self, samples):
        audio = np.asarray(samples, dtype=np.float32).reshape(-1)
        if not audio.size or not np.isfinite(audio).all():
            return ""
        from clear_audio import denoise

        enhanced = denoise(audio)
        text = self._decode(enhanced)
        if enhanced is audio:
            return text
        # Only noisy utterances pay for a second decode. Never use an inferred
        # command when enhancement changes the action, a number, or a negation.
        original = self._decode(audio)
        return reconcile_speech(original, text)

    def _decode(self, audio):
        # Keep dynamics intact. One bounded gain per turn, ignoring isolated taps.
        peak = float(np.percentile(np.abs(audio), 99.9))
        if peak < 1e-5:
            return ""
        gain = min(6.0, max(0.6, 0.55 / peak))
        audio = np.clip(audio * gain, -1.0, 1.0)
        hints = self.hints + self.vocabulary
        if self.topic and self.topic not in hints:
            hints += (self.topic,)
        audio_log.feed(audio)
        result = self.model.transcribe(audio, language="en", keywords=hints)
        audio_log.end(result.get("text"))
        text = (result.get("text") or "").strip(' \n\t"“”')
        # Retry only a short, garbled spelled correction in an active film exchange.
        # Require an explicit correction and the original trailing digit in both passes.
        match = re.fullmatch(
            r"i meant (?:[a-z]+ ){0,3}([a-z]{1,3})([2-9])", command_text(text)
        )
        if (
            self.spelling
            and match
            and len(audio) <= 64000
            and self.spelling.casefold().endswith(match[1])
        ):
            spelled = "-".join(self.spelling.upper())
            letters = r"[ -]".join(self.spelling.lower())
            suffix = letters + r"[ -]?" + match[2]
            # The original must contain "I meant". A retry that only recovers
            # the letters needs independent agreement at a second speed.
            confirmations = 0
            for rate in (1.05, 1.04, 1.03, 1.06):
                retry = np.interp(
                    np.arange(0, len(audio), rate), np.arange(len(audio)), audio
                ).astype("f")
                hints = ["I meant", spelled] if rate in (1.05, 1.04) else [spelled]
                audio_log.feed(retry)
                second = self.model.transcribe(retry, language="en", keywords=hints)
                audio_log.end(second.get("text"))
                candidate = command_text(second.get("text") or "")
                if re.fullmatch(r"i met " + suffix, candidate):
                    confirmations += 1
                if confirmations >= 2 or re.fullmatch(r"i meant " + suffix, candidate):
                    return f"I meant {spelled} {match[2]}."
            # Avoid sending a garbled correction to search.
            return ""
        return text


def asr_mode():
    override = os.getenv("MYME_ASR")
    if override:
        return override
    from tinyasr_backend import ready

    if ready(DATA, MODELS):
        return "tinyasr"
    runtime = DATA / "moon-phased/moonshine_voice"
    lib = {"darwin": "libmoonshine.dylib", "linux": "libmoonshine.so"}.get(sys.platform)
    if lib and (runtime / lib).is_file() and (runtime / "__init__.py").is_file():
        medium = SMALL_FOLDER.replace("small-", "medium-")
        if all((MODELS / medium / f).is_file() for f in SMALL_FILES):
            return "moon-medium"
        if all((MODELS / SMALL_FOLDER / f).is_file() for f in SMALL_FILES):
            return "moon-small"
    return "moon"


def recognizer_class():
    mode = asr_mode()
    if mode == "tinyasr":
        from tinyasr_backend import TinyASR

        return TinyASR
    if mode == "whistle":
        return Whistle
    if mode == "moon-medium":
        from moon_stream import PrimaryMedium

        return PrimaryMedium
    if mode == "moon-small":
        from moon_stream import PrimarySmall

        return PrimarySmall
    if mode == "moon-hybrid":
        from moon_stream import HybridTiny

        return HybridTiny
    if mode == "moon-tiny":
        from moon_stream import MoonStream

        return MoonStream
    return Futo if mode == "futo" else Moonshine


def make_recognizer(with_vad=True):
    cls = recognizer_class()
    return cls(with_vad=with_vad)


def live_vad():
    return make_vad(silence=0.56 if os.getenv("MYME_ENDPOINT") == "fixed" else 0.48)


def spoken_question(text):
    """Strip a spoken restart only before a complete question or lookup."""
    q = command_text(text)
    return re.sub(
        r"^(?:(?:wait|sorry|actually|well|(?:i )?ask(?:ed)?|i was asking|i mean|i meant)[.!?, ]+)+"
        r"(?=(?:what|when|where|why|which|who|how|is|are|will|did|does|has|can you|could you|check|look up|search for)\b)",
        "",
        q,
    )


def pause_ms(text):
    """Silence budget from the last voiced sample, only for live chat."""
    q = command_text(text)
    if os.getenv("MYME_ENDPOINT") == "patient" or not q:
        return 1400
    mode = asr_mode()
    if re.search(
        r"\b(?:i ask(?:ed)?|i was asking|i meant|wait|when is|when will|what about|"
        r"actually|let me think|hold on|hang on|how do i say|what i mean is)$", q
    ):
        return 1400
    if re.match(
        r"^when (?:is|will|was|does|did) ", spoken_question(text)
    ) and not re.search(
        r"\b(?:release[ds]?|releasin[g']?|come out|coming out|start|end|open|close|arrive|begin)\b",
        q,
    ):
        return 1050
    if mode == "whistle":
        if q in ("who made you", "who are you", "what can you do", "what time is it", "can you hear me"):
            return 620
        # A complete read-only question can close sooner. Keep the long guard
        # for unfinished locations, imperative commands and their qualifiers.
        if re.fullmatch(r"(?:who directed it|what about tomorrow|when (?:is|was|will|does) .+ (?:releas(?:e|ed|ing)|come out))", q):
            return 560
        if re.fullmatch(r"(?:what(?: is|'s) (?:the )?)?(?:weather|forecast) in .+?(?: today| tomorrow| tonight)", q):
            return 620
    if mode in ("moon-tiny", "moon-hybrid", "moon-small", "moon-medium", "whistle") and re.search(
        r"^(?:please )?(?:set|start|find|search|play|send|call|open|remind) |"
        r"\b(?:weather|forecast)\b|\b(?:too|four|two|off|fore)$",
        q,
    ):
        return 1400
    if mode == "futo":
        # Short statements and commands often gain a qualifier after a pause.
        # FUTO can punctuate homophones of unfinished prepositions as final.
        if q in ("hello", "hi", "yes", "no", "thanks", "thank you", "goodbye"):
            return 480
        if (
            len(q.split()) <= 5
            or re.search(r"\b(?:four|too|two|off|fore|uh|um)$", q)
            or re.match(
                r"^(?:please )?(?:set|start|stop|cancel|find|search|play|send|call|open|book|remind) ",
                q,
            )
        ):
            return 1400
    if re.search(
        r"(?:^| )(?:a|an|the|on|at|for|in|to|of|by|from|and|or|but|with|about|"
        r"because|if|then|like|my|your|are|was|can|could|would|please|uh|um|"
        r"tell me|show me|look up|search|find|play|hear|forecast|weather|how much|"
        r"i want|i need|i think|i mean|let me|what|when|where|why|how)$",
        q,
    ) or text.rstrip().endswith((",", "...", "…", "-")):
        return 1400
    # Short fragments and requests that can still acquire arguments
    # deserve extra room, even when ASR has inserted a full stop.
    if len(q.split()) <= 4 and q not in (
        "hello",
        "hi",
        "yes",
        "no",
        "thanks",
        "thank you",
        "goodbye",
    ):
        return 940
    if q.endswith(" is") and not q.endswith("it is"):
        return 1200
    if re.match(
        r"^(?:please )?(?:set|start|cancel|find|search|play|send|call|open) ", q
    ):
        return 880
    return 480


class Capture:
    """One bounded utterance. Use VAD only to locate speech, not to splice words."""

    def __init__(self, ears, adaptive=False):
        self.adaptive = adaptive
        mode = asr_mode()
        self.decoder_gain = mode == "whistle"
        self.gated = mode in ("moon-small", "moon-medium")
        self.stream_gain = None
        self.first = self.last = self.pending = None
        self.deadline = self.guard = self.count = 0
        self.levels = []
        self.ears = ears
        self.blocks = []
        self.filtered = []
        self.stream_blocks = []
        self.sent = 0
        self.feed = getattr(ears, "feed", None)
        self.dc = None
        # One-pole 65 Hz high-pass at 16 kHz, continuous across mic blocks.
        self.decay = np.exp((-2 * np.pi * 65 / 16000) * np.arange(1, 641))
        self.started = False
        self.peak = self.envelope = 0.0
        ears.vad.reset()

    def push(self, block):
        block = np.asarray(block, dtype=np.float32).reshape(-1)
        if not block.size:
            return False
        if not np.isfinite(block).all():
            raise BufferError("Invalid microphone samples")
        self.blocks.append(block)
        if self.dc is None:
            self.dc = float(block[0])
        clean = np.empty_like(block)
        for pos in range(0, len(block), 640):
            x = block[pos : pos + 640]
            d = self.decay[: len(x)]
            low = d * (self.dc + (1 - d[0]) * np.cumsum(x / d))
            self.dc = float(low[-1])
            clean[pos : pos + len(x)] = x - low
        self.filtered.append(clean)
        audio_log.block("03-processed", clean)
        vad = self.ears.vad
        # Bound gain and release it slowly so pauses stay quiet. Preserve the
        # original blocks for one constant gain across the recognized phrase.
        peak = float(np.max(np.abs(block)))
        self.peak = max(self.peak, peak)
        # Ignore isolated spikes when estimating level. A tap on the case
        # should not turn down the following second of quiet speech.
        k = max(1, len(clean) // 50)
        level = float(np.partition(np.abs(clean), -k)[-k])
        self.envelope = max(level, 0.86 * self.envelope)
        gain = min(64.0, max(1.0, 0.05 / max(self.envelope, 1e-6)))
        amplified = np.clip(clean * gain, -1, 1)
        audio_log.block("04-vad", amplified)
        vad.accept_waveform(amplified)
        self.started |= vad.is_speech_detected()
        if self.feed:
            if self.gated:
                if self.started:
                    self._queue_speech(clean)
            else:
                self.stream_blocks.append(amplified)
            if self.pending is None and self.stream_blocks:
                self._feed_new()
        self.count += len(block)
        if self.adaptive:
            self.levels.append(float(np.sqrt(np.mean(clean * clean))))
            if not vad.empty():
                segment = vad.front
                if self.first is None:
                    self.first = segment.start
                self.last = segment.start + len(segment.samples)
                vad.pop()
                # Decode provisionally. No text is emitted or routed until the
                # pause expires. The mic queue remains open during inference.
                if self.feed:
                    self._feed_new()
                    self.sent = 0
                self.pending = self.ears.transcribe(
                    self._samples(self.first, self.last)
                )
                self.deadline = self.last + 16 * pause_ms(self.pending)
                self.guard = 0
                self.floor = max(0.00025, 3 * float(np.median(self.levels[-7:])))
            if self.pending is not None:
                if vad.is_speech_detected():
                    self.pending = None
                    if self.feed:
                        # The provisional stream closed. Replay the retained prefix.
                        self._feed_new()
                else:
                    # A new syllable may precede Silero's 160 ms onset.
                    if self.levels[-1] > self.floor:
                        self.guard = min(self.deadline + 4800, self.count + 3840)
                    return self.count >= max(self.guard, self.deadline)
        return not vad.empty() or (not self.started and len(self.blocks) >= 175)

    def _queue_speech(self, clean):
        # Silero needs onset context. Keep a second including the detection
        # delay, without streaming an entire idle window to Moonshine.
        if self.stream_gain is None:
            clean = np.concatenate(self.filtered[-25:])
            self.stream_gain = min(64.0, max(1.0, 0.10 / max(self.envelope, 1e-6)))
        # Never turn up the room between syllables. Back off smoothly when
        # the speaker moves closer, ignoring individual impulsive samples.
        gain = min(self.stream_gain, max(1.0, 0.65 / max(self.envelope, 1e-6)))
        if gain < self.stream_gain:
            scale = np.linspace(self.stream_gain, gain, len(clean), dtype="f")
            self.stream_gain = gain
        else:
            scale = gain
        self.stream_blocks.append(np.clip(clean * scale, -1, 1))

    def _feed_new(self):
        for block in self.stream_blocks[self.sent :]:
            try:
                self.feed(block)
            except Exception:
                self.sent = 0
                self.ears.discard()
                raise
            self.sent += 1

    def _samples(self, first, last):
        audio = np.concatenate(self.filtered)
        samples = audio[max(0, int(first) - 4800) : int(last) + 4800].copy()
        if samples.size and not self.decoder_gain:
            k = max(1, len(samples) // 1000)
            peak = float(np.partition(np.abs(samples), -k)[-k])
            if 0 < peak < 0.1:
                samples *= min(128.0, 0.25 / peak)
                np.clip(samples, -1, 1, out=samples)
        return samples

    def finish(self):
        vad = self.ears.vad
        try:
            vad.flush()
            if self.peak < 1e-6:
                return InputIssue.SILENT
            if vad.empty():
                if self.pending is not None:
                    return self.pending
                if self.first is None:
                    return InputIssue.NO_SPEECH
                samples = self._samples(self.first, self.count)
            else:
                segment = vad.front
                first = segment.start if self.first is None else self.first
                samples = self._samples(first, segment.start + len(segment.samples))
            return (
                self.ears.transcribe(samples) if samples.size else InputIssue.NO_SPEECH
            )
        finally:
            self.clear()

    def clear(self):
        if self.feed and self.sent:
            self.ears.discard()
            self.sent = 0
        self.blocks.clear()
        self.filtered.clear()
        self.stream_blocks.clear()
        self.dc = None
        self.ears.vad.reset()
