"""Exercise worker barge-in and handoff with a simulated room and real models.

No audio devices are opened. The simulated clock advances in 40 ms blocks.
"""

import os
from pathlib import Path
import sys
from threading import Event
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

sys.dont_write_bytecode = True
sys.path.insert(
    0,
    os.environ.get(
        "MYME_TEST_ENGINE", str(Path(__file__).resolve().parents[1] / "engine")
    ),
)
import worker  # noqa: E402
from speech import Kokoro, make_recognizer, command_text, live_vad  # noqa: E402

RATE = 16000
ONSET = 0.96
FRAME = 640


def resample(audio):
    return np.interp(
        np.arange(0, len(audio) - 1, 1.5), np.arange(len(audio)), audio
    ).astype("f")


class Room:
    def __init__(self, user):
        self.user = user
        self.clock = 0
        self.render = np.zeros(16 * RATE, "f")
        self.near = np.zeros(16 * RATE, "f")
        start = round(ONSET * RATE)
        self.near[start : start + len(user)] = user * 0.6
        rng = np.random.default_rng(17)
        self.noise = rng.normal(0, 0.0003, len(self.near)).astype("f")
        # Short clicks and noise bursts before the user speaks.
        for at in (0.12, 0.32, 0.52, 0.72):
            i = round(at * RATE)
            self.noise[i : i + 64] += rng.normal(0, 0.025, 64).astype("f")
        self.lead = None
        self.half = 0

    def playback(self, block):
        # Match the render reference sent to the actual echo canceller.
        self.lead.echo.playback(block)
        x = np.asarray(block, dtype="f").reshape(-1)
        x = np.pad(x, (0, 480 - len(x)))
        y = np.empty(320, "f")
        y[::2] = x[::3]
        y[1::2] = (x[1::3] + x[2::3]) * 0.5
        i = self.clock + self.half * 320
        self.render[i : i + 320] = y
        self.half += 1
        if self.half == 2:
            self.half = 0
            self.push()

    def push(self):
        i = self.clock
        if i + FRAME > len(self.near):
            raise AssertionError("Simulated microphone exhausted")
        # Direct path at 80 ms plus two room reflections.
        t = np.arange(i, i + FRAME)
        echo = np.zeros(FRAME, "f")
        for delay, gain in ((1280, 0.20), (1648, 0.05), (2032, -0.02)):
            src = t - delay
            valid = src >= 0
            echo[valid] += gain * self.render[src[valid]]
        mic = self.near[i : i + FRAME] + echo + self.noise[i : i + FRAME]
        self.clock += FRAME
        self.lead.callback(mic[:, None], FRAME, None, None)


class SimLead(worker.LeadIn):
    def __init__(self, room, thinking=False):
        super().__init__()
        self.room = room
        room.lead = self
        self.session = True
        self.capture_vad = live_vad()
        self.thinking = thinking
        self.detected_at = None

    def interrupted(self):
        if self.thinking and self.watching:
            self.room.push()
        hit = super().interrupted()
        if hit:
            self.detected_at = self.room.clock / RATE
        return hit

    def read(self, frames):
        if self.live.empty():
            self.room.push()
        return super().read(frames)


class SimSpeaker:
    def __init__(self, lead):
        self.lead = lead

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def play(self, audio, stop, interrupt):
        for i in range(0, len(audio), 480):
            if stop.is_set() or interrupt():
                return
            self.lead.room.playback(audio[i : i + 480])


def run_case(label, user, playback, ears, thinking):
    room = Room(user)
    lead = SimLead(room, thinking)
    stop = Event()
    events = []

    def tokens(history, question):
        # Simulate a native model call that remains in progress until cancelled.
        stop.wait(5)
        if not stop.is_set():
            raise AssertionError("Thinking interruption timed out")
        return
        yield

    models = SimpleNamespace(
        lead=lead,
        ears=ears,
        voice=SimpleNamespace(speak=lambda _: playback),
        tokens=tokens,
    )
    with (
        patch.object(worker, "Speaker", SimSpeaker),
        patch.object(
            worker, "local_answer", return_value=None if thinking else "Reply."
        ),
        patch.object(worker, "greeting_clip", return_value=None),
        patch.object(worker, "emit", side_effect=lambda *args: events.append(args)),
    ):
        worker.answer(models, 1, "Test question", [], stop)
        assert stop.is_set() and lead.detected_at is not None, events
        latency = lead.detected_at - ONSET
        assert 0 <= latency < 0.5, (label, latency)
        assert any(e[1] == "interrupt" for e in events), events
        assert not any(e[1] == "delivered" for e in events), events
        lead.mute(False)
        heard = worker.listen(models, 2, Event())
        assert isinstance(heard, str) and command_text(heard) == "what time is it", (
            heard
        )
        print(
            f"{label}: interrupted after {latency * 1000:.0f} ms, handoff {heard!r}",
            flush=True,
        )


def main():
    import onnxruntime as ort

    ort.set_seed(17)
    voice, ears = Kokoro(), make_recognizer()
    user = resample(voice.speak("What time is it?", "Michael"))
    sentence = voice.speak("The weather forecast calls for sunshine tomorrow.", "Heart")
    # Pad to complete 40 ms blocks before repeating.
    sentence = np.pad(sentence, (0, (-len(sentence)) % 960))
    playback = np.tile(sentence, 4)
    run_case("Speaker", user, playback, ears, False)
    run_case("Thinking", user, playback, ears, True)


if __name__ == "__main__":
    main()
