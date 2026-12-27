"""Run one isolated ASR stage. Inputs are synthetic fixtures only."""

import sys
import json
import resource
import time
from pathlib import Path
from types import SimpleNamespace
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine"))
from speech import Capture, Moonshine, make_vad, command_text
from paths import MODELS
from actions import action
from voice import route
from asr_corpus import CASES


def futo(size):
    import onnxruntime as ort

    d = MODELS / ("asr4all-" + size)
    meta = json.loads((d / "metadata.json").read_text())
    opt = ort.SessionOptions()
    opt.intra_op_num_threads = 3
    opt.inter_op_num_threads = 1
    opt.enable_cpu_mem_arena = False
    opt.add_session_config_entry("session.disable_prepacking", "1")
    tier = "stream_c32r8"
    session = ort.InferenceSession(
        str(d / (tier + ".onnx")), opt, providers=["CPUExecutionProvider"]
    )
    inputs = {i.name: i.shape for i in session.get_inputs()}
    window = inputs[tier + "_pcm"][-1]
    out = [tier + "_" + x for x in ("log_probs", "filter_cache_out", "attn_cache_out")]
    step = next(i.shape[1] for i in session.get_outputs() if i.name == out[0])
    spf = meta["streaming"]["samples_per_frame"]

    def recognize(x):
        feed = {k: np.zeros(inputs[k], "f") for k in ("filter_cache", "attn_cache")}
        prev = None
        tokens = []
        for start in range(0, len(x), step * spf):
            pcm = np.zeros((1, window), "f")
            clip = x[start : start + window]
            pcm[0, : len(clip)] = clip
            feed[tier + "_pcm"] = pcm
            probs, feed["filter_cache"], feed["attn_cache"] = session.run(out, feed)
            for i in probs[0, : (len(x) - start) // spf].argmax(-1):
                if i != prev and i != meta["blank_id"] and i < len(meta["vocab"]):
                    tokens.append(meta["vocab"][i])
                prev = i
        return " ".join("".join(tokens).split())

    return recognize


def intent(text):
    q = command_text(text)
    return ("wifi", "") if route(q) else action(q)


def corrected(size):
    # Use the pinned upstream implementation for its optional correction model.
    import hashlib
    import importlib.util
    import tempfile
    import os
    import onnxruntime as ort

    d = MODELS / ("asr4all-" + size)
    source = d / "asr4all_onnx.py"
    if (
        hashlib.sha256(source.read_bytes()).hexdigest()
        != "f173c6d61a004d8596d6f9b3623716167176639440920a92917f902d5566bba4"
    ):
        raise ValueError("Unexpected decoder script")
    spec = importlib.util.spec_from_file_location("reference", source)
    ref = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ref)
    tier = "stream_c32r8"
    meta = json.loads((d / "metadata.json").read_text())
    meta["tiers"] = [tier]
    meta["default_tier"] = tier
    meta["graphs"] = {
        k: v
        for k, v in meta["graphs"].items()
        if k in (tier, "pcec_c16", "pcec_c16_flush")
    }

    def options():
        opt = ort.SessionOptions()
        opt.intra_op_num_threads = 3
        opt.inter_op_num_threads = 1
        return opt

    ref.ort = SimpleNamespace(
        SessionOptions=options,
        InferenceSession=ort.InferenceSession,
        OrtValue=ort.OrtValue,
    )
    with tempfile.TemporaryDirectory() as td:
        temp = Path(td)
        for f in [*meta["graphs"].values(), meta["weights"]]:
            os.symlink(d / f, temp / f)
        (temp / "metadata.json").write_text(json.dumps(meta))
        engine = ref.Engine(td)
    assert engine.pcec
    return engine.decode_offline


def run(model, path, reps):
    start = time.perf_counter()
    if model not in ("moon", "hybrid", "s", "sp", "m", "mp"):
        raise ValueError("Unknown recognizer")
    if model in ("sp", "mp"):
        recognize = corrected(model[0])
    elif model in ("s", "m"):
        recognize = futo(model)
    else:
        moon = Moonshine(with_vad=False)
        recognize = moon.transcribe
        if model == "hybrid":
            from hybrid_candidate import choose

            original = moon.decode
            guesses = []

            def record(x):
                result = original(x)
                guesses.append(result)
                return result

            moon.decode = record

            def recognize(x):
                guesses.clear()
                base = moon.transcribe(x)
                return choose(guesses, base, ("Anees", "Aslam", "Zahra", "Nadia"))

    ears = SimpleNamespace(vad=make_vad(0.56), transcribe=lambda x: x)
    print(
        json.dumps(
            dict(model=model, load_ms=round(1000 * (time.perf_counter() - start), 1))
        ),
        flush=True,
    )
    with np.load(path) as bank:
        for i in range(len(bank)):
            category, truth = CASES[i % len(CASES)]
            for noisy in (False, True):
                x = bank[str(i)]
                if noisy:
                    rms = np.sqrt(np.mean(x * x))
                    x = x + np.random.default_rng(i).normal(
                        0, rms * 10 ** (-12 / 20), len(x)
                    ).astype("f")
                cap = Capture(ears)
                for j in range(0, len(x) - 639, 640):
                    if cap.push(x[j : j + 640]):
                        break
                audio = cap.finish()
                result = ""
                ms = []
                if isinstance(audio, np.ndarray):
                    if i == 0 and not noisy:
                        recognize(audio)
                    for _ in range(reps):
                        t = time.perf_counter_ns()
                        result = recognize(audio)
                        ms.append((time.perf_counter_ns() - t) / 1e6)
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
                        )
                    ),
                    flush=True,
                )
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (
        1048576 if sys.platform == "darwin" else 1024
    )
    print(json.dumps(dict(peak_mib=round(peak, 1), within_stage=peak <= 384)))


if __name__ == "__main__":
    run(sys.argv[1], sys.argv[2], int(sys.argv[3]))
