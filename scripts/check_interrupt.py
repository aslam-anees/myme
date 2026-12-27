"""Replay an interruption through the real VAD and recognizer with mocked audio devices."""

import sys
import os
from pathlib import Path
from types import SimpleNamespace
from threading import Event
from unittest.mock import patch
import numpy as np

sys.path.insert(
    0,
    os.environ.get(
        "MYME_TEST_ENGINE", str(Path(__file__).resolve().parents[1] / "engine")
    ),
)
import worker  # noqa: E402
import echo  # noqa: E402
from speech import Kokoro, Moonshine, make_vad, command_text  # noqa: E402


class Replay(worker.LeadIn):
    def read(self, frames):
        if self.live.empty():
            self.callback(next(self.tail), 640, None, None)
        return super().read(frames)


lead = Replay()
lead.detector = make_vad()
voice = Kokoro()
audio = voice.speak("What time is it?", "Heart")
data = np.interp(np.arange(0, len(audio), 1.5), np.arange(len(audio)), audio)
data = np.pad(data, (6400, 16000 * 8)).astype("f")
lead.tail = iter(data[i : i + 640, None] for i in range(0, len(data), 640))
stop = Event()
models = SimpleNamespace(
    voice=SimpleNamespace(speak=lambda _: np.ones(24000 * 5, "f")),
    lead=lead,
    ears=Moonshine(),
)
writes = 0


class Clock:
    now = 0.0

    @classmethod
    def pump(cls, _):
        global writes
        writes += 1
        at = cls.now
        callback = stream.call_args.kwargs["callback"]
        callback(
            np.empty((480, 1), "f"),
            480,
            SimpleNamespace(currentTime=at, outputBufferDacTime=at + 0.020),
            None,
        )
        cls.now += 0.020
        if writes % 2 == 0:
            lead.callback(
                next(lead.tail),
                640,
                SimpleNamespace(
                    inputBufferAdcTime=cls.now - 0.040, currentTime=cls.now
                ),
                None,
            )


with (
    patch("sounddevice.OutputStream") as stream,
    patch.object(worker, "emit") as emit,
    patch.object(echo, "time", SimpleNamespace(monotonic=lambda: Clock.now)),
    patch.object(stop, "wait", side_effect=Clock.pump),
):
    out = stream.return_value
    worker.answer(models, 3, "hello", [], stop)
    out.abort.assert_called_once()
    emit.assert_any_call(3, "interrupt")
    assert stop.is_set() and all(c.args[1] != "delivered" for c in emit.call_args_list)
    lead.mute(False)
    follow = worker.listen(models, 4, Event())
    assert command_text(follow) == "what time is it", follow
    print(
        f"Stopped at {writes * 20 - 400} ms after synthetic speech start, prefix {lead.prefix * 40} ms, heard {follow}"
    )
