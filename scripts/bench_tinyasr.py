"""Compare local recognizers on identical generated English speech.

Run from the repository with MyMe's private Python. The baseline requires a
configured Moonshine Medium installation. Results exclude TTS and microphone
capture. References and hypotheses are normalized before word edit distance.
"""
import argparse
import json
import os
from pathlib import Path
import platform
from statistics import median
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine"))

import numpy as np

from asr_corpus import CASES
from speech import Kitten, command_text, make_recognizer, selected_voice


def distance(expected, actual):
    row = list(range(len(actual) + 1))
    for index, expected_word in enumerate(expected, 1):
        next_row = [index]
        for other_index, actual_word in enumerate(actual, 1):
            next_row.append(min(
                row[other_index] + 1,
                next_row[-1] + 1,
                row[other_index - 1] + (expected_word != actual_word),
            ))
        row = next_row
    return row[-1]


def benchmark(mode, corpus):
    os.environ["MYME_ASR"] = mode
    start = time.perf_counter()
    ears = make_recognizer(with_vad=False)
    load_ms = 1000 * (time.perf_counter() - start)
    ears.transcribe(corpus[0][1])
    timings, rows = [], []
    edits, words = 0, 0
    for reference, pcm in corpus:
        start = time.perf_counter()
        hypothesis = ears.transcribe(pcm)
        timings.append(time.perf_counter() - start)
        expected, actual = command_text(reference).split(), command_text(hypothesis).split()
        errors = distance(expected, actual)
        edits += errors
        words += len(expected)
        rows.append(dict(reference=reference, hypothesis=hypothesis, edits=errors))
    return dict(
        backend=ears.name, load_ms=round(load_ms, 1), clips=len(corpus),
        words=words, edits=edits, word_error_pct=round(100 * edits / words, 2),
        median_ms=round(1000 * median(timings), 1),
        p95_ms=round(1000 * float(np.percentile(timings, 95)), 1),
        audio_seconds=round(sum(len(pcm) for _, pcm in corpus) / 16000, 2),
        rows=rows,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compare", action="store_true", help="also run Moonshine Medium")
    args = parser.parse_args()
    voice = Kitten()
    corpus = []
    for _, reference in CASES:
        audio = voice.speak(reference)
        pcm = np.interp(np.arange(0, audio.size, 1.5), np.arange(audio.size), audio)
        corpus.append((reference, pcm.astype("f")))
    del voice
    modes = ["tinyasr", "moon-medium"] if args.compare else ["tinyasr"]
    print(json.dumps(dict(
        system=platform.platform(), voice=selected_voice(),
        results=[benchmark(mode, corpus) for mode in modes],
    ), indent=2))


if __name__ == "__main__":
    main()
