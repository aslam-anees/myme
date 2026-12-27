"""Exercise the desktop private pipe with generated audio. No mic, speaker or vault."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

# Inject only the audio interfaces in a temporary test worker. The actual
# recognizer, phrase playback loop, protocol and desktop core run unchanged.
HARNESS = """
import os, sys
sys.path.insert(0, os.environ["MYME_TEST_ENGINE"])
from unittest.mock import patch
import numpy as np
import worker

from speech import Kokoro
from_speaker = Kokoro()
def audio_frames():
    audio = from_speaker.speak("What is the capital of France?")
    samples = np.interp(np.arange(0,len(audio),1.5),np.arange(len(audio)),audio)
    padded = np.concatenate([np.zeros(3200),samples,np.zeros(16000*25)]).astype('f')
    while True:
        for i in range(0,len(padded),640):
            yield padded[i:i+640,None],False

with patch("sounddevice.InputStream") as mic, patch("sounddevice.OutputStream"):
    def start(*args,**kwargs):
        mic.return_value.__enter__.return_value.read.side_effect = audio_frames()
        return mic.return_value
    mic.side_effect = start
    worker.main()
"""


def check(binary, engine):
    with tempfile.TemporaryDirectory() as root:
        code = Path(root) / "engine" / "worker.py"
        code.parent.mkdir()
        code.write_text(HARNESS, encoding="utf-8")
        env = dict(
            os.environ,
            MYME_AMBIENT="0", MYME_SESSION_ONLY="1",
            MYME_HOME=root,
            MYME_PYTHON=sys.executable,
            MYME_TEST_ENGINE=str(engine),
            MYME_STAGED="0",
        )
        with subprocess.Popen(
            [binary],
            text=True,
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
        ) as proc:

            def send(turn, op, text=""):
                print(
                    json.dumps(dict(id=turn, event=op, text=text)),
                    file=proc.stdin,
                    flush=True,
                )

            def receive(end):
                events = []
                for line in proc.stdout:
                    data = json.loads(line)
                    assert data["event"] != "error", data
                    events.append(data)
                    if data["event"] == end:
                        return events
                raise RuntimeError("Early exit")

            try:
                receive("ready")
                send(0, "debug-on")
                send(1, "listen")
                events = receive("done")
                trace = {
                    e["event"]: e["text"]
                    for e in events
                    if e["event"].startswith("debug-")
                }
                assert "france" in trace["debug-heard"].lower()
                assert "france" in trace["debug-input"]
                assert "france" in trace["debug-prompt"].lower()
                assert "paris" in trace["debug-played"].lower()
                assert all(
                    label in trace["debug-latency"]
                    for label in ("ASR", "Reply", "Audio", "Total")
                )
                print(trace["debug-latency"])
                send(2, "mic-test")
                mic = receive("mic-result")
                assert all(
                    e["event"] in ("level", "listening", "mic-result") for e in mic
                )
                send(2, "debug-off")
                send(3, "listen")
                normal = receive("done")
                assert all(
                    not e["event"].startswith("debug-")
                    and e["event"] not in ("heard", "transcript", "prompt")
                    for e in normal
                )
                cues = [e["text"] for e in normal if e["event"] in ("thinking", "speaking")]
                assert cues and all(cue == "" or cue.isdecimal() for cue in cues), cues
                send(4, "read", "Happy birthday!")
                spoken = receive("done")
                assert any(e["event"] == "speaking" and e["text"] == "27" for e in spoken), spoken
                body = "Europe has many cities. Some are on rivers. The capital of France is Paris."
                for turn, op, expected in [
                    (5, "read", "europe"),
                    (6, "ask-page", "paris"),
                ]:
                    send(turn, op, body)
                    output = receive("done")
                    assert (
                        expected
                        in "".join(
                            e["text"] for e in output if e["event"] == "delta"
                        ).lower()
                    ), output
                    assert any(e["event"] == "speaking" for e in output)
                print(
                    "Passed debug, mic isolation, selected reading and spoken follow-up"
                )
            finally:
                proc.stdin.close()


if __name__ == "__main__":
    check(
        Path(sys.argv[1]).resolve(),
        Path(
            os.environ.get(
                "MYME_TEST_ENGINE", Path(__file__).resolve().parents[1] / "engine"
            )
        ).resolve(),
    )
