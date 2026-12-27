"""Replay spoken follow-ups through the staged engine. --online also reads a real source."""

import json
import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np

from check_live import HARNESS, ROOT, Kokoro

CASES = [
    ("When is Dune three releasing?", "movie", "Dune 3 movie release date"),
    ("I meant D U N E three.", "movie", "Dune 3 movie release date"),
    (
        "Wait. I ask, when is Dune three releasing?",
        "movie",
        "Dune 3 movie release date",
    ),
    ("Who directed it?", "movie", "Dune 3 movie director"),
    ("When was Toy Story three released?", "movie", "Toy Story 3 movie release date"),
    ("Who directed it?", "movie", "Toy Story 3 movie director"),
    ("Now you have to check it.", "movie", "Toy Story 3 movie director"),
    ("What is the weather in London?", "weather", "london"),
    ("What about tomorrow?", "forecast", "london"),
    ("Set a timer for five minutes.", "timer", "300"),
]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", help="path to the live engine executable")
    parser.add_argument(
        "--asr",
        choices=("whistle", "moon-small", "moon-medium"),
        default="moon-medium",
        help="ASR backend used for the synthetic conversation (default: moon-medium)",
    )
    parser.add_argument("--native", action="store_true", help="disable Pi simulation")
    parser.add_argument(
        "--online", action="store_true", help="allow approved source lookup"
    )
    args = parser.parse_args()
    executable = Path(args.executable).resolve()
    engine = executable.parent.parent / "Resources" / "engine"
    if not (engine / "worker.py").is_file():
        engine = ROOT / "engine"
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        (root / "engine").mkdir()
        (root / "engine/worker.py").write_text(HARNESS)
        voice = Kokoro()
        for i, (phrase, _, _) in enumerate(CASES, 1):
            audio = voice.speak(phrase, "Heart")
            data = np.interp(
                np.arange(0, len(audio), 1.5), np.arange(len(audio)), audio
            )
            np.save(root / f"{i}.npy", np.pad(data, (3200, 48000)).astype("f"))
        del voice
        env = dict(
            os.environ,
            MYME_HOME=folder,
            MYME_TEST_ENGINE=str(engine),
            MYME_PYTHON=sys.executable,
            MYME_STAGED="1",
            MYME_AMBIENT="0", MYME_SESSION_ONLY="1",
            MYME_PI_SIM="0" if args.native else "1",
            MYME_ASR=args.asr,
        )
        with subprocess.Popen(
            [str(executable)],
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        ) as proc:

            def send(i, op, body=""):
                print(
                    json.dumps(dict(id=i, event=op, text=body)),
                    file=proc.stdin,
                    flush=True,
                )

            def receive():
                for line in proc.stdout:
                    event = json.loads(line)
                    kind = event["event"]
                    if kind == "debug-played":
                        played.append(event["text"])
                    if kind in ("debug-heard", "debug-route", "debug-played"):
                        print(kind, event["text"][:150], flush=True)
                    if kind in (
                        "ready",
                        "done",
                        "research",
                        "movie",
                        "fact-confirm",
                        "fact",
                        "weather",
                        "forecast",
                        "timer",
                        "retry",
                        "error",
                        "search",
                        "web",
                        "news",
                    ):
                        return kind, event["text"]
                raise RuntimeError("Engine exited")

            assert receive()[0] == "ready"
            send(0, "debug-on")
            failures = []
            recovered = 0
            played = []
            for i, (phrase, op, expected) in enumerate(CASES, 1):
                send(i * 2, "live")
                result = receive()
                print(i, result, flush=True)
                retry = (
                    i == 1
                    and args.online
                    and result
                    in (
                        ("movie", "Doom 3 movie release date"),
                        ("movie", "June 3 movie release date"),
                    )
                )
                if not retry and result != (op, expected):
                    failures.append((phrase, result))
                    continue
                if args.online and i in (1, 2, 5):
                    # Only preapproved public test titles reach the provider.
                    reply = subprocess.check_output(
                        [sys.executable, "-I", "-S", str(engine / "online.py")],
                        input=json.dumps(dict(kind=op, query=result[1])),
                        text=True,
                        timeout=25,
                    )
                    hit = json.loads(reply)[0]
                    source = hit["body"]
                    assert hit["title"] == (
                        "Toy Story 3" if i == 5 else "Dune: Part Three"
                    ), hit
                    if retry:
                        assert source.startswith("If you meant "), source
                        recovered += 1
                        print(
                            "ASR name mismatch recovered by conditional source lookup."
                        )
                    assert "verify" not in source, source
                    played.clear()
                    hit.update(action=op, query=result[1], vision="")
                    send(i * 2 + 1, "read-fact", json.dumps(hit))
                    assert receive()[0] == "done"
                    assert "released" in " ".join(played).lower(), played
            proc.stdin.close()
            print(
                f"{len(CASES) - len(failures) - recovered} direct, {recovered} recovered, {len(failures)} failed."
            )
            if failures:
                print("Mismatches:", failures, flush=True)
            assert not failures, failures


if __name__ == "__main__":
    main()
