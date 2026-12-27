"""Replay a continuous chat through the private pipe. No real mic, speaker or vault."""

from pathlib import Path
import json
import os
import subprocess
import sys
import tempfile
import time

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "engine"))
from speech import Kokoro
from worker import local_answer, greeting_clip

HARNESS = """
import os,sys
sys.path.insert(0, os.environ['MYME_TEST_ENGINE'])
from unittest.mock import patch
from pathlib import Path
import numpy as np
import worker

class Replay(worker.LeadIn):
    n = 0
    def open(self):
        assert not Path('opened').exists(), 'microphone reopened'
        Path('opened').touch()
        self.stream = self
        self.active = True
    def close(self):
        self.active = False
        self.mute(True)
        Path('closed').touch()
    def read(self, frames):
        if self.live.empty():
            if getattr(self, 'previous', None) is not self.live:
                self.previous = self.live
                self.n += 1
                data = np.load(str(self.n)+'.npy')
                self.tail = iter(data[i:i+640,None] for i in range(0,len(data),640))
            self.callback(next(self.tail),640,None,None)
        return super().read(frames)

if __name__ == '__main__':
    with patch.object(worker,'LeadIn',Replay),patch('worker.Speaker'):
        worker.main()
"""


def main():
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        (root / "engine").mkdir()
        (root / "engine/worker.py").write_text(HARNESS)
        voice = Kokoro()
        for i, prompt in enumerate(
            ["Hello.", "How are you?", "What did I just ask?"], 1
        ):
            audio = voice.speak(prompt, "Heart")
            data = np.interp(
                np.arange(0, len(audio), 1.5), np.arange(len(audio)), audio
            )
            np.save(
                root / f"{i}.npy",
                np.pad(data, (112000 if i == 1 else 3200, 48000)).astype("f"),
            )
        del voice
        np.save(root / "4.npy", np.zeros(640 * 610, "f"))
        env = dict(
            os.environ,
            MYME_HOME=folder,
            MYME_TEST_ENGINE=str(ROOT / "engine"),
            MYME_PYTHON=sys.executable,
            MYME_STAGED="1",
            MYME_AMBIENT="0", MYME_SESSION_ONLY="1",
            MYME_PI_SIM="1",
        )
        with subprocess.Popen(
            [str(Path(sys.argv[1]).resolve())],
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        ) as proc:

            def send(turn, event):
                print(
                    json.dumps(dict(id=turn, event=event)), file=proc.stdin, flush=True
                )

            def until(target):
                result = []
                for line in proc.stdout:
                    e = json.loads(line)
                    assert e["event"] != "error", e
                    result.append(e)
                    if e["event"] == target:
                        return result
                raise AssertionError("worker exited")

            try:
                until("ready")
                send(0, "debug-on")
                for i, expected in enumerate(
                    ["day going", "how about you", "how are you"], 1
                ):
                    send(i, "live")
                    events = until("done")
                    print(
                        [e["text"] for e in events if e["event"] == "debug-input"],
                        flush=True,
                    )
                    text = " ".join(
                        e["text"] for e in events if e["event"] == "debug-played"
                    )
                    timing = next(
                        e["text"]
                        for e in reversed(events)
                        if e["event"] == "debug-latency"
                    )
                    print(i, text, timing, flush=True)
                    assert expected in text.lower(), text
                send(4, "live")
                assert not any(
                    e["event"] in ("thinking", "speaking", "delta")
                    for e in until("retry")
                )
                send(5, "lead-off")
                until("lead")
                assert (root / "closed").exists()
            finally:
                proc.stdin.close()

    start = time.perf_counter()
    text = local_answer(
        "Hello, I was going so far.", [{"role": "user", "text": "hello"}]
    )
    assert "How about you" in text and greeting_clip(text) is not None
    print(
        "Screenshot transcript to ready PCM in %.1f ms (ASR and playback excluded)"
        % ((time.perf_counter() - start) * 1000)
    )


if __name__ == "__main__":
    main()
