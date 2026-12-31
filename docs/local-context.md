# Local conversation and connection

## Runtime

MyMe keeps its conversation journal in the existing AES-256-GCM vault. Each
live session has a random ID and each turn has an ID. The journal commits
only delivered phrases. Interrupted turns are marked, and stale events are
rejected. Older vaults load with default metadata.

For a normal answer the private worker requests a bounded journal view over
its inherited pipe. The view includes up to 512 recent messages and 16 older
lexical matches. `engine/recall.py` selects complete exchanges, explicit facts
and bounded nearby excerpts. It uses the local Qwen3 embedding GGUF to rank
candidates, combines similarity with lexical evidence, and limits cold indexing
work. Unavailable embeddings fall back to lexical ranking. The chat tokenizer
checks the prompt budget before generation.

Short follow-ups such as “tell me more” use the current session. A specific
question can retrieve relevant exchanges from older sessions. Messages with
different session or turn IDs cannot form a pair. Memory management commands
are excluded from ranking. Nearby excerpts need word overlap to enter the
ordinary answer prompt. Clearing a saved memory does not delete the original
conversation from the encrypted journal.

The embedding model is
[Jgriosanz/Qwen3-Embedding-0.6B-Q4_K_M-GGUF](https://huggingface.co/Jgriosanz/Qwen3-Embedding-0.6B-Q4_K_M-GGUF).
Setup pins its revision and SHA-256. Runtime loads only a local file. Cached
vectors are encrypted with the archive key and indexed with keyed tokens.
Memory edits clear the vector cache. The archive retains its existing keyed
word index. SQLite metadata and access patterns can still reveal information.

Explicit memories can be corrected by saying “Actually my favorite drink is
coffee” after saving that fact. Records retain the source session, turn and
time. Forgetting a memory removes its record. The original conversation
remains in the journal until separately removed according to the app's
retention policy.

Desktop and Pi default to Peymandc Qwen3.5 0.8B Q4_K_M. Set
`MYME_CHAT_MODEL=1.7b` during setup and launch for Qwen3 1.7B on desktop.
Staged runtimes keep the smaller checkpoint and
release the embedding process before chat inference. Staged cold indexing is
limited to eight passages per turn. Pi latency and total memory still require
measurement on the physical board.

Public search defaults off. Desktop users may enable screened public search
from the menu. Existing public providers are contacted only for approved
queries. The voice worker never opens an external IP socket. Verified source
titles and available URLs are saved locally and can be opened through
Type-C → Sources in the desktop simulator. The UART gateway forces web off.

## Pairing the ESP32-S3

Build the firmware with `pio run -d firmware` and flash it using the board's
USB connection. Build the private binaries with

```sh
cargo build --release --locked --no-default-features --bin myme-engine --bin myme-uart --target aarch64-unknown-linux-gnu
```

Copy both binaries from the target's release directory into `bin/pi5/`.
A Linux ARM64 linker is required for cross-compilation. On the Pi, run

```sh
python3 scripts/pair-device.py --port /dev/ttyUSB0 --key-file /path/to/private/link.key
```

Use the ESP32 USB console device for `--port`. Hold the action button while
resetting the ESP32 when prompted. Reset normally after pairing. If pairing
on a different computer, transfer the 32-byte key securely to the Pi with
owner-only permissions. Set `MYME_PAIR_KEY_FILE` to its location. The launcher
defaults to the MyMe private directory's `link.key`.

Connect the UART using the reference wiring in `firmware/myme/myme.ino`,
with common ground and 3.3 V logic. Run `scripts/pi-device.sh`. The gateway
negotiates a fresh HMAC-authenticated session, checks monotonically increasing
sequence numbers, sends heartbeats and cancels capture on link timeout. The
display receives status only. Frames are authenticated but not encrypted.
The USB provisioning exchange carries the key in cleartext and requires a
physically trusted connection. ESP32 NVS and a key file on the same disk do
not protect against physical extraction. Production hardware still needs
secure boot, flash encryption, protected key storage and sensor indicators.

## Verification

```sh
PYTHONPATH=engine python3 -m unittest discover -s engine -p 'test_*.py'
cargo test --locked --all-targets
cargo test --locked --no-default-features --bins
cargo build --locked --no-default-features --bin myme-uart
python3 scripts/test_uart.py
PYTHONPATH=engine python3 scripts/bench_context.py
PYTHONPATH=engine python3 scripts/bench_context.py --staged
pio run -d firmware
```

Use the MyMe private Python environment for the Python commands. The benchmark
uses synthetic facts and queries. Its small sample is a regression check and
does not establish general retrieval quality. Hardware testing must cover
power loss, reconnects, physical interruption, audio latency and peak RAM.

## Two displays

Flash one board at a time from a trusted host. Replace example serial devices with your actual paths. Both use a GC9A01A display with CS 10, DC 9, reset 8, SCLK 12 and MOSI 11. Connect an active-low button between GPIO 4 and ground. On each board cross RX 17 and TX 18 with a separate Pi UART TX and RX, using 3.3 V logic and a common ground. Disable any login console on those ports. The USB provisioning console is separate from the operational UART.

```sh
pio run -d firmware -e esp32s3 -t upload --upload-port /dev/ttyUSB0
python3 scripts/pair-device.py --port /dev/ttyUSB0 --key-file "$HOME/.local/share/MyMe/private/link.key"
pio run -d firmware -e mirror -t upload --upload-port /dev/ttyUSB1
python3 scripts/pair-device.py --port /dev/ttyUSB1 --key-file "$HOME/.local/share/MyMe/private/mirror.key"
```

Hold the button while resetting each board at the prompt. Reset normally afterwards. Keep the keys separate, outside the repository. On the Pi, with keys in place, run

```sh
export MYME_UART=/dev/serial0
export MYME_MIRROR_UART=/dev/ttyAMA2
export MYME_MIRROR_KEY_FILE="$HOME/.local/share/MyMe/private/mirror.key"
scripts/pi-device.sh
```

Omit both mirror variables for one display. The mirror acknowledges heartbeats but cannot initiate capture. It displays voice states and can lag or go offline. Check the primary for camera state. Test unplugging the primary, rejecting a mismatched key and stopping a live session before relying on hardware indicators. Stop the service before using `scripts/pi-device.sh --options`.
