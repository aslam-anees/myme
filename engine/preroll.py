"""Bounded microphone buffers for ambient and voice sessions. No disk writes."""

from collections import deque
from contextlib import contextmanager
import queue
import threading
import time
import numpy as np


class LeadIn:
    def __init__(self):
        self.lock = threading.Lock()
        self.ring = deque(maxlen=50)  # 2 seconds, 40 ms per block
        self.live = None
        self.stream = None
        self.muted = False
        self.detector = None
        self.echo = None
        self.session = False
        self.voiced = deque(maxlen=6)
        self.ambient = deque(maxlen=10)
        self.floor = 0.
        self.attack = 0
        self.pending = deque(maxlen=self.ring.maxlen)
        self.watching = False
        self.handoff = False

    def arm(self):
        """Watch during generation and playback, including any speech during ASR."""
        if self.session:
            self.detector = self.capture_vad
        if self.detector is None:
            return
        if self.echo is None:
            from echo import EchoCanceller

            self.echo = EchoCanceller()
        self.detector.reset()
        self.voiced.clear()
        self.attack = 0
        with self.lock:
            self.pending.clear()
            # End-of-turn silence gives a local room floor. Cap the threshold
            # so recent speech cannot disable interruptions on a quiet mic.
            self.floor = min(.03, 2.0*float(np.median(self.ambient))) if len(self.ambient)>=6 else 0.
            if self.session:
                self.pending.extend((audio, rendering) for _, audio, rendering, _ in self.ring)
            else:
                self._clear()
            self.watching = True
            self.muted = False

    def interrupted(self):
        if not self.watching:
            return False
        with self.lock:
            blocks = list(self.pending)
            self.pending.clear()
        for index, (block, rendering) in enumerate(blocks):
            # Silero requires 160 ms of speech. Require sustained energy too,
            # so a click followed by the detector's hangover cannot barge in.
            x = block[:, 0]
            rms = float(np.sqrt(np.mean(x * x)))
            # Never boost faint loudspeaker residue into a speech candidate.
            self.voiced.append(rms > (max(self.floor,0.001) if rendering else 0.00035))
            gain = 1 if rendering else min(12.0, 0.012 / max(rms, 0.0001))
            self.detector.accept_waveform(x * gain if gain > 1 else x)
            confirmed = self.detector.is_speech_detected() and sum(self.voiced) >= 4
            self.attack = self.attack + 1 if confirmed else 0
            if self.attack >= 2:
                with self.lock:
                    self.watching = False
                    self.handoff = True
                    # Keep 640 ms before confirmation AND any newer audio
                    # already buffered while ASR or a lookup was running.
                    keep = 16 + len(blocks) - index - 1 + len(self.pending)
                    self.pending.clear()
                    while len(self.ring) > keep:
                        self._drop_oldest()
                return True
        return False

    def _drop_oldest(self):
        _, block, _, raw = self.ring.popleft()
        block.fill(0)
        raw.fill(0)

    def _clear(self):
        while self.ring:
            self._drop_oldest()

    def callback(self, audio, frames, clock, status):
        if self.muted:
            return
        raw = audio.copy()
        if self.echo is not None:
            audio = self.echo.process(audio[:, 0], clock)[:, None]
        rendering = self.echo is not None and self.echo.tail > 0
        with self.lock:
            if self.muted:
                return
            if not self.watching and not rendering:
                self.ambient.append(float(np.sqrt(np.mean(audio*audio))))
            if self.live is None:
                if status:
                    self._clear()
                    self.pending.clear()
                if len(self.ring) == self.ring.maxlen:
                    self._drop_oldest()
                self.ring.append((time.monotonic(), audio.copy(), rendering, raw))
                if self.watching:
                    self.pending.append((self.ring[-1][1], rendering))
            else:
                try:
                    self.live.put_nowait((audio.copy(), bool(status), raw))
                except queue.Full:
                    self.dropped = True

    def open(self):
        import sounddevice as sd
        from media_input import input_device

        self.stream = sd.InputStream(
            device=input_device(sd),
            samplerate=16000,
            channels=1,
            dtype="float32",
            blocksize=640,
            latency="low",
            callback=self.callback,
        )
        self.stream.start()

    def close(self):
        try:
            if self.stream is not None:
                self.stream.close()
        finally:
            self.stream = None
            self.mute(True)
            self.echo = None

    def mute(self, value):
        with self.lock:
            self.pending.clear()
            if self.session and self.watching and not value:
                # A user may begin in the last syllable, before VAD can decide.
                while len(self.ring) > 8:
                    self._drop_oldest()
            elif not (self.handoff and not value):
                self._clear()
            self.watching = False
            if value:
                self.handoff = False
            self.muted = value

    @contextmanager
    def capture(self, include):
        with self.lock:
            now = time.monotonic()
            self.live = queue.Queue(100)
            self.dropped = False
            if include:
                for at, audio, _, raw in self.ring:
                    if now - at <= 2:
                        self.live.put_nowait((audio.copy(), False, raw.copy()))
            self.prefix = self.live.qsize()
            self.interrupt_prefix = self.handoff and bool(self.prefix)
            self.handoff = False
            self._clear()
            self.muted = False
        try:
            yield self
        finally:
            with self.lock:
                self.muted = not self.session
                self.live = None
                self.raw = None

    def read(self, frames):
        if self.dropped:
            raise BufferError()
        try:
            audio, status, self.raw = self.live.get(timeout=1)
            return audio, status
        except queue.Empty as exc:
            raise OSError("Microphone stopped") from exc
