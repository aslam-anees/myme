"""Local, explicitly enabled voice diagnostics. Never write in the audio callback."""

from contextlib import contextmanager
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import struct
from uuid import uuid4

_active = None


def directory(source=__file__):
    engine = Path(source).resolve().parent
    # Finder runs the copy in bin/macos/MyMe.app/Contents/Resources/engine.
    # Never modify the signed bundle or put recordings inside a package.
    if engine.parent.name == "Resources" and engine.parents[2].suffix == ".app":
        bundle = engine.parents[2]
        if bundle.parent.name != "macos" or bundle.parents[1].name != "bin":
            return None
        engine = bundle.parents[2] / "engine"
    return engine / "audio-logs"


def new_turn(turn):
    root = directory()
    if root is None or os.getenv("MYME_AUDIO_LOGS") == "0":
        return None
    try:
        if not (root / ".enabled").is_file():
            return None
    except OSError:
        return None
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
    return root / f"{stamp}-{int(turn)}-{uuid4().hex[:8]}"


def _wav(file, blocks):
    # WAVE_FORMAT_IEEE_FLOAT preserves even the quietest mic samples exactly.
    n = sum(x.size for x in blocks)
    file.write(
        struct.pack(
            "<4sI4s4sIHHIIHHH4sII4sI",
            b"RIFF",
            50 + 4 * n,
            b"WAVE",
            b"fmt ",
            18,
            3,
            1,
            16000,
            64000,
            4,
            32,
            0,
            b"fact",
            4,
            n,
            b"data",
            4 * n,
        )
    )
    for block in blocks:
        file.write(block.astype("<f4", copy=False).tobytes())


class Trace:
    def __init__(self, path):
        self.path = Path(path)
        self.tracks = {}
        self.stream = []
        self.pass_id = 0
        self.clear_id = 0
        self.results = []
        self.final = None

    def add(self, name, block):
        self.tracks.setdefault(name, []).append(block)

    def end_stream(self, text=None):
        if self.stream:
            self.pass_id += 1
            name = f"asr-{self.pass_id:02d}"
            self.tracks[name] = self.stream
            self.results.append(dict(track=name, text=text))
            self.stream = []

    def save(self):
        self.end_stream()
        if not self.tracks and self.final is None:
            return
        try:
            self.path.mkdir(mode=0o700, parents=True, exist_ok=True)

            def private(path, flags):
                return os.open(path, flags, 0o600)

            for name, blocks in self.tracks.items():
                with open(self.path / (name + ".wav"), "xb", opener=private) as out:
                    _wav(out, blocks)
            with open(self.path / "passes.json", "w", opener=private) as out:
                json.dump(dict(passes=self.results, final=self.final), out, indent=2)
        except OSError as exc:
            import logging

            logging.warning("Could not save local audio log (%s)", type(exc).__name__)
        finally:
            self.tracks.clear()
            self.final = None


@contextmanager
def recording(path):
    global _active
    previous = _active
    _active = Trace(path) if path else None
    try:
        yield
    finally:
        flush()
        _active = previous


def child_path(task):
    if _active and task in ("recognize", "warm-asr", "moon-retry"):
        return _active.path / task
    return None


def flush():
    if _active:
        _active.save()


def recognized(result):
    if _active:
        _active.final = result if isinstance(result, str) else result.value
        flush()


def block(name, samples):
    if _active:
        _active.add(name, samples)


def feed(samples):
    if _active:
        _active.stream.append(samples)


def end(text=None):
    if _active:
        _active.end_stream(text)


def denoised(original, result):
    if _active:
        _active.clear_id += 1
        key = f"clear-{_active.clear_id:02d}"
        _active.add(key + "-input", original)
        _active.add(key + ("-bypassed" if original is result else "-denoised"), result)
