"""Prepare a native FUTO benchmark using ExecuTorch 1.5 shared libraries."""

import hashlib
import os
from pathlib import Path
import subprocess
import sys
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "engine"))
from paths import MODELS  # noqa: E402

REV = "7d6e9145109a5bece4f05831d046e93d27e38a99"
URL = f"https://huggingface.co/futo-org/asr4all-m/resolve/{REV}/executorch/"
bundle = MODELS / "asr4all-m" / "et"
tmp = ROOT / "tmp"
tmp.mkdir(exist_ok=True)
bundle.mkdir(parents=True, exist_ok=True)


def fetch(dest, url, digest):
    def sha(path):
        with path.open("rb") as f:
            return hashlib.file_digest(f, "sha256").hexdigest()

    if dest.exists() and sha(dest) == digest:
        return
    part = dest.with_suffix(dest.suffix + ".part")
    with urlopen(url, timeout=90) as response, part.open("wb") as out:
        while block := response.read(1024**2):
            out.write(block)
    if sha(part) != digest:
        raise ValueError(dest)
    part.replace(dest)


fetch(
    bundle / "metadata.json",
    URL + "xnnpack_int8/metadata.json",
    "298e1c287b31892c9a04c340e2b1e266ba2ced83bdc08f76d0d68b62129ea606",
)
fetch(
    bundle / "asr_encoder.pte",
    URL + "xnnpack_int8/asr_encoder.pte",
    "d08648b914a90669986f943011099fb518783ca0bebb3fd9a4ded53ad5067763",
)
fetch(
    bundle / "asr4all_executorch.py",
    URL + "asr4all_executorch.py",
    "0918a4dd55806de15943112314c701527e818fc0a3628c4879ba709bbea997af",
)
fetch(
    tmp / "threadpool.h",
    "https://raw.githubusercontent.com/pytorch/executorch/v1.5.0/extension/threadpool/threadpool.h",
    "25c15b8a588b64f40495957654938e0246a52a8fb67106c1994614fd8f2abb56",
)
et = Path(sys.argv[1]).resolve()
lib = et / "lib"
mac = sys.platform == "darwin"
subprocess.run(
    [
        os.environ.get("CXX", "c++"),
        "-O3",
        "-std=c++17",
        "-fPIC",
        "-dynamiclib" if mac else "-shared",
        "-I",
        str(tmp),
        "-I",
        str(et.parent / "torch/include"),
        "-I",
        str(et / "include"),
        str(ROOT / "scripts/asr_et.cpp"),
        "-L",
        str(lib),
        f"-Wl,-rpath,{lib}",
        *([] if mac else ["-Wl,--no-as-needed"]),
        "-lexecutorch",
        "-lexecutorch_backend_xnnpack",
        "-lexecutorch_kernels_optimized",
        "-lexecutorch_kernels_quantized",
        "-lexecutorch_threadpool",
        "-o",
        str(bundle / ("asr_et.dylib" if mac else "asr_et.so")),
    ],
    check=True,
)
