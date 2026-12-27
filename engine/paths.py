"""Locations shared by setup and the offline worker."""

import os
import platform
from pathlib import Path


def data_directory() -> Path:
    override = os.environ.get("MYME_DATA_DIR")
    if override:
        return Path(override).expanduser().resolve()
    if platform.system() == "Darwin":
        return Path.home() / "Library" / "Application Support" / "MyMe"
    if platform.system() == "Windows":
        return (
            Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
            / "MyMe"
        )
    return (
        Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "MyMe"
    )


DATA = data_directory() / "private"
MODELS = DATA / "models"
ASR = MODELS / "sherpa-onnx-moonshine-tiny-en-quantized-2026-02-27"
KITTEN = MODELS / "kitten-tts-2-mini"
VAD = MODELS / "silero_vad.onnx"


def cactus_cache(*, setup=False):
    """Keep Cactus manifests available to Finder without external disk access."""
    cache = DATA / "huggingface"
    if platform.system() == "Darwin" and (setup or cache.is_dir()):
        cache.mkdir(parents=True, exist_ok=True)
        os.environ.update(
            HF_HOME=str(cache),
            HF_HUB_CACHE=str(cache / "hub"),
            HF_TOKEN_PATH=str(cache / "token"),
            HF_HUB_DISABLE_IMPLICIT_TOKEN="1",
        )
