"""Exercise desktop routing with scripted speech and a session-only journal."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
HARNESS = """
import os, sys
sys.path.insert(0, os.environ['MYME_TEST_ENGINE'])
import worker
questions = iter(["I'm going movie tomorrow", "Movie", "Dune 3",
                  "Just check when Dune 3 was released.", "Who directed it?",
                  "Remember that my favorite drink is tea.", "What is my favorite drink?"])
worker.listen = lambda *args, **kwargs: next(questions)
def answer(models, turn, question, history, stop, silent=False, reading=None):
    worker.emit(turn, 'delta', reading or 'MISROUTED')
    worker.emit(turn, 'delivered', reading or 'MISROUTED')
worker.answer = answer
original = worker.handle
worker.handle = lambda models, request, stop: original(object(), request, stop)
worker.main()
"""


def main():
    with tempfile.TemporaryDirectory() as tmp:
        engine = Path(tmp) / "engine"
        engine.mkdir()
        (engine / "worker.py").write_text(HARNESS)
        env = dict(
            os.environ,
            MYME_HOME=tmp,
            MYME_TEST_ENGINE=str(ROOT / "engine"),
            MYME_PYTHON=sys.executable,
            MYME_AMBIENT="0", MYME_SESSION_ONLY="1",
            MYME_STAGED="1",
        )
        with subprocess.Popen(
            [sys.argv[1]],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            env=env,
            text=True,
        ) as p:

            def send(i, name):
                print(json.dumps(dict(id=i, event=name)), file=p.stdin, flush=True)

            def until(name):
                output = ""
                for line in p.stdout:
                    event = json.loads(line)
                    assert event["event"] != "error", event
                    assert event["event"] != "memory-update"
                    if event["event"] == "delta":
                        output += event["text"]
                    if event["event"] == name:
                        return output or event["text"]
                raise RuntimeError("Engine stopped")

            until("ready")
            for i in range(1, 4):
                send(i, "listen")
                assert "MISROUTED" not in until("done")
            send(4, "listen")
            assert until("movie") == "Dune 3 movie release date"
            send(5, "internet-off")
            send(6, "listen")
            assert "Internet is off" in until("done")
            send(7, "listen")
            assert "session" in until("done")
            send(8, "listen")
            assert "tea" in until("done")
            p.stdin.close()
            print(
                "Passed movie context, public-only query, offline follow-up, private save and recall."
            )


if __name__ == "__main__":
    main()
