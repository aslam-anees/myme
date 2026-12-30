"""Native TinyASR batch decoder for MyMe's bounded, local speech turns."""

import ctypes as C
import json
import os
import sys
import threading
from functools import lru_cache


from paths import DATA, MODELS

REVISION = "0b8ad96c026b90e3d47e20fa2b3d7b0c87a68239"
ASSETS = {
    "en-ru-uk.tzf.gz": "5215d4e6c90b9c119f1267862d83833ba5b6ea9c28c5df4ebefe4265e26f2f53",
    "silero_vad.onnx.gz": "4f4fd094f7d05a852d037c5c190c91fd2c0b87047f4f788da63ad7322e7fbc13",
}


def library_path(data=DATA):
    suffix = {"darwin": ".dylib", "win32": ".dll"}.get(sys.platform, ".so")
    return data / "native" / ("myme_tinyasr_v10" + suffix)


def ready(data, models):
    return library_path(data).is_file() and all(
        (models / "tinyasr" / name.removesuffix(".gz")).is_file()
        for name in ASSETS
    )


@lru_cache(maxsize=1)
def native():
    dll = C.CDLL(str(library_path()))
    ptr, string, size, integer = C.c_void_p, C.c_char_p, C.c_size_t, C.c_uint32
    signatures = {
        "version": (integer, ()),
        "load_file": (ptr, (string, string, ptr, size)),
        "set_threads": (None, (ptr, integer)),
        "free": (None, (ptr,)),
        "file_new": (ptr, (ptr, string, integer, ptr, size)),
        "file_set_context": (None, (ptr, string, string, string, C.c_float)),
        "file_push": (None, (ptr, C.POINTER(C.c_float), size)),
        "file_finish": (None, (ptr,)),
        "file_next": (string, (ptr,)),
        "file_free": (None, (ptr,)),
    }
    for name, (result, args) in signatures.items():
        symbol = getattr(dll, "tinyasr_" + name)
        symbol.argtypes = args
        symbol.restype = result
    if dll.tinyasr_version() != 10:
        raise RuntimeError("Unexpected TinyASR ABI. Rerun MyMe setup.")
    return dll


class TinyASR:
    name = "TinyASR INT4"

    def __init__(self, with_vad=True):
        from speech import make_vad

        self.vad = make_vad() if with_vad else None
        self._dll = native()
        self._lock = threading.Lock()
        self._hints = b""
        self._title = b""
        error = C.create_string_buffer(512)
        model_dir = MODELS / "tinyasr"
        self._model = self._dll.tinyasr_load_file(
            os.fsencode(model_dir / "en-ru-uk.tzf"),
            os.fsencode(model_dir / "silero_vad.onnx"),
            error, len(error),
        )
        if not self._model:
            raise RuntimeError("TinyASR model load failed: " + error.value.decode(errors="replace"))
        self._dll.tinyasr_set_threads(self._model, min(4, os.cpu_count() or 1))

    def vocabulary(self, words):
        with self._lock:
            self._hints = " ".join(words)[:1000].replace("\0", "").encode()

    def set_title(self, title, cached_release=False):
        with self._lock:
            self._title = (title or "")[:120].replace("\0", "").encode()

    def transcribe(self, samples):
        import numpy as np
        import audio_log

        audio = np.asarray(samples, dtype=np.float32).reshape(-1)
        if not audio.size or not np.isfinite(audio).all():
            return ""
        peak = float(np.quantile(np.abs(audio), .998))
        if peak < 1e-6:
            return ""
        audio = np.clip(audio * min(8.0, max(1.0, .32 / peak)), -1, 1)
        audio_log.feed(audio)
        with self._lock:
            error = C.create_string_buffer(512)
            handle = self._dll.tinyasr_file_new(self._model, b"en", 4, error, len(error))
            if not handle:
                raise RuntimeError("TinyASR decoder failed: " + error.value.decode(errors="replace"))
            try:
                self._dll.tinyasr_file_set_context(handle, self._title, self._hints, None, 0)
                words = []

                def drain():
                    while chunk := self._dll.tinyasr_file_next(handle):
                        words.extend(json.loads(chunk))

                for start in range(0, audio.size, 16000):
                    block = audio[start:start + 16000]
                    self._dll.tinyasr_file_push(
                        handle, block.ctypes.data_as(C.POINTER(C.c_float)), block.size,
                    )
                    drain()
                self._dll.tinyasr_file_finish(handle)
                drain()
                text = "".join(
                    ("" if word.get("join") or not i else " ") + word["text"]
                    for i, word in enumerate(words)
                ).strip()
            finally:
                self._dll.tinyasr_file_free(handle)
        audio_log.end(text)
        return text

    def __del__(self):
        if getattr(self, "_model", None):
            self._dll.tinyasr_free(self._model)
