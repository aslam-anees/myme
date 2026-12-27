"""Run a multi-turn regression using generated speech and in-memory audio devices."""

import os
from pathlib import Path
import sys
from threading import Event
from unittest.mock import patch

import numpy as np

sys.dont_write_bytecode = True
root = Path(__file__).resolve().parents[1]
sys.path.insert(0, os.environ.get("MYME_TEST_ENGINE", str(root / "engine")))
import worker  # noqa: E402


def check():
    models = worker.Models()
    history = [
        {"role": "user", "text": "what is your name"},
        {
            "role": "assistant",
            "text": "My name is MyName and I am a helpful assistant.",
        },
    ] * 3
    cases = [
        ("Hello, can you hear me?", "hear you"),
        ("Tell me your name.", "myme"),
        ("What is the capital of India?", "new delhi"),
        ("What about Japan?", "tokyo"),
        ("What is two plus two?", "4"),
        ("What is the capital of France?", "paris"),
        ("What are you doing?", "talking with you"),
        ("Where are we currently?", "location"),
        ("Where are we gonna do?", "did you mean"),
    ]
    for turn, (question, expected) in enumerate(cases, 1):
        audio = models.voice.speak(question)
        samples = np.interp(np.arange(0, len(audio), 1.5), np.arange(len(audio)), audio)
        padded = np.concatenate([np.zeros(3200), samples, np.zeros(16000 * 25)]).astype(
            "f"
        )
        blocks = iter(
            (padded[i : i + 640, None], False) for i in range(0, len(padded), 640)
        )
        with (
            patch("sounddevice.InputStream") as mic,
            patch("sounddevice.OutputStream") as speaker,
            patch.object(worker, "emit") as events,
        ):
            mic.return_value.__enter__.return_value.read.side_effect = blocks
            worker.handle(
                models, dict(op="listen", id=turn, history=history[-6:]), Event()
            )
            calls = [call.args for call in events.call_args_list]
            heard = next(args[2] for args in calls if args[1] == "heard")
            said = " ".join(args[2] for args in calls if args[1] == "delivered")
            print(f"{heard} -> {said}", flush=True)
            assert expected in said.lower(), (question, expected, said)
            assert calls[-1][1] == "done"
            assert any(int(a[2]) > 0 for a in calls if a[1] == "level")
            chunks = speaker.return_value.__enter__.return_value.write.call_args_list
            assert any(np.abs(chunk.args[0]).max() > 0.001 for chunk in chunks)
            history.extend(
                [dict(role="user", text=heard), dict(role="assistant", text=said)]
            )


if __name__ == "__main__":
    check()
