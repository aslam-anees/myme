"""One-time setup for the offline English streaming trial."""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine"))
from paths import DATA, MODELS

sys.path.append(str(DATA / "moon-runtime"))
from moonshine_voice.download import ModelArch, get_model_for_language

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--hybrid", action="store_true", help="download Tiny and Small")
parser.add_argument("--all", action="store_true", help="also download Small and Medium")
parser.add_argument("--small", action="store_true", help="download Small alone")
parser.add_argument("--medium", action="store_true", help="download Medium alone")
args = parser.parse_args()
sizes = (
    ("tiny", "small", "medium")
    if args.all
    else ("tiny", "small")
    if args.hybrid
    else ("small",)
    if args.small
    else ("medium",)
    if args.medium
    else ("tiny",)
)
for size in sizes:
    arch = ModelArch[size.upper() + "_STREAMING"]
    folder, _ = get_model_for_language("en", arch, cache_root=MODELS / "moon-stream")
    if Path(folder).name != "quantized_26_11_02":
        raise RuntimeError("Unexpected model revision. Check moonshine-voice==0.1.6")
    print(size, folder)
