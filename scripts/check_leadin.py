"""Offline replay. Supply the first part before activation, the rest as live blocks."""

from pathlib import Path
from threading import Event
from types import SimpleNamespace
import sys
import os
import numpy as np

sys.path.insert(
    0,
    os.environ.get(
        "MYME_TEST_ENGINE", str(Path(__file__).resolve().parents[1] / "engine")
    ),
)
import worker  # noqa: E402
from speech import Kokoro, Moonshine, command_text  # noqa: E402
from actions import action  # noqa: E402


class Replay(worker.LeadIn):
    def read(self, frames):
        if self.live.empty():
            self.callback(next(self.tail), frames, None, None)
        return super().read(frames)


voice = Kokoro()
ears = Moonshine()
failures = []
for phrase, expected in [
    ("Search for solar energy.", ("search", "solar energy")),
    ("Set a timer for five minutes.", ("timer", "300")),
    ("Weather in London.", ("weather", "london")),
    ("Search the web for solar panels.", ("web", "solar panels")),
    ("Show me a map of Paris.", ("maps", "paris")),
    ("Search YouTube for jazz.", ("youtube", "jazz")),
]:
    waveform = voice.speak(phrase, "Heart")
    x = np.interp(np.arange(0, len(waveform), 1.5), np.arange(len(waveform)), waveform)
    x = np.pad(x, (3200, 32000)).astype("f")
    mic = Replay()
    mic.tail = iter(x[i : i + 640, None] for i in range(0, len(x), 640))
    for _ in range(25):
        mic.callback(next(mic.tail), 640, None, None)
    events = []
    raw = worker.listen(
        SimpleNamespace(lead=mic, ears=ears), 1, Event(), lambda *e: events.append(e)
    )
    result = action(command_text(raw))
    if result != expected:
        failures.append(phrase)
    print("PASS" if result == expected else "FAIL", phrase, raw, result)
    assert "1000 ms lead-in" in events[-1][2]
    assert not mic.ring and mic.muted

assert not failures, failures
