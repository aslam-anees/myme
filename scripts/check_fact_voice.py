"""Replay public synthetic voice turns through the release engine without a mic or vault."""
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile

import numpy as np

from check_live import HARNESS, ROOT, Kokoro

CASES = [
    "What is the capital of France?",
    "What is the source?",
    "What about Japan?",
    "Convert five miles to kilometers.",
    "What about ten?",
    "In meters?",
]
APPROVED = {
    "what is the capital of france": "France",
    "what is the capital of japan": "Japan",
}


def main():
    executable = Path(os.environ["TMPDIR"]) / "myme-cargo-target/release/myme-engine"
    engine = ROOT / "engine"
    signal.alarm(240)
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        (root / "engine").mkdir()
        (root / "engine/worker.py").write_text(HARNESS)
        voice = Kokoro()
        for i, phrase in enumerate(CASES, 1):
            audio = voice.speak(phrase, "Heart")
            data = np.interp(np.arange(0, len(audio), 1.5), np.arange(len(audio)), audio)
            np.save(root / f"{i}.npy", np.pad(data, (3200, 48000)).astype("f"))
        del voice
        env = dict(os.environ, MYME_HOME=folder, MYME_TEST_ENGINE=str(engine),
                   MYME_PYTHON=sys.executable, MYME_STAGED="1", MYME_AMBIENT="0", MYME_SESSION_ONLY="1",
                   MYME_PI_SIM="1", MYME_ASR="moon-medium")
        with subprocess.Popen([str(executable)], env=env, stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, text=True) as proc:
            def send(i, op, body=""):
                print(json.dumps(dict(id=i, event=op, text=body)), file=proc.stdin, flush=True)

            def receive():
                played = []
                for line in proc.stdout:
                    e = json.loads(line)
                    op = e["event"]
                    if op == "debug-played":
                        played.append(e["text"])
                    if op in ("debug-heard", "debug-route", "debug-played"):
                        print(op, e["text"][:180], flush=True)
                    if op in ("ready", "done", "fact", "fact-confirm", "retry", "error"):
                        return op, e["text"], " ".join(played)
                raise RuntimeError("Engine exited")

            try:
                assert receive()[0] == "ready"
                send(0, "debug-on")
                turn = 0
                for i, phrase in enumerate(CASES):
                    turn += 1
                    send(turn, "live")
                    op, body, played = receive()
                    print(i + 1, op, body, played, flush=True)
                    if i in (0, 2):
                        assert op == "fact", (phrase, op, body)
                        key = body.lower().strip().rstrip("?.!")
                        assert key in APPROVED, ("Unapproved query", body)
                        country = APPROVED[key]
                        send(turn + 1, "wait-source")
                        reply = subprocess.check_output(
                            [sys.executable, "-I", "-S", str(engine / "online.py")],
                            input=json.dumps(dict(kind="fact", query=body)), text=True, timeout=60)
                        hit = json.loads(reply)[0]
                        assert hit["source"] and country.lower() in hit["body"].lower(), hit
                        turn += 2
                        send(turn, "read-fact", json.dumps({k: hit.get(k, "") for k in
                                                          ("title", "body", "source", "detail")}))
                        op, body, played = receive()
                        capital = {"France": "paris", "Japan": "tokyo"}[country]
                        assert op == "done" and country.lower() in played.lower() and capital in played.lower(), (op, body, played)
                    else:
                        expected = {1: "wikidata", 3: "8.04672", 4: "16.09344", 5: "16093.44"}[i]
                        # Speech may verbalize numbers; inspect the played transcript.
                        assert op == "done" and played, (phrase, op, body, played)
                        if i == 1:
                            assert expected in played.lower(), played
                        else:
                            import re
                            digits = re.sub(r"[^0-9.]", "", played)
                            words = {"8.04672": "eight", "16.09344": "sixteen", "16093.44": "sixteen thousand"}
                            assert expected in digits or words[expected] in played.lower(), played
            finally:
                proc.stdin.close()
    signal.alarm(0)


if __name__ == "__main__":
    main()
