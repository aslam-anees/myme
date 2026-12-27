"""Fetch only the ONNX tiers used in the offline ASR comparison."""

import sys
import subprocess
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine"))
from paths import MODELS

for size, rev in (
    ("s", "87a6b5d093723fe37e9f69ad26307a3b95a31af0"),
    ("m", "7d6e9145109a5bece4f05831d046e93d27e38a99"),
):
    directory = MODELS / ("asr4all-" + size)
    directory.mkdir(parents=True, exist_ok=True)
    for f in (
        "metadata.json",
        "asr4all_onnx.py",
        "stream_c32r8.onnx",
        "asr4all.onnx.data",
        "pcec_c16.onnx",
        "pcec_c16_flush.onnx",
    ):
        dest = directory / f
        if not dest.exists():
            tmp = directory / (f + ".partial")
            subprocess.run(
                [
                    "curl",
                    "-fsSL",
                    "--retry",
                    "2",
                    f"https://huggingface.co/futo-org/asr4all-{size}/resolve/{rev}/onnx/{f}",
                    "-o",
                    str(tmp),
                ],
                check=True,
            )
            tmp.replace(dest)
