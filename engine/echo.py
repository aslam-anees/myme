"""WebRTC AEC3 on the private processor. No recorded audio leaves RAM."""

from collections import deque
import time
import numpy as np
from pywebrtc_audio import AudioProcessor as WebRTC


class AudioClock:
    """Map an independent PortAudio device clock to local monotonic seconds."""

    def __init__(self, period):
        self.period = period
        self.next = None

    def at(self, timestamp, current):
        now = time.monotonic()
        offset = timestamp - current
        at = now + offset if abs(offset) < 1 else now
        # Avoid inserting/removing samples for ordinary callback scheduling jitter.
        if self.next is not None and abs(at - self.next) < 0.008:
            at = self.next
        self.next = at + self.period
        return at


class EchoCanceller:
    def __init__(self):
        self.apm = WebRTC(sample_rate=16000, echo_cancellation=True, noise_suppression=True, ns_level=2)
        # Single producer (speaker), single consumer (microphone). Only the
        # microphone calls the non-thread-safe native filter.
        self.queue = deque(maxlen=24)
        self.tail = 0
        self.adc = AudioClock(0.040)
        self.silent_path = 0
        self.no_echo = False

    def playback(self, block, dac=None):
        x = np.asarray(block, dtype=np.float32).reshape(-1)
        if x.size < 480:
            x = np.pad(x, (0, 480 - x.size))
        # Fractional sample positions for the exact 3:2 render/capture ratio.
        far = np.empty(320, dtype=np.float32)
        far[::2] = x[::3]
        far[1::2] = (x[1::3] + x[2::3]) * 0.5
        self.queue.append((dac, far))

    def process(self, block, clock=None):
        near = np.ascontiguousarray(block, dtype=np.float32).reshape(-1)
        adc = (
            self.adc.at(clock.inputBufferAdcTime, clock.currentTime) if clock else None
        )
        if not self.queue and not self.tail:
            return near.copy()
        far = np.zeros_like(near)
        if adc is None:
            for i in range(0, near.size, 320):
                if self.queue:
                    far[i : i + 320] = self.queue.popleft()[1]
                    self.tail = 12
        else:
            # Give WebRTC a little lookahead. Preserve gaps on output underrun,
            # and skip stale render data after a dropped microphone block.
            start = adc + 0.010
            while self.queue:
                dac, samples = self.queue[0]
                pos = round((dac - start) * 16000)
                if pos >= near.size:
                    break
                if pos + 320 > 0:
                    lo, hi = max(0, pos), min(near.size, pos + 320)
                    far[lo:hi] = samples[lo - pos : hi - pos]
                    self.tail = 12
                if pos + 320 > near.size:
                    break
                self.queue.popleft()
        self.tail = max(0, self.tail - 1)
        # AEC3 can suppress the first words on an acoustically isolated
        # output. Detect a digitally silent input despite sustained render.
        if np.max(np.abs(far)) > .025:
            if np.max(np.abs(near)) < 1e-6:
                self.silent_path += 1
                if self.silent_path >= 8:
                    self.no_echo = True
            else:
                self.silent_path = 0
        cleaned = self.apm.process(near, far)
        if not self.tail:
            self.silent_path = 0
            self.no_echo = False
        return near.copy() if self.no_echo else cleaned


class Speaker:
    """Publish only samples submitted to the DAC, including underrun silence."""

    def __init__(self, lead):
        self.lead = lead
        self.dac = AudioClock(0.020)
        self.cancel = None
        self.pending = deque()
        self.deadline = 0.0
        self.offset = 0
        self.end = 0.0

    def callback(self, output, frames, clock, status):
        at = self.dac.at(clock.outputBufferDacTime, clock.currentTime)
        output.fill(0)
        if self.cancel is not None and self.cancel.is_set():
            return
        written = 0
        # Fill the rest of this same DAC block from the next ready chunk.
        # Only this callback consumes the queue and advances the offset.
        while written < frames and self.pending:
            audio = self.pending[0]
            n = min(frames - written, len(audio) - self.offset)
            output[written : written + n, 0] = audio[self.offset : self.offset + n]
            self.offset += n
            written += n
            if self.offset == len(audio):
                self.end = at + written / 24000
                self.offset = 0
                self.pending.popleft()
        if written:
            self.lead.echo.playback(output[:, 0], at)

    def __enter__(self):
        import sounddevice as sd

        self.stream = sd.OutputStream(
            samplerate=24000,
            channels=1,
            dtype="float32",
            blocksize=480,
            latency="low",
            callback=self.callback,
        )
        self.stream.start()
        return self

    def play(self, audio, stop, interrupt):
        self.cancel = stop
        if not self._wait(stop, interrupt, drain=False):
            return
        self.deadline = max(time.monotonic(), self.deadline) + len(audio) / 24000
        self.pending.append(audio)

    def drain(self, stop, interrupt):
        self._wait(stop, interrupt, drain=True)

    def _wait(self, stop, interrupt, drain):
        while True:
            if stop.is_set() or interrupt():
                self.stream.abort()
                return False
            if drain:
                if not self.pending and time.monotonic() >= self.end:
                    return True
            elif len(self.pending) < 2:
                return True
            if not self.stream.active or time.monotonic() > self.deadline + 2:
                raise OSError("Speaker stream stopped")
            stop.wait(0.008)

    def __exit__(self, *_):
        self.stream.close()
