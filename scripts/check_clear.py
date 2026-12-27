"""Offline paired replay. Same in-memory noisy clips for both recognizer passes."""

import os
from pathlib import Path
import sys
import time
import numpy as np
import onnxruntime as ort

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine"))
from speech import Kokoro, Whistle, command_text, reconcile_speech
from clear_audio import denoise, session


def main():
    ort.set_seed(21)
    rng = np.random.default_rng(21)
    os.environ.update(MYME_ASR_TERMS="", MYME_PI_SIM="0")
    synth, ears = Kokoro(), Whistle(False)
    session()
    samples = []
    for speaker in ("Heart", "Michael"):
        for text in (
            "What time is it?",
            "Who are you?",
            "What is the weather in London?",
            "Who directed it?",
            "What is the capital of France?",
            "Tell me about yourself.",
        ):
            pcm = synth.speak(text, speaker)
            speech = np.interp(
                np.arange(0, len(pcm), 1.5), np.arange(len(pcm)), pcm
            ).astype("f")
            for snr in (15, 10, 5):
                x = np.pad(speech, 3200)
                noise = rng.normal(size=len(x))
                noise += np.sin(2 * np.pi * 120 * np.arange(len(x)) / 16000)
                x += noise * (np.std(speech) / np.std(noise) * 10 ** (-snr / 20))
                os.environ["MYME_CLEAR"] = "auto"
                start = time.monotonic()
                y = denoise(x)
                ms = (time.monotonic() - start) * 1000
                os.environ["MYME_CLEAR"] = "0"
                raw = ears.transcribe(x)
                chosen = raw if x is y else reconcile_speech(raw, ears.transcribe(y))
                before = command_text(raw) == command_text(text)
                after = command_text(chosen) == command_text(text)
                reduction = 20 * np.log10(
                    np.std(x[:2400]) / max(1e-9, np.std(y[:2400]))
                )
                samples.append((before, after, ms, reduction))
    raw, clean, ms, db = np.array(samples).T
    print(
        f"{len(raw)} noisy clips, exact before {raw.sum():.0f}, after {clean.sum():.0f}, improved {sum(clean > raw)}, regressed {sum(clean < raw)}"
    )
    print(
        f"Median denoise {np.median(ms):.1f} ms, p95 {np.percentile(ms, 95):.1f} ms, median quiet-margin reduction {np.median(db):.1f} dB"
    )


if __name__ == "__main__":
    main()
