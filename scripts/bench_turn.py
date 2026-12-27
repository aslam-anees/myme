"""Wall clock from last synthetic speech to first nonquiet PCM or routed action.
Run under the private Python. No mic, device output, web requests or journal.
"""

import argparse
import json
import os
from pathlib import Path
import sys
import threading
import time
from unittest.mock import patch

import numpy as np

sys.path.insert(
    0,
    os.environ.get(
        "MYME_TEST_ENGINE", str(Path(__file__).resolve().parents[1] / "engine")
    ),
)
import worker
import staged
from speech import live_vad, command_text

CASES = {
    "greeting": "Hello",
    "identity": "Who made you?",
    "local": "What is twelve plus eight?",
    "timer": "Set a timer for five minutes",
    "fact": "What is the capital of France?",
    "chat": "I feel nervous about my first day at work.",
}


class Mic:
    session = True
    prefix = 0
    watching = False

    def __init__(self, audio):
        self.capture_vad = live_vad()
        self.samples = np.pad(audio, (3200, 16000 * 8))
        self.end = (3200 + np.flatnonzero(abs(audio) > 0.002)[-1] + 1) / 16000
        self.offset = 0

    def arm(self):
        pass

    def interrupted(self):
        return False

    def capture(self, include):
        return self

    def __enter__(self):
        self.start = time.monotonic()
        return self

    def __exit__(self, *_):
        pass

    def read(self, frames):
        self.offset += frames
        time.sleep(max(0, self.start + self.offset / 16000 - time.monotonic()))
        return self.samples[self.offset - frames : self.offset, None], False


def measure(name, audio, full=False):
    import psutil

    mic = Mic(audio)
    parent = psutil.Process()
    peak = [0]
    finished = threading.Event()

    def sample_memory():
        while not finished.wait(0.02):
            processes = [parent] + parent.children(recursive=True)
            try:
                peak[0] = max(peak[0], sum(p.memory_info().rss for p in processes))
            except psutil.NoSuchProcess:
                pass

    monitor = threading.Thread(target=sample_memory, daemon=True)
    monitor.start()
    events, texts = {}, {}
    stop = threading.Event()
    delivered = []

    def emit(_, event, text=""):
        if event == "delivered":
            delivered.append(text)
        events.setdefault(event, time.monotonic())
        if event == "route":
            texts[event] = text
        else:
            texts.setdefault(event, text)

    def play(out, pcm, stop, interrupt):
        if "pcm" not in events:
            events["pcm"] = (
                time.monotonic() + np.flatnonzero(abs(pcm) > 0.002)[0] / 24000
            )
        if not full:
            stop.set()

    with (
        patch.object(worker, "emit", emit),
        patch.object(worker, "play", play),
        patch.object(worker, "output_stream"),
    ):
        worker.handle(
            None,
            {"id": 1, "op": "listen", "live": True, "lead": mic, "history": []},
            stop,
        )
    finished.set()
    monitor.join()
    t0 = mic.start + mic.end

    def ms(event):
        return round((events[event] - t0) * 1000) if event in events else None

    row = dict(
        case=name,
        tree_rss_mib=round(peak[0] / 2**20),
        exact_asr=texts.get("heard") == command_text(CASES[name]),
        endpoint=ms("capture"),
        asr=ms("heard"),
        first_text=ms("delta"),
        pcm=ms("pcm"),
        action=ms("timer"),
        transcript=texts.get("heard"),
        reply=texts.get("speaking", texts.get("timer")),
        route=texts.get("route"),
    )
    if full:
        row["delivered"] = " ".join(delivered)
    if "pcm" not in events and "timer" not in events:
        row["error"] = texts.get("error", texts.get("retry", "no reply"))
    print(json.dumps(row), flush=True)
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--cases", nargs="+", choices=CASES, default=list(CASES))
    parser.add_argument(
        "--fixtures",
        type=Path,
        help="Cache synthetic inputs only, for identical before/after replay",
    )
    parser.add_argument(
        "--full",
        action="store_true",
        help="Finish the full reply with a silent playback sink",
    )
    args = parser.parse_args()
    os.environ["MYME_STAGED"] = "1"
    print(
        "Staged, pacing:",
        os.getenv("MYME_PI_SIM") == "1",
        "model:",
        "haidass",
        flush=True,
    )
    rows = []
    for name in args.cases:
        fixture = args.fixtures / (name + ".npy") if args.fixtures else None
        if fixture and fixture.exists():
            samples = np.load(fixture, allow_pickle=False)
        else:
            # Input preparation is outside the timed turn and must never be paced.
            with patch.dict(os.environ, MYME_PI_SIM="0"):
                speech = staged.run(
                    "synthesize", (CASES[name], "Heart"), threading.Event()
                )
            samples = np.interp(
                np.arange(0, len(speech), 1.5), np.arange(len(speech)), speech
            ).astype("f")
            if fixture:
                fixture.parent.mkdir(parents=True, exist_ok=True)
                np.save(fixture, samples, allow_pickle=False)
        for _ in range(args.runs):
            rows.append(measure(name, samples, args.full))
        times = [
            r["pcm"] if r["pcm"] is not None else r["action"]
            for r in rows
            if r["case"] == name and not r.get("error")
        ]
        if times:
            print(
                name, "median / max ms", int(np.median(times)), max(times), flush=True
            )
    if any("error" in row for row in rows):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
