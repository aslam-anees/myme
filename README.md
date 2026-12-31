# MyMe

An open-source voice companion for your desktop or a Raspberry Pi. Hold Home, ask a question, interrupt a reply or pick up an earlier conversation. Speech recognition, retrieval, generation and synthesis run locally after setup.

[Product page](https://aslam-anees.github.io/myme/) · [Controls and examples](docs/guide.md) · [Architecture](docs/architecture.md) · [Hardware and retrieval](docs/local-context.md)

<img src="docs/myme-desk.webp" width="820" alt="MyMe device concept beside a notebook and keys">

*Product concept. The desktop simulator and Raspberry Pi prototype are available to build today.*

## Try a visual answer

Ask “What time is it in Tokyo?” for an animated snapshot of the local time there. Or say “Split 80 dollars between four people with a 20 percent tip.” MyMe calculates $24.00 each on the device, without calling the language model or searching online. If a split leaves spare cents, the answer tells you how many people pay an extra cent.

On desktop and in round-touch mode, try these spoken requests. The ESP32 firmware uses its own interface.

| Ask MyMe | What appears |
| --- | --- |
| “How far is Tokyo from Paris?” | A globe with the great-circle route and approximate distance, computed offline |
| “Plot sine of x times cosine of y” | A locally sampled surface. “Plot x squared” draws a curve. |
| “Draw a fox” | With public search enabled, particles assemble into a rendition of a free Wikipedia lead image. |
| “Sunset orange” then “Same but darker” | A tinted reference image, followed by a local color edit during live voice |

See [visual answers](docs/guide.md#visual-answers) for supported functions, image selection and limitations.

## Quick start

Use Git LFS for the four core models (about 1 GB). Setup verifies SHA-256 before caching weights in your account. A source-only checkout can fetch them from the pinned upstream revisions instead. Allow additional space for the Python environment, auxiliary models and builds.

```sh
git lfs install
git clone https://github.com/aslam-anees/myme.git
cd myme
git lfs pull
```

Install current stable Rust, Python 3.11, Git and CMake. Setup needs internet access. **Desktop listening starts on by default.** Nearby speech can enter encrypted history. Get consent before opening the app. Public search starts off. You can enable it in the Home menu. Providers can see approved terms and your IP address.

To start with nearby listening paused and block runtime web requests, set `MYME_AMBIENT=0` and `MYME_WEB=0` in the app’s environment. On macOS, use the direct launch command below after setup. For setup without an automatic app launch, run `python3.11 engine/prepare.py` on macOS or `py -3.11 engine/prepare.py` on Windows.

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

Use 64-bit Raspberry Pi OS Lite, a C++ toolchain, Python 3.11 with venv, PortAudio and libseccomp2. Configure audio and serial devices first. Run setup on the Pi. Build the Rust binaries there or copy them from a matching ARM64 Linux host. The 1 GB target is experimental.

```sh
MYME_STAGED=1 python3.11 engine/prepare.py
cargo build --locked --release --no-default-features --bins
mkdir -p bin/pi5
cp target/release/myme-engine target/release/myme-uart bin/pi5/
MYME_STAGED=1 bin/pi5/myme-engine --check-voice
```

Use Linux or macOS for the USB pairing script. Install PlatformIO on the flashing host. Build both displays with `pio run -d firmware`. Follow [pairing and wiring](docs/local-context.md#two-displays) before starting `scripts/pi-device.sh`. The Pi processes audio, runs the models and owns the vault. One ESP32-S3 accepts input and the second mirrors status. The launcher disables public search and starts with ambient capture off.

### Run and verify

On desktop, hold the red Home button or Space for 450 ms. Wait for Listening. Ask “What is a gripper?” and then “What did I just ask?” Hold again to end live chat. Escape goes back. The desktop uses TinyASR after setup. On a configured Mac, use `./Try-Pi.command` for staged simulation. Simulation cannot establish board latency.

Use the [verification commands](docs/local-context.md#verification) with the private Python interpreter under `~/Library/Application Support/MyMe/private/venv/bin/python`, `%LOCALAPPDATA%\MyMe\private\venv\Scripts\python.exe` or `~/.local/share/MyMe/private/venv/bin/python`. Set `MYME_TEST_QWEN=1` to include real chat inference. Package built binaries with `sh scripts/package-local.sh mac-arm64`, `windows-x64` or `pi5` on a Unix host. Packages require setup. Never distribute your private runtime directory.

## Models

| Purpose | Default | Options |
| --- | --- | --- |
| Conversation | [Peymandc Qwen3.5 0.8B V2](https://huggingface.co/Peymandc/Qwen3.5-0.8B-Uncensored-Peymandc-V2-GGUF), Q4_K_M | Set `MYME_CHAT_MODEL=1.7b` at setup and launch for desktop Qwen3 1.7B. Staged mode keeps 0.8B. |
| Recall | [Qwen3-Embedding 0.6B](https://huggingface.co/Jgriosanz/Qwen3-Embedding-0.6B-Q4_K_M-GGUF), Q4_K_M | `MYME_EMBEDDING_MODEL` selects a compatible local GGUF. Lexical ranking covers unavailable embeddings. |
| Voice | [Kitten TTS 2 Mini](https://huggingface.co/KittenML/kitten-tts-2-mini), INT4 ONNX, Priya | Serena, Grace and Danny. Priya uses the Hindi voice style with English phonemes. ONNX Runtime needs no PyTorch. |
| Recognition | [Telegram TinyASR](https://huggingface.co/TelegramMessenger/TinyASR), INT4, English decoding | Run setup and launch with `MYME_ASR=moon-medium` on a supported ARM64 host to compare the legacy recognizer. |

The Git LFS files in `models/` contain the default chat, recall, voice and ASR packs. Setup downloads speaker, camera and other auxiliary assets separately. For alternate models, check the chat template, tokenizer, embedding pooling, license, memory and latency before shipping. Small models can invent details. Verify consequential answers against original sources.

## Build the hardware prototype

<img src="docs/myme-workbench.webp" width="820" alt="Workbench concept with a Raspberry Pi, one ESP32 board and a round screen">

*Illustrative single-display workbench. Wire the actual boards using the schematic below and their pin labels.*

Start with a Raspberry Pi 5 running 64-bit Raspberry Pi OS, a supported USB microphone and speaker, one ESP32-S3 DevKitC-1, a GC9A01A display, and a momentary button. For mirrored status, add a second ESP32-S3, display and pairing button. Use one dedicated 3.3 V USB-to-UART adapter per board. Power the Pi and ESP32 boards through their intended power inputs.

![MyMe wiring. The microphone and audio output connect to the Pi. Each ESP32-S3 has its own UART link and SPI display. Home connects to the primary board. The mirror has a pairing button.](docs/myme-wiring.svg)

| Connection | ESP32-S3 GPIO | Other end |
| --- | --- | --- |
| SPI clock, MOSI | 12, 11 | Display SCK, SDA/MOSI |
| Display control | 10, 9, 8 | Display CS, DC, RST |
| Home / pairing | 4 | Momentary switch to GND on each board. The mirror uses it only for pairing. |
| Host serial RX, TX | 17, 18 | Adapter TX, RX, respectively |
| Serial reference | GND | Adapter GND |

Use 3.3 V UART logic and connect ground. Leave the adapter’s power pin disconnected if each board is separately powered. Check the display breakout’s VCC and backlight requirements before wiring. Pair each board over its USB console, then connect the operational UART at 115200 baud (8N1). Set `MYME_UART` and, for two displays, `MYME_MIRROR_UART` to the actual adapter paths. See [Raspberry Pi configuration](https://www.raspberrypi.com/documentation/computers/configuration.html) and the [two-display pairing and launch guide](docs/local-context.md#two-displays).

| To build or modify | Start here |
| --- | --- |
| Board firmware and UART settings | [Sketch](firmware/myme/myme.ino), [PlatformIO environments](firmware/platformio.ini) |
| Pairing and Pi gateway | [Pairing script](scripts/pair-device.py), [Pi launcher](scripts/pi-device.sh), [UART gateway](src/bin/myme-uart.rs) |
| Local speech pipeline | [TinyASR adapter](engine/tinyasr_backend.py), [capture and synthesis](engine/speech.py), [voice worker](engine/worker.py) |
| Recall and on-disk data | [Retriever](engine/recall.py), [vault](src/vault.rs) |

## Measured speech recognition

On an Apple M4, TinyASR decoded 32 generated English clips in a median **23.6 ms** per clip. Moonshine Medium took **290.3 ms** under the same turn-level replay. Both made 12 word edits across 215 reference words (**5.58% WER**). These are warm recognizer timings with generated Priya audio. Microphone capture, turn detection, answer generation and playback are outside the timing window. See the [benchmark setup and results](docs/tinyasr-benchmark.md).

## Security and licensing

The vault uses AES-GCM. Desktop credential storage and Pi key files have different exposure. Keep Pi keys separately protected. Authenticated UART status is readable on the wire. Neither a compromised host nor physical extraction is covered. See [security limits](docs/local-context.md) and [runtime notes](engine/README.md).

MyMe code is licensed under [Apache 2.0](LICENSE). See [third-party notices](NOTICE). The static [website](docs/index.html) runs without a build step. Publish `main` → `/docs` in GitHub Pages.
