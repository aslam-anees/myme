# MyMe

An open-source voice companion for your desktop or a Raspberry Pi. Hold Home, ask a question, interrupt a reply or pick up an earlier conversation. Speech recognition, retrieval, generation and synthesis run locally after setup.

[Product page](https://aslam-anees.github.io/myme/) · [Controls and examples](docs/guide.md) · [Architecture](docs/architecture.md) · [Hardware and retrieval](docs/local-context.md)

<img src="docs/myme-listening.png" width="300" alt="MyMe simulator listening with the microphone indicator lit">

## Quick start

Use Git LFS for the three core models (about 986 MB). Setup verifies SHA-256 before caching weights in your account. A source-only checkout can fetch them from the pinned upstream revisions instead. Allow additional space for the Python environment, auxiliary models and builds.

```sh
git lfs install
git clone https://github.com/aslam-anees/myme.git
cd myme
git lfs pull
```

Install current stable Rust, Python 3.11, Git and CMake. Setup needs internet access. **The desktop microphone and public search can start enabled.** Nearby speech can enter encrypted history. Get consent before opening the app. For a private first run, set `MYME_AMBIENT=0` and `MYME_WEB=0` in the launch environment. Search providers can see approved terms and your IP address.

### Apple silicon

Install Xcode Command Line Tools. From the repository root run

```sh
./scripts/build-macos.sh
./Setup-Mac.command
```

Setup tests the voice path with generated audio and opens `bin/macos/MyMe.app`. For direct launch with web access and ambient capture disabled, run

```sh
MYME_WEB=0 MYME_AMBIENT=0 bin/macos/MyMe.app/Contents/MacOS/myme
```

### Windows x64

Install Visual Studio C++ Build Tools. In a Developer PowerShell session run

```powershell
.\scripts\build-windows.ps1
.\Setup-Windows.cmd
```

The display and engine executables live together in `bin/windows`. Keep the repository's engine directory available. The Mac and Windows setup scripts also work before building. In that case, launch the executable after the build.

### Raspberry Pi and ESP32

Use 64-bit Raspberry Pi OS Lite, a C++ toolchain, Python 3.11 with venv, PortAudio and libseccomp2. Configure audio and serial devices first. Build on the Pi or use a matching ARM64 build host. The 1 GB target is experimental.

```sh
MYME_STAGED=1 python3.11 engine/prepare.py
cargo build --locked --release --no-default-features --bins
mkdir -p bin/pi5
cp target/release/myme-engine target/release/myme-uart bin/pi5/
bin/pi5/myme-engine --check-voice
```

Install PlatformIO on the flashing host. Build both displays with `pio run -d firmware`. Follow [pairing and wiring](docs/local-context.md#two-displays) before starting `scripts/pi-device.sh`. The Pi processes audio, runs the models and owns the vault. One ESP32-S3 accepts input and the second mirrors status. The launcher disables public search and starts with ambient capture off.

### Run and verify

Hold the red Home button or Space for 450 ms. Wait for Listening. Ask “What is a gripper?” and then “What did I just ask?” Hold again to end live chat. Escape goes back. For desktop speed on a configured Mac use `./Try-Moonshine.command`. For staged simulation use `./Try-Pi.command`. Simulation cannot establish board latency.

Use the [verification commands](docs/local-context.md#verification) with the private Python interpreter under `~/Library/Application Support/MyMe/private/venv/bin/python`, `%LOCALAPPDATA%\MyMe\private\venv\Scripts\python.exe` or `~/.local/share/MyMe/private/venv/bin/python`. Set `MYME_TEST_QWEN=1` to include real chat inference. Package built binaries with `sh scripts/package-local.sh mac-arm64`, `windows-x64` or `pi5` on a Unix host. Packages require setup. Never distribute your private runtime directory.

## Models

| Purpose | Default | Options |
| --- | --- | --- |
| Conversation | [Peymandc Qwen3.5 0.8B V2](https://huggingface.co/Peymandc/Qwen3.5-0.8B-Uncensored-Peymandc-V2-GGUF), Q4_K_M | Set `MYME_CHAT_MODEL=1.7b` at setup and launch for desktop Qwen3 1.7B. Staged mode keeps 0.8B. |
| Recall | [Qwen3-Embedding 0.6B](https://huggingface.co/Jgriosanz/Qwen3-Embedding-0.6B-Q4_K_M-GGUF), Q4_K_M | `MYME_EMBEDDING_MODEL` selects a compatible local GGUF. Lexical ranking covers unavailable embeddings. |
| Voice | [Kitten TTS 2 Mini](https://huggingface.co/KittenML/kitten-tts-2-mini), INT4 ONNX, Priya | Serena, Grace and Danny. Priya uses the Hindi voice style with English phonemes. ONNX Runtime needs no PyTorch. |
| Recognition | Moonshine Streaming Medium on Apple silicon and Pi, Tiny fallback | See [recognition experiments](docs/asr-comparison.md) before changing runtime or memory budgets. |

The Git LFS files in `models/` contain the first three rows' default models. Setup downloads the recognizer, speaker, camera and other auxiliary assets separately. For alternate models, check the chat template, tokenizer, embedding pooling, license, memory and latency before shipping. Small models can invent details. Verify consequential answers against original sources.

## Security and licensing

The vault uses AES-GCM. Desktop credential storage and Pi key files have different exposure. Keep Pi keys separately protected. Authenticated UART status is readable on the wire. Neither a compromised host nor physical extraction is covered. See [security limits](docs/local-context.md) and [runtime notes](engine/README.md).

MyMe code is licensed under [Apache 2.0](LICENSE). See [third-party notices](NOTICE). The static [website](docs/index.html) runs without a build step. Publish `main` → `/docs` in GitHub Pages.
