"""Local Moonshine Voice runtime. Model acquisition is setup-only."""

import sys
import re
from difflib import SequenceMatcher
import audio_log
from paths import DATA, MODELS


class MoonStream:
    name = "Moonshine Streaming Tiny"
    size = "tiny"
    phased = False

    def __init__(self, with_vad=True, *, size=None, low_memory=False):
        from speech import make_vad

        runtime = str(DATA / "moon-runtime")
        if runtime not in sys.path:
            sys.path.append(runtime)
        if low_memory or self.phased:
            # Each worker imports exactly one native runtime.
            lite = DATA / (
                "moon-phased" if self.phased or size == "medium" else "moon-lowmem"
            )
            if not (lite / "moonshine_voice").is_dir():
                raise FileNotFoundError("Missing low-memory Moonshine build")
            sys.path.insert(0, str(lite))
            import moonshine_voice

            if not (lite / "moonshine_voice" / "__init__.py").samefile(
                moonshine_voice.__file__
            ):
                raise RuntimeError("Unexpected Moonshine runtime")
        from moonshine_voice import Transcriber, ModelArch

        size = size or self.size
        arch = ModelArch[size.upper() + "_STREAMING"]
        folder = MODELS / "moon-stream/download.moonshine.ai/model"
        self.model = Transcriber(
            folder / (size + "-streaming-en") / "quantized_26_11_02",
            arch,
            update_interval=0.48,
            # Keep encoding incoming audio, but avoid repeatedly swapping in
            # the decoder for partial text that MyMe never shows.
            options={"decode_incomplete_lines": "false", "keyterm_boost": "4"}
            if self.phased and hasattr(Transcriber, "set_keyterms")
            else {"decode_incomplete_lines": "false"}
            if self.phased
            else None,
        )
        self.hints = ()
        self.title = None
        self.vad = make_vad() if with_vad else None
        self.stream = None

    def set_title(self, title, cached_release=False):
        # Only the locally validated film slot crosses the staged ASR pipe.
        self.title = title
        self.cached_release = cached_release

    def vocabulary(self, words):
        if words != self.hints and hasattr(self.model, "set_keyterms"):
            self.model.set_keyterms(list(words))
            self.hints = words

    def _hinted(self, audio, terms):
        try:
            self.model.set_keyterms(terms)
            return self._finalize(audio)
        finally:
            self.model.set_keyterms(list(getattr(self,"hints",())))

    def _repair_name(self, original, audio, question):
        # Private spelling hints never enter the public film vocabulary.
        # Require a similar first pass and two agreeing decodes before
        # offering the corrected name for the usual user confirmation.
        import numpy as np
        from speech import command_text

        prefix, heard = question.groups()
        try:
            with (DATA / "speech-names.txt").open(encoding="utf-8") as f:
                names = f.read(4096).splitlines()
        except (OSError, UnicodeError):
            return original
        nearby = [
            name
            for name in names
            if re.fullmatch(r"[A-Za-z][A-Za-z' -]{2,55}", name)
            and name.lower()[0] == heard[0]
            and SequenceMatcher(None, heard, name.lower()).ratio() >= 0.55
        ][:5]
        if not nearby or heard in {name.lower() for name in nearby}:
            return original
        retry = self._hinted(audio, nearby)
        if command_text(retry) not in {prefix + name.lower() for name in nearby}:
            return original
        check = self._hinted(np.pad(audio, (1600, 0)), nearby)
        return retry if command_text(check) == command_text(retry) else original

    def _repair(self, original, audio):
        """Keep the initial stream unbiased. Recheck only bounded speech acts."""
        import numpy as np
        from speech import command_text, sensitive_speech
        from movie import _clean, _question
        from dialogue import after_dismissal

        if (
            not hasattr(getattr(self, "model", None), "set_keyterms")
            or not 8000 <= audio.size <= 112000
        ):
            return original
        q = command_text(original)
        if (
            not q
            or sensitive_speech(q)
            or re.search(
                r"\b(?:my|our|your|private|never|dont|without|instead|password|address|phone)\b",
                q,
            )
        ):
            return original
        if person := re.fullmatch(r"(who (?:is|was) )([a-z][a-z' -]{2,55})", q):
            return self._repair_name(original, audio, person)

        title = getattr(self, "title", None)
        # Never turn an ambiguous fragment into a new lookup. Only try to
        # recover a pronoun question when its answer is already held locally.
        if (
            title
            and getattr(self, "cached_release", False)
            and re.fullmatch(r"(?:[a-z]+ ){1,3}released", q)
            and not re.search(
                r"\b(?:he|she|they|was|were|is|has|game|album|book|software)\b", q
            )
        ):
            terms = ["When was it", "Was it", "Is it", "Has it", title.split()[-1]]
            retry = self._hinted(np.pad(audio, (1600, 0)), terms)
            if command_text(retry) == "when was it released":
                resampled = np.interp(
                    np.arange(0, len(audio), 1.04), np.arange(len(audio)), audio
                ).astype("f")
                if command_text(self._hinted(resampled, terms)) == command_text(retry):
                    return retry
            return original
        release = _question(_clean(after_dismissal(q)), bool(title))
        if release:
            # Only retry a normalized title, not a clear question or pronoun.
            title, topic = release
            if not title or topic != "release date" or title.lower() in q:
                return original
        elif (
            not title
            or len(q.split()) > 7
            or audio.size > 72000
            or not q.startswith(("i mean ", "i meant ", "i've ", "i would ", "i will "))
            or _clean(q) in (title.lower(), title.split()[-1].lower())
        ):
            return original
        if not re.fullmatch(r"[A-Za-z][A-Za-z' -]{3,58}", title):
            return original
        terms = list(
            dict.fromkeys([title] + [word for word in title.split() if len(word) >= 5])
        )
        # A number in a device command, sequel or date must survive intact.
        # Only cross-check the ambiguous "2 day" subtitle of a known title.
        split_day = (
            title.lower().endswith("day")
            and _clean(q) == title.lower().rsplit(" ", 1)[0] + " 2 day"
        )
        if re.search(r"\d", q) and not split_day:
            return original
        if split_day:
            audio = np.pad(audio, (4800, 0))
        retry = self._hinted(audio, terms)
        candidate = command_text(retry)
        if sensitive_speech(candidate):
            return original
        if release:
            if (
                _question(_clean(after_dismissal(candidate)), True) == release
                and title.lower() in candidate
            ):
                return retry
        elif re.fullmatch(
            r"(?:oh )?i mean(?:t)? " + re.escape(title.lower()), candidate
        ):
            # Changing an apparent statement to a correction requires a
            # second alignment. A new subject can never come from the retry.
            check = self._hinted(np.pad(audio, (1600 if split_day else 3200, 0)), terms)
            if command_text(check) == candidate:
                return retry
        return original

    def discard(self):
        if self.stream is not None:
            audio_log.end()
            self.stream.close()
            self.stream = None

    def feed(self, samples):
        if self.stream is None:
            self.stream = self.model.create_stream()
            self.stream.start()
        audio_log.feed(samples)
        self.stream.add_audio(samples.tolist(), 16000)

    def transcribe(self, samples):
        if not self.phased:
            return self._finalize(samples)
        # Stream the high-passed, gain-controlled signal during capture. Prepare
        # a noise-reduced pass before final decoding when the floor warrants it.
        import numpy as np
        from clear_audio import denoise, noisy
        from speech import command_text, reconcile_speech, sensitive_speech

        audio = np.asarray(samples, dtype=np.float32).reshape(-1)
        if not audio.size or not np.isfinite(audio).all():
            self.discard()
            return ""
        noisy_room = noisy(audio, 0.04)
        enhanced = denoise(audio, floor_ratio=0.04) if noisy_room else audio
        original = self._finalize(audio)
        if not noisy_room:
            text = command_text(original)
            verify = not text or sensitive_speech(text) or any(c.isdigit() for c in text)
            enhanced = denoise(audio, floor_ratio=0.0025 if verify else 0.04)
        if enhanced is audio:
            return self._repair(original, audio)
        return reconcile_speech(original, self._finalize(enhanced))

    def _finalize(self, samples):
        try:
            if self.stream is None:
                self.feed(samples)
            if self.phased:
                # Flush the last frame on both prerecorded and live streams.
                # This is synthetic silence, with no extra microphone wait.
                import numpy as np

                audio_log.feed(np.zeros(4800, dtype="f"))
                self.stream.add_audio([0.0] * 4800, 16000)
            result = self.stream.stop()
            if result is None:
                raise RuntimeError("Moonshine stream failed to finalize")
            text = " ".join(line.text for line in result.lines).strip()
            audio_log.end(text)
            return text
        finally:
            self.discard()


class HybridTiny(MoonStream):
    from staged import retry_size

    name = f"Moonshine Streaming Tiny + {retry_size().title()} (staged)"


class PrimarySmall(MoonStream):
    name = "Moonshine Streaming Small (phased)"
    size = "small"
    phased = True


class PrimaryMedium(PrimarySmall):
    name = "Moonshine Streaming Medium (phased)"
    size = "medium"

    def _repair(self, original, audio):
        """Check a garbled interruption without guessing a work from its spelling."""
        import numpy as np
        from speech import command_text, sensitive_speech
        from dialogue import after_dismissal

        if not 12000 <= audio.size <= 104000 or after_dismissal(original) != original.strip():
            return original
        # A short interjection can swallow the beginning of a factual question.
        # Require two local decodes to retain the interruption and agree on
        # the entire question. No prompt, catalog match or correction is used.
        words = command_text(original).replace(".", "")
        match = re.fullmatch(r"stop [a-z]{2,12} ((?:when|who|what|where|how) .+)", words)
        if not match or sensitive_speech(words[5:]) or re.search(
            r"\b(?:my|me|our|private|secret|personal|password|address|email|phone|name|never|not|dont)\b", words
        ):
            return original
        accepted = None
        for rate in (0.97, 1.03):
            pcm = np.interp(np.arange(0, audio.size, rate), np.arange(audio.size), audio)
            retry = self._finalize(pcm.astype("f"))
            if not re.match(r"^stop\b", retry, re.I):
                return original
            question = command_text(after_dismissal(retry)).removeprefix("do you know ")
            if (sensitive_speech(question) or question.split()[:1] != match[1].split()[:1]
                or re.findall(r"\d+", question) != re.findall(r"\d+", words)
                or SequenceMatcher(None, match[1], question).ratio() < 0.85
                or (accepted and accepted != question)):
                return original
            accepted = question
        return retry
