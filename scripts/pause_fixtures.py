"""Generate paired speech segments around a pause, for endpoint testing."""

import concurrent.futures
from pathlib import Path
import subprocess
import tempfile
import wave
import numpy as np

PAIRS = [
    ("Please set a timer for", "five minutes."),
    ("Could you find the latest news about", "the moon mission?"),
    ("I was hoping you could tell me", "whether it will rain tomorrow."),
    ("Search the internet for", "easy bread recipes."),
    ("Show me directions to", "the train station."),
    ("Can you look up", "the population of Iceland?"),
    ("I'd like to hear", "some quiet jazz music."),
    ("What is the forecast", "for San Francisco tomorrow?"),
    ("Please search for pictures of", "snow leopards."),
    ("Tell me how much time is left on", "my timer."),
    ("What's the weather today?", "Also, check tomorrow's forecast."),
    ("Play some music.", "Actually, play it on YouTube."),
    ("Find the news for me.", "I'm especially interested in science."),
    ("Set a timer for one minute.", "Then remind me to stretch."),
]


def render(job):
    key, voice, text = job
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "speech.wav"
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
            x = (
                np.frombuffer(f.readframes(f.getnframes()), "<i2").astype(np.float32)
                / 32768
            )
        active = np.flatnonzero(np.abs(x) > 0.002)
        if len(active):
            x = x[active[0] : active[-1] + 1]
        return key, x.astype(np.float32)


if __name__ == "__main__":
    jobs = [
        (f"{side}{2 * i + vi}", voice, text)
        for i, pair in enumerate(PAIRS)
        for vi, voice in enumerate(("Aman", "Samantha"))
        for side, text in (("a", pair[0]), ("b", pair[1]))
    ]
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        np.savez("tmp/pauses.npz", **dict(pool.map(render, jobs)))
