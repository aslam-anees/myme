"""The only model download path. The voice worker runs entirely offline."""

import gzip
import hashlib
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import tarfile
import urllib.request
import venv
from pathlib import Path
from paths import DATA, MODELS, ASR, KITTEN, VAD


def digest(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def fetch(path, url, sha):
    if path.is_file() and digest(path) == sha:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".part")
    bundled = Path(__file__).resolve().parents[1] / "models" / path.relative_to(MODELS)
    if bundled.is_file() and bundled.stat().st_size > 0:
        with bundled.open("rb") as source:
            pointer = source.read(42).startswith(b"version https://git-lfs.github.com/spec/")
        if not pointer:
            shutil.copyfile(bundled, temp)
            if digest(temp) != sha:
                temp.unlink()
                raise ValueError(f"Invalid bundled model: {path.name}")
            temp.replace(path)
            return
    print("Downloading", path.name, flush=True)
    with urllib.request.urlopen(url, timeout=90) as src, temp.open("wb") as out:
        shutil.copyfileobj(src, out)
    if digest(temp) != sha:
        raise ValueError(f"Checksum mismatch for {path.name}")
    temp.replace(path)


def unpack(folder, kind, sha, files):
    archive = MODELS / (folder.name + ".tar.bz2")
    fetch(
        archive,
        f"https://github.com/k2-fsa/sherpa-onnx/releases/download/{kind}-models/{archive.name}",
        sha,
    )
    with tarfile.open(archive) as src:
        for item in src:
            path = Path(item.name)
            if (
                not item.isfile()
                or path.is_absolute()
                or ".." in path.parts
                or path.parts[0] != folder.name
            ):
                continue
            if path.relative_to(folder.name).as_posix() not in files:
                continue
            dest = MODELS / path
            dest.parent.mkdir(parents=True, exist_ok=True)
            temp = dest.with_name(dest.name + ".part")
            with src.extractfile(item) as f, temp.open("wb") as out:
                shutil.copyfileobj(f, out)
            temp.replace(dest)


def prepare_tinyasr():
    from tinyasr_backend import ASSETS, REVISION, library_path
    base = f"https://huggingface.co/TelegramMessenger/TinyASR/resolve/{REVISION}/models/"
    for name, sha in ASSETS.items():
        archive = MODELS / "tinyasr" / name
        target = archive.with_suffix("")
        already_ready = target.is_file() and archive.is_file() and digest(archive) == sha
        if already_ready:
            continue
        fetch(archive, base + name, sha)
        with tempfile.TemporaryDirectory(dir=target.parent) as folder:
            temp = Path(folder) / target.name
            with gzip.open(archive, "rb") as source, temp.open("wb") as output:
                shutil.copyfileobj(source, output)
            temp.replace(target)

    dest = library_path()
    sources = Path(__file__).with_name("native") / "tinyasr" / "src"
    if dest.is_file() and dest.stat().st_mtime_ns >= max(
        path.stat().st_mtime_ns for path in sources.rglob("*.rs")
    ):
        return
    rustc = shutil.which("rustc") or Path.home() / ".cargo" / "bin" / (
        "rustc.exe" if os.name == "nt" else "rustc"
    )
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as folder:
        temp = Path(folder) / dest.name
        subprocess.run(
            [str(rustc), "--edition=2024", "--crate-name", "tinyasr",
             "--crate-type", "cdylib", "--cfg", 'feature="std"', "--cfg", 'feature="c-api"',
             "-C", "opt-level=3", "-C", "panic=abort", str(sources / "lib.rs"),
             "-o", str(temp)],
            check=True,
        )
        temp.replace(dest)


def models():
    from recall import MODEL_NAME, MODEL_REVISION
    fetch(
        MODELS / MODEL_NAME,
        "https://huggingface.co/Jgriosanz/Qwen3-Embedding-0.6B-Q4_K_M-GGUF/resolve/"
        "d06555e725d4d8f6e4a7dde0fd6765839ea8c498/" + MODEL_NAME,
        MODEL_REVISION,
    )
    from speakers_model import NAME, SHA
    fetch(MODELS / NAME,
          "https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-recongition-models/" + NAME, SHA)
    # Clear Studio.
    fetch(
        MODELS / "clear-studio.onnx",
        "https://huggingface.co/desert-ant-labs/clear/resolve/6b562fe4204c69680ccbcae54cf714bfaf47ee99/clear-studio.onnx",
        "4176990296374e972f0c347ddcc7988d216829cafc58e4d54a98dccd715107d9",
    )
    from model_config import SMALL, DESKTOP
    staged = os.getenv("MYME_STAGED") == "1" or (
        sys.platform == "linux" and platform.machine().lower() in ("aarch64", "arm64")
    )
    if staged or os.getenv("MYME_CHAT_MODEL") != "1.7b":
        fetch(
            MODELS / SMALL,
            "https://huggingface.co/Peymandc/Qwen3.5-0.8B-Uncensored-Peymandc-V2-GGUF/resolve/328956c35de77e36e4f26d3a95b5e6277e78b27c/Qwen3.5-0.8B-Uncensored-Peymandc-V2.Q4_K_M.gguf",
            "aa1c6765c2f1fa885294f45a58d15a302cf3415093dd9826d7136c0ed6324be4",
        )
    else:
        fetch(
            MODELS / DESKTOP,
            "https://huggingface.co/bartowski/Qwen_Qwen3-1.7B-GGUF/resolve/dcb19155b962dbb6389f4691a982043a8e651022/Qwen_Qwen3-1.7B-Q4_K_M.gguf",
            "72c5c3cb38fa32d5256e2fe30d03e7a64c6c79e668ad84057e3bd66e250b24fb",
        )
    from kitten_assets import KITTEN_FILES, KITTEN_REVISION
    base = "https://huggingface.co/KittenML/kitten-tts-2-mini/resolve/" + KITTEN_REVISION + "/"
    for filename, sha in KITTEN_FILES.items():
        fetch(KITTEN / filename, base + filename, sha)
    if os.getenv("MYME_ASR", "").startswith("moon"):
        unpack(
            ASR,
            "asr",
            "9ec31b342d8fa3240c3b81b8f82e1cf7e3ac467c93ca5a999b741d5887164f8d",
            {
                "encoder_model.ort",
                "decoder_model_merged.ort",
                "tokens.txt",
                "LICENSE",
                "README.md",
            },
        )
    fetch(
        VAD,
        "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/silero_vad.onnx",
        "9e2449e1087496d8d4caba907f23e0bd3f78d91fa552479bb9c23ac09cbb1fd6",
    )


def mac_runtime():
    # Finder launches can be denied access to a Homebrew Cellar on a removable
    # volume even when the same voice check passes in Terminal.
    base = Path(sys._base_executable).resolve()
    if not base.is_relative_to("/Volumes"):
        return
    if DATA.resolve().is_relative_to("/Volumes"):
        raise RuntimeError("Choose an internal MYME_DATA_DIR for Mac voice setup.")
    if not shutil.which("uv"):
        raise RuntimeError(
            "External Python detected. Install uv or an internal Python 3.11."
        )
    private = DATA / "python"
    subprocess.run(
        ["uv", "python", "install", "--no-bin", "--install-dir", private, "3.11"],
        check=True,
    )
    local = subprocess.check_output(
        ["uv", "python", "find", "--managed-python", "3.11"],
        env={**os.environ, "UV_PYTHON_INSTALL_DIR": str(private)},
        text=True,
    ).strip()
    if not Path(local).resolve().is_relative_to(private.resolve()):
        raise RuntimeError("Could not find MyMe's internal Python.")
    os.execv(local, [local, *sys.argv])


def prepare_venv(env):
    mac = sys.platform == "darwin"
    if mac and (env / "bin").is_dir():
        # venv leaves existing symlinks untouched. Repoint the launchers
        # without deleting installed packages or changing system Python.
        with tempfile.TemporaryDirectory(dir=env) as tmp:
            for name in ("python3.11", "python3", "python"):
                link = Path(tmp) / name
                link.symlink_to(
                    sys._base_executable if name == "python3.11" else "python3.11"
                )
                link.replace(env / "bin" / name)
    venv.create(env, with_pip=True, symlinks=mac)


def prepare_moon_medium(exe):
    """Install the local Medium model and phased runtime on ARM64."""
    scripts = Path(__file__).resolve().parents[1] / "scripts"
    runtime = DATA / "moon-runtime"
    if not (runtime / "moonshine_voice-0.1.6.dist-info" / "METADATA").is_file():
        subprocess.run(
            [exe, "-m", "pip", "install", "--upgrade", "--target", runtime,
             "moonshine-voice==0.1.6"], check=True,
        )
    subprocess.run([exe, scripts / "fetch_moon_stream.py", "--medium"], check=True)
    if not (DATA / "moon-phased" / "moonshine_voice").is_dir():
        subprocess.run([exe, "-m", "pip", "install", "cmake"], check=True)
        subprocess.run(
            [exe, scripts / "build_moon_lowmem.py", "--phased"], check=True,
            env={**os.environ, "PATH": str(exe.parent) + os.pathsep + os.environ["PATH"]},
        )


if __name__ == "__main__":
    if os.name != "nt":
        os.umask(0o077)
    DATA.mkdir(parents=True, exist_ok=True)
    env = DATA / "venv"
    if sys.platform == "darwin":
        mac_runtime()
    prepare_venv(env)
    exe = env / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    subprocess.run(
        [
            exe,
            "-m",
            "pip",
            "install",
            "-r",
            Path(__file__).with_name("runtime-requirements.txt"),
        ],
        check=True,
    )
    models()
    prepare_tinyasr()
    legacy_phased = os.getenv("MYME_ASR") in ("moon-small", "moon-medium", "moon-hybrid")
    arm64_host = (sys.platform, platform.machine()) in (("darwin", "arm64"), ("linux", "aarch64"))
    if legacy_phased and arm64_host:
        prepare_moon_medium(exe)
    subprocess.run([exe, Path(__file__).with_name("needle.py")], check=True)
