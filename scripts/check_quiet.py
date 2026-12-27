"""Run the actual VAD and ASR at five input levels. Never open an audio device."""

import os
import sys
from pathlib import Path
import numpy as np

sys.path.insert(
    0,
    os.environ.get(
        "MYME_TEST_ENGINE", str(Path(__file__).resolve().parents[1] / "engine")
    ),
)
from speech import Capture, InputIssue, Kokoro, make_recognizer, command_text  # noqa: E402

voice, ear = Kokoro(), make_recognizer()


def replay(sample):
    cap = Capture(ear)
    for i in range(0, len(sample) - 639, 640):
        if cap.push(sample[i : i + 640]):
            break
    return cap.finish()


rng = np.random.default_rng(17)
assert replay(np.zeros(128000, "f")) is InputIssue.SILENT
for scale in (0.0001, 0.002, 0.02):
    assert replay(rng.normal(0, scale, 128000).astype("f")) is InputIssue.NO_SPEECH
print("Silence and three noise-only inputs rejected")
failures = []
for phrase in ["What time is it?", "Where are we currently?", "Hello"]:
    s = voice.speak(phrase, "Heart")
    x = np.interp(np.arange(0, len(s), 1.5), np.arange(len(s)), s)
    for peak in (0.5, 0.02, 0.004, 0.001, 0.0003):
        sample = np.pad(x / np.max(abs(x)) * peak, (4800, 16000 * 8)).astype("f")
        result = replay(sample)
        if not isinstance(result, str) or command_text(result) != command_text(phrase):
            failures.append((phrase, peak, result))
assert not failures, failures
print("15/15 phrases matched")
