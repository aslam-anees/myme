"""Private correction pairs and decoder hints. No audio retention or cloud training."""

import re
import unicodedata
from functools import lru_cache
from difflib import SequenceMatcher


@lru_cache(maxsize=1)
def backend():
    from misaki.espeak import EspeakFallback

    return EspeakFallback(british=False).backend


@lru_cache(maxsize=512)
def pronunciation(word):
    # Preserve consonants and the stressed vowel. Unstressed vowels often
    # change in a recognition error, particularly in an unfamiliar name.
    try:
        ipa = backend().phonemize([word.lower()])[0].strip().replace("ˌ", "")
    except (ImportError, ValueError, RuntimeError, IndexError, OSError):
        return ""
    return re.sub(r"(?<!ˈ)[aeiouəɐæɪɛɑɒɔʊʌɜɚɝ]", "_", ipa)


def clean(value):
    text = " ".join(unicodedata.normalize("NFC", value).split())
    if not 1 <= len(text) <= 64 or not re.fullmatch(
        r"[^\W_]+(?:[ '’.-][^\W_]+)*", text
    ):
        raise ValueError("Use words, numbers, spaces, apostrophes or hyphens.")
    return text


class Vocabulary:
    def __init__(self, archive):
        self.archive = archive
        self.load(archive.setting("vocabulary", {}))

    def load(self, words):
        self.words = words
        self.hints = tuple(dict.fromkeys(reversed(list(words.values()))))[:32]
        keys = sorted(words, key=len, reverse=True)
        self.candidates = {}
        for word in dict.fromkeys([*words, *words.values()]):
            if word.isalpha() and len(word) >= 6:
                self.candidates.setdefault(word[0].lower(), []).append(
                    (word.lower(), words.get(word.lower(), word))
                )
        self.pattern = (
            re.compile(
                r"(?<!\w)(?:" + "|".join(map(re.escape, keys)) + r")(?!\w)", re.I
            )
            if keys
            else None
        )

    def change(self, heard, spelling=None, *, rename=False):
        key = clean(heard).lower()
        words = self.words.copy()
        words.pop(key, None)
        if spelling is not None:
            value = clean(spelling)
            if len(words) >= 256:
                raise ValueError("Remove a correction before adding another.")
            if rename:
                for previous, target in words.items():
                    if target.lower() == key:
                        words[previous] = value
            words[key] = value
        self.archive.set_setting("vocabulary", words)
        self.load(words)
        pronunciation.cache_clear()

    def variant(self, word):
        key = word.lower()
        if len(word) < 6 or not key.isalpha():
            return word
        candidates = set()
        for alias, value in self.candidates.get(key[0], ()):
            if alias == key:
                return value
            if (
                abs(len(alias) - len(key)) > 2
                or SequenceMatcher(None, key, alias).ratio() < 0.65
            ):
                continue
            code = pronunciation(key)
            if code and code == pronunciation(alias):
                candidates.add(value)
        return candidates.pop() if len(candidates) == 1 else word

    def correct(self, text):
        if not self.pattern:
            return text
        # Single pass prevents one correction from triggering another.
        parts = []
        pos = 0

        def variants(segment):
            return re.sub(r"\b[^\W\d_]{6,64}\b", lambda m: self.variant(m[0]), segment)

        for match in self.pattern.finditer(text):
            parts.extend(
                [
                    variants(text[pos : match.start()]),
                    self.words.get(match[0].lower(), match[0]),
                ]
            )
            pos = match.end()
        return "".join(parts) + variants(text[pos:])
