"""Synthetic warm checks. No microphone, speaker, vault or conversation data."""

import json
from pathlib import Path
import statistics
import subprocess
import sys
import time

engine = Path(__file__).resolve().parents[1] / "engine"
started = time.monotonic()
with subprocess.Popen(
    [sys.executable, "-s", "-u", "worker.py"],
    cwd=engine,
    stdin=subprocess.PIPE,
    stdout=subprocess.PIPE,
    text=True,
) as worker:
    assert json.loads(worker.stdout.readline())["event"] == "ready"
    print(f"Ready after {time.monotonic() - started:.2f}s")
    samples = []
    for turn in range(1, 6):
        question = spoken = False
        print(json.dumps({"op": "check", "id": turn}), file=worker.stdin, flush=True)
        for line in worker.stdout:
            event = json.loads(line)
            if event["event"] == "heard":
                heard = time.monotonic()
                question = "france" in event["text"]
            elif event["event"] == "speaking" and not spoken:
                samples.append(round((time.monotonic() - heard) * 1000))
                spoken = True
            elif event["event"] == "delivered":
                assert "paris" in event["text"].lower()
            elif event["event"] == "error":
                raise RuntimeError("Voice failed")
            elif event["event"] == "done":
                break
        assert question and spoken
    worker.stdin.close()
    print(
        f"ASR final to first speech buffer in ms {samples}, median {statistics.median(samples)}"
    )
