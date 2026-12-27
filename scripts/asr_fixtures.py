"""Generate synthetic-only 16 kHz fixtures on Mac. Copy NPZ to Pi for replay."""

import concurrent.futures
from pathlib import Path
import subprocess
import tempfile
import wave
import sys
import numpy as np
from asr_corpus import CASES


def render(job):
    i, voice, text = job
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "prompt.wav"
        subprocess.run(
            ["say", "-v", voice, "-o", str(path), "--data-format=LEI16@16000", text],
            check=True,
        )
        with wave.open(str(path)) as f:
            assert (
                f.getnchannels() == 1
                and f.getframerate() == 16000
                and f.getsampwidth() == 2
            )
            x = np.frombuffer(f.readframes(f.getnframes()), "<i2").astype("f") / 32768
        assert np.max(abs(x)) > 0.001
        return (str(i), np.pad(x, (4800, 16000)))


if __name__ == "__main__":
    jobs = [
        (v * len(CASES) + i, voice, text)
        for v, voice in enumerate(("Samantha", "Aman", "Daniel"))
        for i, (_, text) in enumerate(CASES)
    ]
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        np.savez(sys.argv[1], **dict(pool.map(render, jobs)))
