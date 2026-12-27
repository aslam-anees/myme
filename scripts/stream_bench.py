"""Replay 40 ms arrivals on a virtual clock, charging each measured call in full."""

import time
import sys
import json
import resource
import numpy as np
from asr_compare import (
    CASES,
    MODELS,
    Capture,
    Moonshine,
    make_vad,
    intent,
    SimpleNamespace,
)


def now():
    return time.perf_counter_ns() / 1e6


def run(model, bank, reps):
    start = now()
    ears = SimpleNamespace(vad=make_vad(0.56), transcribe=lambda x: x)
    if model == "moon":
        recognizer = Moonshine(with_vad=False)
        stream = None
    else:
        from asr_native import native

        stream = native(MODELS / "asr4all-m/et", model)
    print(json.dumps(dict(model=model, load_ms=now() - start)), flush=True)
    with np.load(bank) as data:
        for i in range(len(data)):
            category, truth = CASES[i % len(CASES)]
            clean = data[str(i)]
            last = (np.flatnonzero(abs(clean) > 0.002)[-1] + 1) / 16
            for noisy in (False, True):
                x = clean
                if noisy:
                    x = clean + np.random.default_rng(i).normal(
                        0,
                        np.sqrt(np.mean(clean * clean)) * 10 ** (-12 / 20),
                        len(clean),
                    ).astype("f")
                ms, work, offline = [], [], []
                for rep in range(-1 if i == 0 and not noisy else 0, reps):
                    cap = Capture(ears)
                    finish = cost = 0
                    if stream:
                        t = now()
                        stream.reset()
                        finish = cost = now() - t
                    for j in range(0, len(x) - 639, 640):
                        done = cap.push(x[j : j + 640])
                        arrival = (j + 640) / 16
                        if stream:
                            t = now()
                            stream.decode_stream(cap.filtered[-1])
                            dt = now() - t
                            cost += dt
                            finish = max(finish, arrival) + dt
                        if done:
                            break
                    t = now()
                    audio = cap.finish()
                    if not isinstance(audio, np.ndarray):
                        raise ValueError("No speech")
                    if stream:
                        stream.finish()
                        result = stream.decode_pcec(decode_tail=True)
                    else:
                        result = recognizer.transcribe(audio)
                    dt = now() - t
                    if rep < 0:
                        continue
                    ms.append(max(0, finish - arrival) + dt)
                    work.append(cost + dt)
                if stream:
                    t = now()
                    off = stream.decode_offline(audio)
                    offline.append(now() - t)
                else:
                    off = result
                print(
                    json.dumps(
                        dict(
                            i=i,
                            noisy=noisy,
                            category=category,
                            truth=truth,
                            result=result,
                            expected=intent(truth),
                            got=intent(result),
                            ms=ms,
                            work=work,
                            offline=offline,
                            off=off,
                            duration=arrival,
                            endpoint=float(arrival - last),
                        )
                    ),
                    flush=True,
                )
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (
        1048576 if sys.platform == "darwin" else 1024
    )
    print(json.dumps(dict(peak_mib=peak, within_stage=peak <= 384)))


if __name__ == "__main__":
    run(sys.argv[1], sys.argv[2], int(sys.argv[3]))
