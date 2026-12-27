"""Exercise speech recognition and tool routing with generated spoken audio."""

import sys
from pathlib import Path
from threading import Event
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine"))
import worker

cases = [
    ("I'm going to the movies tomorrow.", "reply", ""),
    ("Movie.", "reply", ""),
    ("Interstellar.", "reply", ""),
    ("When was it released?", "movie", "Interstellar movie release date"),
    ("Now you have to check it.", "movie", "Interstellar movie release date"),
    ("What is the weather in London?", "weather", "london"),
    ("What is the latest news about space?", "news", "space"),
    ("Set a timer for five minutes.", "timer", "300"),
    ("What is two plus two?", "reply", ""),
]


def main():
    models = worker.Models()
    history = []
    for i, (phrase, kind, expected) in enumerate(cases):
        audio = models.voice.speak(phrase)
        audio = np.interp(np.arange(0, len(audio), 1.5), np.arange(len(audio)), audio)
        samples = np.concatenate([np.zeros(3200), audio, np.zeros(16000 * 25)]).astype(
            "f"
        )
        blocks = iter(
            (samples[j : j + 640, None], False) for j in range(0, len(samples), 640)
        )
        with (
            patch("sounddevice.InputStream") as mic,
            patch("sounddevice.OutputStream"),
            patch.object(worker, "emit") as events,
        ):
            mic.return_value.__enter__.return_value.read.side_effect = blocks
            worker.handle(
                models,
                dict(op="listen", id=i + 1, history=history[-6:], internet=True),
                Event(),
            )
            calls = [c.args for c in events.call_args_list]
            heard = next(c[2] for c in calls if c[1] == "heard")
            hits = [c[2] for c in calls if c[1] == kind]
            if kind != "reply":
                assert hits and expected.lower() in hits[0].lower(), (
                    phrase,
                    heard,
                    kind,
                    hits,
                    calls,
                )
            else:
                assert any(c[1] == "delivered" for c in calls), (phrase, heard, calls)
            print(f"{heard} -> {kind} {hits}", flush=True)
            history.append(dict(role="user", text=heard))
            history.append(
                dict(
                    role="assistant",
                    text=" ".join(c[2] for c in calls if c[1] == "delivered"),
                )
            )
    print("All spoken routing checks passed.")


if __name__ == "__main__":
    main()
