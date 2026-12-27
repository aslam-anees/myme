# Pi 5 (1 GB) timing replay

The Mac app normally uses desktop speed. Run `./Try-Pi.command` in the repository on the configured Mac for the staged Moonshine Streaming Medium simulation. The simulated device uses the actual speech and language models. It waits when the host finishes work faster than the chosen profile. These waits do not emulate an ARM CPU.

## Historical desktop results with Small

These numbers predate the Medium switch. Recalibrate before estimating Pi 5 performance.

Two runs per case on the Apple M4, identical Kokoro audio fixtures, live capture at 16 kHz with 40 ms blocks and adaptive endpointing. Times start at the last nonquiet input sample. They end at the first nonquiet output sample at the simulated playback sink, or at the timer event. They exclude physical microphone and speaker latency. No internet lookup is included in these times.

| Request | Staged Mac median | Assumed profile median | Peak sampled Mac process tree across both modes |
|---|---:|---:|---:|
| Hello, cached audio | 0.67 s | 1.94 s | 308 MiB |
| Five-minute timer, command dispatched | 1.49 s | 1.73 s | 329 MiB |
| Twelve plus eight, synthesized answer | 1.52 s | 4.46 s | 383 MiB |
| Who made you, two recognition retries | 1.25 s | 5.28 s | 327 MiB |
| Capital of France, SmolLM2 | 2.03 s | 9.83 s | 339 MiB |
| First day at work, Haidass | 1.93 s | 10.97 s | 459 MiB |

This is a small diagnostic sample. The timer and arithmetic transcripts used digits for spoken numbers. Recognition dropped the opening “I” in the chat fixture. The identity fixture initially collapsed into a single word. Two same-model replays at different rates agreed on the local identity question. This recovery path only accepts a limited set of read-only local questions.

For the Pi 5 with 1 GB RAM, the 704 MiB check is per inference process at result delivery on macOS and Linux. Sampled process-tree RSS sums the benchmark parent and children, can double-count shared pages and can miss brief spikes. It excludes the board OS and the Rust services. Check available memory, swap and throttling on hardware. A passing stage check does not establish total memory fit.

## Timing assumptions

The built-in numbers below are configurable stress assumptions. They have not been measured on a Pi 5 (1 GB). The recognizer can work while the user talks. The clock for each model load starts before process launch. A cached utterance skips synthesis. Live network calls retain the actual desktop network time. Live Debug measures estimated speech end to transcript, first text and first queued audio buffer when the live VAD supplies an end sample. Otherwise it uses capture completion. Total includes listening, playback and any source confirmation.

| Stage | Load floor | Work floor |
|---|---:|---|
| Moonshine Streaming Medium | 1.0 s | 0.6 s per audio second plus 0.85 s per finalization |
| Haidass | 1.0 s | 5 prompt tokens/s, 5 output pieces/s |
| Kokoro | 1.3 s | 1.5 s per output audio second, paced by chunk |

The model rates are approximations. Prompt length, audio length, CPU contention, memory pressure, thermal throttling, SD card speed and model caches all affect real hardware. A slow host cannot be accelerated by this profile. Use the same voice, runtime builds and model files when comparing machines.

## Calibrate on hardware

Install the private Python environment, both language models, Kokoro and the phased Medium runtime on the Pi 5 (1 GB). From the project root with that environment active, run the following commands. No microphone or private chat is used. The numeric JSON contains median stage timings only.

```sh
python scripts/calibrate_pi.py --runs 3 --output pi5.json
MYME_ASR=moon-medium MYME_PI_SIM=0 python scripts/bench_turn.py --runs 3
```

The second command requires psutil and measures the actual staged pipeline. Compare the resulting timings to the desktop replay. Copy the JSON to the Mac and use an absolute path.

```sh
./Try-Pi.command "$PWD/pi5.json"
```

The calibration utility refuses hosts other than Pi 5 by default. Its explicit `--host-check` option exercises the procedure on a development machine. A file produced there is unsuitable as a Pi reference. The Pi device launcher disables simulated waits.

## Repeat on the Mac

```sh
PY="$HOME/Library/Application Support/MyMe/private/venv/bin/python"
MYME_ASR=moon-medium MYME_PI_SIM=0 "$PY" scripts/bench_turn.py --runs 2 --fixtures tmp/pi5-turn-inputs
MYME_ASR=moon-medium MYME_PI_SIM=1 "$PY" scripts/bench_turn.py --runs 2 --fixtures tmp/pi5-turn-inputs
```

The fixture directory contains generated speech. The separate live lookup replay uses a virtual microphone, silent output and a session-only journal. With `--online` it also verifies public film lookups and synthesizes the returned source text. Its fast audio injection is intended for correctness checks only.
