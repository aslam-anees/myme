# Moonshine Streaming Small as the primary recognizer

The Mac app selects Small when the phased runtime and the eight Small model files are installed. The configured Mac has both. Restart an existing session to pick up changes. Run `./Try-Small.command --pi-sim` to select Small explicitly with staged inference. The hybrid switch is commented out in that launcher and in `scripts/pi-device.sh`. The existing `Try-Hybrid.command` still selects Tiny with Small retries. Explicit `MYME_ASR` settings take priority. Without the phased installation the ordinary app retains its previous offline recognizer.

Small consumes microphone blocks throughout speech. The encoder can work while the person talks. MyMe does not display partial transcripts, so the decoder runs at a segment endpoint. The [phased runtime](moon_phased.patch) releases the encoder before loading decoder weights. If the speaker resumes, capture replays the retained prefix under the adaptive endpoint policy. Only Small handles these passes. The hybrid retry is disabled.

## Desktop microphone replay

Small now waits for Silero speech detection before feeding the encoder. It includes up to one second of filtered lead-in and holds the gain through pauses. Loud speech can lower the gain. In automatic mode Clear rechecks conversational audio when the estimated noise floor is within 14 dB of the louder frames. Blank results, digits and sensitive words retain the earlier 26 dB threshold.

These measurements compare the local Mac engine immediately before and after this change. They use the same 192 synthetic English clips and 140 continuations, with 40 ms simulated input blocks, Clear installed and Pi simulation off.

| Metric | Before | After |
|---|---:|---:|
| Word error rate | 6.12% | 4.81% |
| Clean / noisy word error rate | 3.57% / 8.68% | 3.26% / 6.36% |
| Correct command and arguments | 55/72 | 57/72 |
| False actions | 0/120 | 0/120 |
| End to text, median / p95 | 960 / 1577 ms | 768 / 1525 ms |
| Early stops on continuations | 0/140 | 0/140 |
| Matching last word on continuations | 135/140 | 135/140 |
| Peak process RSS | 512.7 MiB | 542.8 MiB |

Run the following with the private Python environment and the existing synthetic fixtures. This measures a resident process. Timing and peak memory can vary with system load and runtime allocations. These runs did not measure a physical microphone, language generation, playback or competing products.

```sh
python scripts/bench_endpoint.py adaptive moon-small-live >tmp/small-desktop.log
python scripts/score_endpoint.py tmp/small-desktop.log
```

## Earlier staged results

| Metric | Tiny + Small | Small only |
|---|---:|---:|
| Peak child RSS | 285.0 MiB | 245.7 MiB |
| Margin under 384 MiB | 99.0 MiB | 138.3 MiB |
| Word error rate | 6.74% | 4.65% |
| Clean / noisy WER | 3.57% / 9.92% | 3.26% / 6.05% |
| Correct commands | 56/72 | 57/72 |
| False actions | 0/120 | 0/120 |
| Ordinary end to text, median / p95 | 738 / 1505 ms | 752 / 1528 ms |
| Continuation end to text, median / p95 | 1420 / 1967 ms | 1431 / 1481 ms |
| Early stops | 0/140 | 0/140 |
| Continuations with matching final word | 131/140 | 135/140 |
| Second-model retries | 116/332 | 0/332 |

The reference is the saved [Tiny + Small hybrid](moonshine-hybrid.md) replay. Both runs use the same 192 ordinary synthetic English clips and 140 continuation trials, including pauses from 300 to 1200 ms. The comparison checks action names and arguments. Small gained seven command matches and lost six. For example, it recovered “space launches” but heard “fourth resolve” on one result-selection command.

The Apple M4 replay used 16 kHz audio, virtual 40 ms arrivals and the staged process protocol. End-to-text timing excludes language generation and speech playback. The runs happened separately. Small timing differences may reflect host load. The 384 MiB check measures the peak RSS of individual workers when they return results. It cannot enforce a hard memory cap during inference or account for Linux, the parent, device services and other users of the Zero 2 W's 512 MiB. Actual board speed, memory and natural microphone accuracy remain unverified.

## Reproduction

Use the private Python environment. A new installation needs Moonshine Voice 0.1.6, the Small model, and the phased native runtime for its platform. Skip the build if the Medium trial already installed the same runtime. Setup uses the network. Recognition stays local.

```sh
python scripts/fetch_moon_stream.py --hybrid
python scripts/build_moon_lowmem.py --phased
```

The fetch command also provisions Tiny for comparison. The hybrid additionally needs the [Small retry runtime](moonshine-hybrid.md). With the synthetic NPZ fixtures in `tmp`, run each configuration separately.

```sh
python scripts/bench_hybrid.py --small-only >tmp/small-only.replay.log 2>tmp/small-only-profile.log
python scripts/bench_hybrid.py --retry small >tmp/hybrid-reference.log 2>tmp/hybrid-reference-profile.log
python scripts/score_endpoint.py tmp/small-only.replay.log tmp/hybrid-reference.log
MYME_ASR=moon-small python scripts/check_stream_stage.py
```
