"""Synthetic staged CPU test. Run with the private Python plus psutil. No live audio."""

import argparse
import os
from pathlib import Path
import subprocess
import sys
import time
import statistics

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine"))
QUESTION = "What is the capital of France?"
ANSWER = "The capital of France is Paris."


def child(stage, model):
    import numpy as np
    from speech import make_recognizer, Kokoro, command_text
    from paths import MODELS

    if stage == "fixture":
        audio = Kokoro().speak(QUESTION, "Heart")
        sys.stdout.buffer.write(
            np.interp(np.arange(0, len(audio), 1.5), np.arange(len(audio)), audio)
            .astype("f")
            .tobytes()
        )
    elif stage == "asr":
        result = make_recognizer(with_vad=False).transcribe(
            np.frombuffer(sys.stdin.buffer.read(), dtype="f")
        )
        assert command_text(result) == command_text(QUESTION), result
        print(result)
    elif stage == "tts":
        audio = Kokoro().speak(ANSWER, "Heart")
        print(round(len(audio) / 24000, 2), "s of audio")
    elif model == "haidass":
        from voice import Brain

        print("".join(Brain().tokens([], command_text(QUESTION))))
    else:
        from bench_model import load_model

        llm = load_model(
            model_path=str(MODELS / (model + ".gguf")),
            n_ctx=768,
            n_batch=64,
            n_threads=3,
            n_gpu_layers=0,
            verbose=False,
            seed=17,
        )
        result = llm.create_chat_completion(
            messages=[
                dict(
                    role="system",
                    content="Answer the question directly, in one short sentence.",
                ),
                dict(role="user", content=QUESTION),
            ],
            temperature=0,
            max_tokens=48,
        )
        print(result["choices"][0]["message"]["content"])


def benchmark(args):
    import psutil

    env = dict(
        os.environ,
        OPENBLAS_NUM_THREADS="1",
        OMP_NUM_THREADS="4",
        VECLIB_MAXIMUM_THREADS="4",
        PYTHONDONTWRITEBYTECODE="1",
    )

    def command(stage, model="haidass"):
        return [sys.executable, "-B", __file__, "--stage", stage, "--model", model]

    audio = subprocess.check_output(command("fixture"), env=env)
    print(
        "Synthetic input",
        round(len(audio) / 64000, 2),
        "seconds. Sampled child RSS limit",
        args.budget,
        "MiB",
        flush=True,
    )
    for stage, model in [
        ("asr", "haidass"),
        *(("llm", m) for m in args.models),
        ("tts", "haidass"),
    ]:
        times = []
        peaks = []
        for _ in range(args.runs):
            start = time.monotonic()
            with subprocess.Popen(
                command(stage, model),
                env=env,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
            ) as proc:
                monitor = psutil.Process(proc.pid)
                if stage == "asr":
                    proc.stdin.write(audio)
                proc.stdin.close()
                peak = 0
                while proc.poll() is None:
                    try:
                        peak = max(peak, monitor.memory_info().rss / 2**20)
                    except psutil.NoSuchProcess:
                        break
                    if peak > args.budget or time.monotonic() - start > 120:
                        proc.kill()
                        break
                    time.sleep(0.005)
                code = proc.wait()
                elapsed = time.monotonic() - start
                output = proc.stdout.read().decode().strip()
                peaks.append(peak)
                if code:
                    output = "over budget" if peak > args.budget else f"failed ({code})"
                    break
                times.append(elapsed)
        print(
            stage,
            model if stage == "llm" else "",
            f"max {max(peaks):.1f} MiB",
            f"{len(times)}/{args.runs} complete",
            f"median {statistics.median(times):.3f}s" if times else "",
            output,
            flush=True,
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--budget", type=int, default=704)
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--stage")
    parser.add_argument("--model")
    parser.add_argument("models", nargs="*", default=["haidass"])
    args = parser.parse_args()
    if args.stage:
        child(args.stage, args.model)
    else:
        benchmark(args)
