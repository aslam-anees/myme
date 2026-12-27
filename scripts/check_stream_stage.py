"""Verify that a partial turn can be discarded inside the same offline ASR process."""

import os
import sys
from pathlib import Path
from threading import Event
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine"))
from staged import recognize_live
from speech import command_text


def test_turn(decode):
    with np.load("tmp/voices.npz") as data:
        for i in (0, 1):
            audio = np.pad(data[str(i)], (0, 8000))
            for start in range(0, len(audio), 640):
                decode.feed(audio[start : start + 640])
            if i == 0:
                decode.discard()
        # A zero buffer here makes a batch-only implementation fail this check.
        return command_text(decode(np.zeros_like(audio)))


if __name__ == "__main__":
    os.environ["MYME_PI_SIM"] = "1"
    os.environ.setdefault("MYME_ASR", "moon-tiny")
    result = recognize_live(test_turn, Event())
    assert "timer" in result and "boston" not in result, result
    print("Staged streaming discarded the previous utterance and decoded the next one.")
