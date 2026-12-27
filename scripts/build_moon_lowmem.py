"""Build a separate 0.1.6 ASR runtime for Small or Medium retries. Run during setup only."""

import argparse
import hashlib
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from importlib.metadata import version
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine"))
from paths import DATA

REV = "d8d8fa29d05ca67441a7719e70099f9f48917a93"
REPO = "moonshine-ai/moonshine"


def run(*args, cwd=None):
    subprocess.run(
        args, check=True, cwd=cwd, env=dict(os.environ, GIT_LFS_SKIP_SMUDGE="1")
    )


def build(work, dest, phased):
    sys.path.insert(0, str(DATA / "moon-runtime"))
    if version("moonshine-voice") != "0.1.6":
        raise RuntimeError("Install moonshine-voice==0.1.6 first")
    import moonshine_voice

    package = Path(moonshine_voice.__file__).parent
    host = (sys.platform, platform.machine())
    target, ort, library = {
        ("darwin", "arm64"): (
            "macos/arm64",
            "libonnxruntime.1.23.2.dylib",
            "libmoonshine.dylib",
        ),
        ("linux", "aarch64"): (
            "linux/aarch64",
            "libonnxruntime.so.1",
            "libmoonshine.so",
        ),
        ("linux", "x86_64"): ("linux/x86_64", "libonnxruntime.so.1", "libmoonshine.so"),
    }[host]
    src = work / "src"
    run(
        "git",
        "clone",
        "--filter=blob:none",
        "--depth=1",
        "--branch=v0.1.6",
        "--sparse",
        f"https://github.com/{REPO}.git",
        src,
    )
    if (
        subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=src).decode().strip()
        != REV
    ):
        raise RuntimeError("Unexpected Moonshine revision")
    run("git", "sparse-checkout", "set", "core", cwd=src)
    if phased:
        run(
            "git",
            "apply",
            Path(__file__).resolve().with_name("moon_phased.patch"),
            cwd=src,
        )
    core = src / "core"
    for name in (
        "cpp-annote/src/community1_cpp_annote_embedded.cpp",
        "moonshine-tts/src/zipvoice-voices-data.cpp",
    ):
        asset = core / name
        if asset.stat().st_size < 256:
            digest = asset.read_text().split("oid sha256:")[1].split()[0]
            run(
                "curl",
                "-fsSL",
                "--retry",
                "2",
                f"https://media.githubusercontent.com/media/{REPO}/{REV}/core/{name}",
                "-o",
                asset,
            )
            if hashlib.sha256(asset.read_bytes()).hexdigest() != digest:
                raise RuntimeError(f"Unexpected LFS asset {name}")
    ort_file = package / ort
    if sys.platform == "linux" and not ort_file.exists():
        # auditwheel moves the dependency and gives it a hashed SONAME.
        (ort_file,) = (package.parent / "moonshine_voice.libs").glob(
            "libonnxruntime-*.so.1"
        )
    shutil.copyfile(ort_file, core / "third-party/onnxruntime/lib" / target / ort)
    cpp = core / "ort-utils/ort-utils.cpp"
    code = cpp.read_text()
    key = '"session.use_ort_model_bytes_directly", "1"));'
    if code.count(key) != 1:
        raise RuntimeError("Unknown ORT config")
    cpp.write_text(
        code.replace(
            key,
            key
            + """
  LOG_ORT_ERROR(ort_api, ort_api->AddSessionConfigEntry(session_options, "session.use_ort_model_bytes_for_initializers", "1"));
  LOG_ORT_ERROR(ort_api, ort_api->SetIntraOpNumThreads(session_options, 2));""",
        )
    )
    out = work / "build"
    run("cmake", "-S", core, "-B", out, "-DCMAKE_BUILD_TYPE=Release")
    run(
        "cmake",
        "--build",
        out,
        "--target",
        "moonshine",
        "--parallel",
        os.getenv("JOBS", "1"),
    )
    staged = work / "runtime"
    shutil.copytree(
        package,
        staged / "moonshine_voice",
        ignore=shutil.ignore_patterns("__pycache__"),
    )
    if ort_file.parent != package:
        # Upstream builds with $ORIGIN as RUNPATH, so keep the actual SONAME.
        for dependency in ort_file.parent.glob("*.so*"):
            shutil.copy2(dependency, staged / "moonshine_voice" / dependency.name)
    shutil.copy2(out / library, staged / "moonshine_voice" / library)
    shutil.copyfile(src / "LICENSE", staged / "LICENSE")
    staged.rename(dest)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--phased",
        "--medium",
        dest="phased",
        action="store_true",
        help="build isolated encoder/decoder runtime",
    )
    phased = parser.parse_args().phased
    dest = DATA / ("moon-phased" if phased else "moon-lowmem")
    if dest.exists():
        raise SystemExit(f"{dest} already exists. Move it before rebuilding.")
    with tempfile.TemporaryDirectory(dir=DATA) as tmp:
        build(Path(tmp), dest, phased)
