"""Same 16 kHz audio for each ASR. Measures warm complete utterance decode."""

import os
import sys
import re
import time
from pathlib import Path
from statistics import median

import numpy as np
from asr_corpus import CASES

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine"))
os.environ["CACTUS_TELEMETRY"] = "0"


def words(s):
    s = s.casefold().replace("’", "'").replace("'", "")
    for i, w in enumerate(
        "zero one two three four five six seven eight nine ten".split()
    ):
        s = re.sub(rf"\b{i}\b", w, s)
    return re.findall(r"[a-z0-9]+", s)


def errors(ref, hyp):
    row = list(range(len(hyp) + 1))
    for i, a in enumerate(ref, 1):
        prev, row = row, [i]
        for j, b in enumerate(hyp, 1):
            row.append(min(prev[j] + 1, row[-1] + 1, prev[j - 1] + (a != b)))
    return row[-1]


def main():
    import cactus
    from speech import Kokoro, Whistle
    from moon_stream import PrimarySmall

    os.environ["MYME_ASR_TERMS"] = ""  # Keep personalization out of the benchmark.
    whistle = cactus.Whistle()
    print("Whistle ready", flush=True)
    voice = Kokoro()
    clips = []
    for i, (category, sentence) in enumerate(
        CASES
        + [
            ("film", "I'm planning to watch Dune three. When does it release?"),
            ("film", "When is Dune three releasing?"),
            ("film", "Who directed it?"),
            ("film", "When was Toy Story three released?"),
            ("weather", "What is the weather in London?"),
            ("weather", "What about tomorrow?"),
            ("timer", "Set a timer for five minutes."),
            ("timer", "Don't start the timer."),
        ]
    ):
        pcm = voice.speak(sentence, ["Heart", "Nova", "Michael", "Alice"][i % 4])
        audio = np.interp(np.arange(0, len(pcm), 1.5), np.arange(len(pcm)), pcm).astype(
            "f"
        )
        clips.append((category, sentence, np.pad(audio, (3200, 4800))))
    del voice
    moon = PrimarySmall(with_vad=False)
    for name, decode in [
        ("Whistle", lambda x: whistle.transcribe(x, language="en")["text"]),
        ("Whistle tuned", Whistle(with_vad=False).transcribe),
        ("Moonshine Small", moon.transcribe),
    ]:
        decode(clips[0][2])
        times = []
        total = wrong = exact = 0
        for category, sentence, audio in clips:
            start = time.perf_counter()
            transcript = decode(audio)
            times.append(1000 * (time.perf_counter() - start))
            n = errors(words(sentence), words(transcript))
            total += len(words(sentence))
            wrong += n
            exact += int(n == 0)
            print(category, sentence, "=>", transcript, round(times[-1]), flush=True)
        print(
            f"{name}: {wrong}/{total} WER {100 * wrong / total:.2f}% exact {exact}/{len(clips)} median {median(times):.1f}ms p95 {np.percentile(times, 95):.1f}ms",
            flush=True,
        )


if __name__ == "__main__":
    main()
