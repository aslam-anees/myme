"""Optional wall-clock floors for desktop replay, in seconds, tokens/s and RTF.

The built-in scenario is a workload assumption, never a board measurement.
Import only numeric stage timings from the offline calibration script.
"""

import json
import math
import os
from pathlib import Path
import time

SCENARIO = {
    "asr_load": 1.0,
    "asr_rtf": 0.6,
    "asr_final": 0.85,
    "tts_load": 1.3,
    "tts_rtf": 1.5,
    "llm_load": 1.0,
    "llm_prompt": 5.0,
    "llm_decode": 5.0,
}


def profile():
    if os.getenv("MYME_PI_SIM") != "1":
        return None
    path = os.getenv("MYME_PI_PROFILE")
    if not path:
        return SCENARIO
    with Path(path).open(encoding="utf-8") as f:
        values = json.loads(f.read(4096))
    if isinstance(values, dict):
        for suffix in ("load", "prompt", "decode"):
            old = "haidass_" + suffix
            if old in values:
                values.setdefault("llm_" + suffix, values.pop(old))
        # Ignore retired model timings in existing calibration files.
        for key in ("smol_load", "smol_prompt", "smol_decode"):
            values.pop(key, None)
    if not isinstance(values, dict) or values.keys() != SCENARIO.keys():
        raise ValueError("Unexpected timing profile keys")
    for k, v in values.items():
        maximum = 10000 if k.endswith(("_prompt", "_decode")) else 60
        if type(v) not in (float, int) or not 0 < v <= maximum or not math.isfinite(v):
            raise ValueError("Invalid timing for " + k)
    return values


def wait_until(due):
    remaining = due - time.monotonic()
    if remaining > 0:
        time.sleep(remaining)


class TimedRecognizer:
    """Pace work on the ASR child. Incoming audio can overlap model loading."""

    def __init__(self, ears, rates, started):
        self.ears = ears
        self.vad = ears.vad
        self.rates = rates
        self.streaming = hasattr(ears, "feed")
        if not self.streaming:
            self.feed = None
        wait_until(started + rates["asr_load"])

    def feed(self, block):
        start = time.monotonic()
        self.ears.feed(block)
        wait_until(start + len(block) / 16000 * self.rates["asr_rtf"])

    def discard(self):
        self.ears.discard()

    def transcribe(self, samples):
        start = time.monotonic()
        whole = not self.streaming or getattr(self.ears, "stream", None) is None
        result = self.ears.transcribe(samples)
        backlog = len(samples) / 16000 * self.rates["asr_rtf"] if whole else 0
        wait_until(start + backlog + self.rates["asr_final"])
        return result
