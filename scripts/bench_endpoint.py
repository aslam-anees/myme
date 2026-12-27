"""Synthetic replay. Time the synchronous capture path against 40 ms arrivals."""

import sys
import json
import time
import resource
from types import SimpleNamespace
import numpy as np
from asr_compare import Capture, Moonshine, CASES, MODELS, intent
from speech import live_vad, Futo
from staged import PI_BUDGET_MIB
import os

mode = sys.argv[1]
assert mode in ("fixed", "adaptive", "patient")
os.environ["MYME_ENDPOINT"] = mode
adaptive = mode != "fixed"
tier = sys.argv[2] if len(sys.argv) > 2 else "moon"
os.environ["MYME_ASR"] = "moon"
staged = tier in ("staged-hybrid", "staged-small")
stream = None
if staged:
    from threading import Event
    from staged import recognize_live

    os.environ["MYME_ASR"] = "moon-small" if tier == "staged-small" else "moon-hybrid"
elif tier.startswith("zip-"):
    from icefall_trial import Zipformer

    stream = Zipformer(MODELS, tier.split("-", 1)[1])
    recognize = stream.transcribe
elif tier == "moon-small-live":
    from moon_stream import PrimarySmall

    os.environ["MYME_ASR"] = "moon-small"
    stream = PrimarySmall(with_vad=False)
    recognize = stream.transcribe
elif tier.startswith("moon-"):
    from moon_stream import MoonStream

    if tier == "moon-tiny-live":
        os.environ["MYME_ASR"] = "moon-tiny"
    stream = MoonStream(with_vad=False, size=tier.split("-")[1])
    recognize = stream.transcribe
elif tier == "futo-stream":
    os.environ["MYME_ASR"] = "futo"
    futo = Futo(with_vad=False).engine
    stream = SimpleNamespace(feed=futo.decode_stream, discard=futo.reset)

    def recognize(audio):
        try:
            futo.finish()
            return futo.decode_pcec(decode_tail=True).strip()
        finally:
            futo.reset()

elif tier == "futo":
    os.environ["MYME_ASR"] = "futo"
    recognize = Futo(with_vad=False).transcribe
elif tier == "moon":
    recognize = Moonshine(with_vad=False).transcribe
else:
    from asr_native import native

    recognize = native(MODELS / "asr4all-m/et", tier).decode_offline
vad = live_vad()


def replay(x, last, live=None):
    if staged and live is None:
        result = {}

        def capture(decode):
            result.update(replay(x, last, decode))
            if tier == "staged-hybrid":
                result["tiny"] = result["text"]
            result["finished"] = time.perf_counter()
            return result["text"]

        def report(ok, ms):
            result.update(retry_ok=ok, retry_ms=round(ms, 2))

        result["text"] = recognize_live(capture, Event(), report)
        elapsed = (time.perf_counter() - result.pop("finished")) * 1000
        if tier == "staged-hybrid":
            result["retry_size"] = os.getenv("MYME_MOON_RETRY", "small")
            result["tiny_delay"] = result["delay"]
        else:
            result["primary"] = "moon-small"
            assert "retry_ms" not in result
        result["delay"] = round(result["delay"] + elapsed, 2)
        return result

    spans = []

    def decode(audio):
        spans.append(len(audio))
        return (live or recognize)(audio)

    ears = SimpleNamespace(vad=vad, transcribe=decode)
    if live is not None:
        ears.feed, ears.discard = live.feed, live.discard
    elif stream is not None:
        ears.feed = stream.feed
        ears.discard = stream.discard
    cap = Capture(ears, adaptive=adaptive)
    end = 0
    for j in range(0, len(x) - 639, 640):
        start = time.perf_counter()
        done = cap.push(x[j : j + 640])
        if done:
            answer = cap.finish()
        end = max(end, (j + 640) / 16) + (time.perf_counter() - start) * 1000
        if done:
            break
    else:
        raise RuntimeError("missing endpoint")
    return dict(
        text=answer if isinstance(answer, str) else "",
        delay=round(end - last / 16, 2),
        cut=j + 640 < last,
        passes=len(spans),
        samples=spans[-1] if spans else 0,
    )


with np.load("tmp/voices.npz") as bank:
    for i in range(len(bank)):
        clean = bank[str(i)]
        last = int(np.flatnonzero(abs(clean) > 0.002)[-1]) + 1
        truth = CASES[i % len(CASES)][1]
        for noisy in (False, True):
            x = clean
            if noisy:
                x = x + np.random.default_rng(i).normal(
                    0, np.sqrt(np.mean(x * x)) * 10 ** (-12 / 20), len(x)
                ).astype("f")
            x = np.pad(x, (0, 32000))
            if i == 0 and not noisy:
                replay(x, last)
            r = replay(x, last)
            print(
                json.dumps(
                    dict(
                        i=i,
                        noisy=noisy,
                        truth=truth,
                        expected=intent(truth),
                        got=intent(r["text"]),
                        **r,
                    )
                ),
                flush=True,
            )
with np.load("tmp/pauses.npz") as bank:
    for gap in (300, 500, 700, 900, 1200):
        for i in range(len(bank) // 2):
            a, b = bank[f"a{i}"], bank[f"b{i}"]
            x = np.concatenate((np.zeros(4800, "f"), a, np.zeros(gap * 16, "f"), b))
            r = replay(np.pad(x, (0, 40000)), len(x))
            print(json.dumps(dict(i=i, gap=gap, **r)), flush=True)
peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (
    1048576 if sys.platform == "darwin" else 1024
)
if staged:
    peak = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss / (
        1048576 if sys.platform == "darwin" else 1024
    )
print(json.dumps(dict(peak=peak, within_stage=peak <= PI_BUDGET_MIB)))
