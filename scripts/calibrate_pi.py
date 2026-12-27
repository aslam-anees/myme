"""Measure the installed models locally in fresh processes. No mic or vault access."""

import argparse
import json
import multiprocessing as mp
import os
from pathlib import Path
from statistics import median
import sys
from time import monotonic

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "engine"))


def probe(pipe, task, start, clip):
    import numpy as np
    from speech import Kitten, make_recognizer
    from staged import peak_mib

    rates = {}
    if task == "tts":
        voice = Kitten()
        ready = monotonic()
        audio = next(voice.speak_chunks("What is the capital of France?", "Priya"))
        rates["tts_load"] = ready - start
        rates["tts_rtf"] = (monotonic() - ready) / (len(audio) / 24000)
        # Synthetic test input only. It never enters the saved profile.
        samples = np.interp(np.arange(0, len(audio), 1.5), np.arange(len(audio)), audio)
        clip = np.pad(samples, (3200, 8000)).astype("f").tobytes()
    elif task == "asr":
        ears = make_recognizer(False)
        ready = monotonic()
        samples = np.frombuffer(clip, dtype="f")
        if hasattr(ears, "feed"):
            for i in range(0, len(samples), 640):
                ears.feed(samples[i : i + 640])
        encoded = monotonic()
        result = ears.transcribe(samples)
        rates["asr_load"] = ready - start
        rates["asr_rtf"] = (encoded - ready) / (len(samples) / 16000)
        rates["asr_final"] = monotonic() - encoded
        if "france" not in result.lower():
            raise RuntimeError("The synthetic speech check failed")
        clip = None
    else:
        from voice import Brain, load_chat

        brain = Brain()
        brain.chat = load_chat()
        ready = monotonic()
        stream = brain._generate([], "Explain why the sky looks blue in one sentence.", False)
        next(stream)
        first = monotonic()
        prompt_count = brain.chat.n_tokens - 1
        for _ in stream:
            pass
        elapsed = monotonic() - first
        count = brain.chat.n_tokens - prompt_count
        if count < 2 or elapsed <= 0:
            raise RuntimeError("No generated tokens")
        rates[task + "_load"] = ready - start
        rates[task + "_prompt"] = prompt_count / (first - ready)
        rates[task + "_decode"] = (count - 1) / elapsed
    pipe.send((rates, clip, peak_mib()))
    pipe.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument(
        "--host-check",
        action="store_true",
        help="Check the procedure on a development host",
    )
    args = parser.parse_args()
    if args.runs < 1:
        parser.error("Specify at least one run")
    model = Path("/proc/device-tree/model")
    if not args.host_check and not (
        model.is_file() and b"Raspberry Pi 5" in model.read_bytes()
    ):
        parser.error("Run on a Pi 5 or use --host-check for development only")
    os.environ.update(MYME_STAGED="1", MYME_PI_SIM="0", MYME_ASR="moon-medium")
    ctx = mp.get_context("spawn")
    timings = {}
    for _ in range(args.runs):
        clip = None
        for task in ("tts", "asr", "llm"):
            rx, tx = ctx.Pipe(duplex=False)
            process = ctx.Process(target=probe, args=(tx, task, monotonic(), clip))
            process.start()
            tx.close()
            try:
                if not rx.poll(300):
                    raise TimeoutError(task)
                rates, clip, peak = rx.recv()
            finally:
                rx.close()
                process.join(3)
                if process.is_alive():
                    process.terminate()
                    process.join()
            if process.exitcode:
                raise RuntimeError(f"{task} failed ({process.exitcode})")
            print(
                task, "peak RSS MiB", round(peak, 1) if peak else "unknown", flush=True
            )
            for k, value in rates.items():
                timings.setdefault(k, []).append(value)
    result = {k: round(median(v), 6) for k, v in timings.items()}
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print("Development host only" if args.host_check else "Pi 5", args.output)


if __name__ == "__main__":
    main()
