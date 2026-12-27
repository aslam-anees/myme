# Tiny with an optional Small second pass

Run `./Try-Hybrid.command --pi-sim` from the configured Mac checkout. Hold the silver button for live conversation. Ordinary launch and `Try-Moonshine.command` are unchanged.

Tiny streams while the user speaks. The adaptive endpoint can reopen a provisional turn. After the final endpoint the stage closes and joins Tiny. A blank transcript or more than three seconds of trimmed audio can trigger Small, subject to an eight-second maximum. A parsed action or Wi-Fi request keeps Tiny's result. This avoids sending a good command through a second recognizer. The gate uses the local parser and never executes a tool. It cannot verify that every argument is correct.

Small receives only the final trimmed waveform in a new worker. It loads the streaming model and finalizes one pass on the retained audio. The handoff stays inside the private processor. Empty results, failed workers and over-budget Small results fall back to Tiny. Cancelling a turn cancels the retry. The launcher enables staged mode because two resident models would consume too much memory.

## Memory

[Moonshine Voice v0.1.6](https://github.com/moonshine-ai/moonshine/tree/v0.1.6/core) already maps ORT files. The separate retry runtime also enables `session.use_ort_model_bytes_for_initializers` so ORT can reference the mapped tensors. It uses two inference threads. The original quantized weights and the stock Tiny runtime are unchanged.

The standalone Small streaming replay dropped from **583.3 to 378.9 MiB** peak RSS. All 332 transcripts matched the stock run exactly, including punctuation. Both scored 4.88% WER and 57/72 commands. The standalone process kept the recognizer alive across fixtures and included the VAD and scoring harness. Its margin is too narrow to rely on for deployment. In the hybrid the short-lived Small worker handles just one finalized turn with no VAD or scoring code.

## Paired benchmark

| Path | WER | Commands /72 | False actions /120 | Median / p95 end to text | Peak worker RSS |
|---|---:|---:|---:|---:|---:|
| Tiny before retry | 7.29% | 54 | 0 | 686 / 1489 ms | 219.3 MiB |
| Tiny with selective Small | 6.74% | 56 | 0 | 737 / 1505 ms | 285.0 MiB |

Tiny alone handled 167/192 ordinary clips. The other 25 retries cost 417 ms median and 563 ms p95. On the longer pause fixtures 91/140 used Small, at 423 ms median and 621 ms p95. No retry failed. Across both sets Tiny handled 216/332 alone. Capture stopped early on 0/140 continuations. Final-word matches improved from 128 to 131.

An earlier duration-only policy retried 37 ordinary clips, achieved 6.90% WER and matched 55 commands. It sometimes replaced correct tool requests. The final policy skips recognized actions.

Tests used 192 ordinary synthetic English clips, with three voices, clean and noisy versions and 72 commands requiring exact arguments. The 140 continuation trials had 300–1200 ms gaps. A retained recording can still have transcription errors. This is a tuned development set. The gate needs independent validation on natural voices, accents and room noise.

The clock charges measured capture work against 40 ms arrivals. The Tiny column ends when its text is ready. The hybrid adds teardown, routing, spawning, loading, replay and finalization. Retries start from a fresh process with a potentially warm filesystem cache. Some development runs overlapped. Do not infer small performance differences from these timings. The measurements exclude LLM and TTS.

**Hardware scope** — Apple M4 CPU, separate spawned workers and the Pi simulation's 384 MiB stage check. The benchmark records the largest child RSS. The check rejects oversized output after inference and cannot prevent an OS out-of-memory kill. This does not measure total system memory or emulate Cortex-A53 throughput. The 512 MiB Zero 2 W still needs Linux, the parent, audio and other services. Verify peak system memory, swap, thermal throttling and latency on a real board before changing the default.

## Reproduce

Use the private Python environment and a checkout with the usual ASR dependencies, Git, curl, CMake and a C++20 compiler. Build on a development host matching the target architecture. The Mac build was tested. The Linux ARM64 path is unverified. Setup requires network access. The benchmark and voice worker run offline.

```sh
python -m pip install moonshine-voice==0.1.6
python scripts/fetch_moon_stream.py --hybrid
python scripts/build_moon_lowmem.py
```

The build requires a fresh private `moon-lowmem` directory name and does not overwrite an existing installation. On the configured Mac these setup steps are complete. Use the fixtures from [the endpoint benchmark](endpoint.md), copying the two synthetic NPZ files for Linux.

```sh
python scripts/bench_hybrid.py >tmp/gated.replay.log 2>tmp/gated-profile.log
python scripts/score_hybrid.py tmp/gated.replay.log
python scripts/score_endpoint.py tmp/gated.replay.log
```

For standalone Small on the configured Mac run the following separately.

```sh
PYTHONPATH="$HOME/Library/Application Support/MyMe/private/moon-lowmem" python scripts/bench_endpoint.py adaptive moon-small >tmp/small-low.replay.log
python scripts/score_endpoint.py tmp/small-low.replay.log
```

## Tiny with a Medium retry

Run `./Try-Hybrid-Medium.command --pi-sim` on this Mac. The launcher selects Medium for the second pass only. The Small launcher and regular app defaults are unchanged. The new runtime is for a private worker processing one finalized utterance at a time.

Applying Small's mapped initializers and two threads to Medium still took **439.8 MiB** on the first clean fixture. The additional [runtime patch](../scripts/moon_phased.patch) defers decoder creation until decoding begins. It releases the encoder session before unmapping its model file. The audio representation and attention cache survive the switch. If another segment needs encoding, the runtime releases the decoder first. Repeated switching can add latency, so Tiny continues to handle streaming updates.

The quantized Medium weights are unchanged. A sandboxed comparison with networking disabled produced identical text to stock Medium on six synthetic inputs, including one with an internal pause and one eight seconds long. Peak worker RSS ranged from 343.0 to 357.5 MiB in those checks. These six comparisons check the new runtime on a sample of inputs.

### Matched replay

| Metric | Tiny + Small | Tiny + Medium |
|---|---:|---:|
| Peak child RSS | 285.0 MiB | 372.3 MiB |
| Margin under 384 MiB | 99.0 MiB | 11.7 MiB |
| Ordinary word error rate | 6.74% | 6.74% |
| Commands with correct arguments | 56/72 | 57/72 |
| False actions | 0/120 | 0/120 |
| Ordinary end to text, median / p95 | 738 / 1505 ms | 716 / 1491 ms |
| Ordinary retry cost, median / p95 | 417 / 563 ms | 421 / 476 ms |
| Paused retry cost, median / p95 | 423 / 621 ms | 600 / 975 ms |
| Early stops | 0/140 | 0/140 |
| Correct final word after pause | 131/140 | 135/140 |

Both runs retried the same 25/192 ordinary inputs and 91/140 continuations. All 116 retries returned text within budget in each run. The comparison checked the exact Tiny transcript, input identity and retry decisions for all 332 inputs. Medium reduced word errors on one ordinary clip and increased them on another. Its only extra command match was a Boston forecast. Small wrote “Hey, my me! Will it rain in Boston tomorrow?” and Medium used a comma after the wake phrase. Removing the punctuated wake phrase in a separate scoring check recovered the same forecast on Small. The table uses the original parser.

Keep Small as the preferred retry model for the Zero 2 W until hardware tests. Medium recovered four more final words, but its median retry cost on paused speech rose by 177 ms and its peak left little memory margin.

The recorded Small run and the Medium run used the same fixtures and retry policy. They ran at different times on the Mac. The differences in median and tail timing are too small to predict a winner on the Pi. RSS is the largest individual child process measurement. The 384 MiB check runs when a stage returns its result. It does not enforce a hard limit while loading, guarantee a fit for longer speech or include parent and system RAM. These measurements apply to Medium as a second pass. Continuous standalone Medium streaming has a different memory and latency profile.

### Build and verify Medium

After the usual setup, use the private Python environment. The build fetches the pinned source revision and installs a separate `moon-phased` runtime alongside `moon-lowmem`. Use a development host with sufficient memory for the stock comparison. The Mac checkout already has both runtimes and the models.

```sh
python scripts/fetch_moon_stream.py --all
python scripts/build_moon_lowmem.py --medium
python scripts/check_moon_phased.py
```

The following runs both staged replays using the existing synthetic fixtures. Keep the profile logs to check individual stage peaks and budget fallbacks. A board test requires the matching Linux ARM64 libraries and runtime.

```sh
python scripts/bench_hybrid.py --retry small >tmp/small-run.log 2>tmp/small-profile.log
python scripts/bench_hybrid.py --retry medium >tmp/medium-run.log 2>tmp/medium-profile.log
python scripts/score_hybrid.py tmp/small-run.log tmp/medium-run.log
```
