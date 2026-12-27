# FUTO Medium INT8 streaming vs Moonshine Tiny

## Decision

Keep Moonshine Tiny. Neither streaming tier improved overall word error and median latency together. No candidate triggered an action on the 120 noncommands.

| Model | WER | Exact /192 | Commands /72 | Peak MiB | Residual p50 / p95 ms | Speech end to text p50 / p95 ms |
|---|---:|---:|---:|---:|---:|---:|
| Moonshine Tiny | 9.38% | 135 | 42 | 247.5 | 36.9 / 81.5 | 699.6 / 939.0 |
| Medium c16r4 | 10.31% | 119 | 38 | 245.0 | 38.0 / 52.8 | 697.4 / 931.7 |
| Medium c32r8 | 9.46% | 126 | 44 | 251.5 | 49.5 / 67.7 | 708.0 / 947.0 |

| Model | Clean WER | Noisy WER | Median total decoder work | Offline control median | Offline WER |
|---|---:|---:|---:|---:|---:|
| Moonshine Tiny | 6.98% | 11.78% | 36.9 ms | 36.9 ms | 9.38% |
| Medium c16r4 | 9.30% | 11.32% | 80.7 ms | 76.1 ms | 10.39% |
| Medium c32r8 | 8.06% | 10.85% | 65.1 ms | 62.5 ms | 9.15% |

The previous Medium ONNX run with correction peaked at 409.4 MiB. Both native INT8 tiers fit the stage threshold. Streaming hides part of the work, but performs more than Moonshine overall. Small differences on this repeated synthetic corpus do not establish general superiority. End-to-text medians are calculated per clip before aggregation. They need not equal the sum of the two medians.

## What was measured

- Same [192 synthetic English inputs](asr-comparison.md) as the prior comparison. Three warm trials per input, p50 and p95 over per-input medians. Command accuracy requires the action and its argument to match. The router never executes actions in the benchmark.
- Ran on Apple M4 with three inference threads and one isolated process per configuration. Applied MyMe’s Pi Zero 2 W simulation threshold of 384 MiB to peak process RSS. The check reports overages after the run. It does not cap the Mac CPU or emulate the board. The 512 MiB physical board must also run Linux, audio, the journal and other services.
- Used the [FUTO Medium XNNPACK INT8 export](https://huggingface.co/futo-org/asr4all-m/tree/main/executorch/xnnpack_int8) with ExecuTorch 1.5, one acoustic tier and its matching punctuation, capitalization and correction methods. The benchmark maps the program and calls native kernels through C++. The pinned FUTO Python decoder manages streaming and text. A NumPy adapter supplies tensors without loading PyTorch. The native adapter matched the upstream ExecuTorch runner on ten clean clips per tier (indices 1, 7, 15, 22, 28, 36, 46, 63, 73, 88).
- The streaming process receives continuous high-pass filtered 40 ms blocks before endpoint detection finishes. It cannot use the future whole-phrase gain. Moonshine and the offline FUTO control use MyMe’s completed, trimmed, gain-adjusted segment. This compares deployable input paths. Their audio boundaries can differ.
- A virtual clock delivers a block every 40 ms. Each actual decoder call occupies one serial worker until it completes. Residual latency includes any backlog at the final block, capture finalization, flushing and correction. Offline FUTO runs once per input as a control. Total decoder work includes time spent while the user is speaking. Startup and first-use loading are excluded from warm timings.
- The speech-end estimate uses the last clean sample above 0.002. The median gap to the Silero endpoint was 655 ms with MyMe’s 560 ms live silence setting. Speech-end to text adds that gap per input to the residual. This replay excludes capture scheduling, concurrent echo cancellation, model generation, synthesis and speaker latency. It is not a live microphone or first-audio measurement.
- [FUTO’s published benchmark](https://huggingface.co/futo-org/asr4all-m) reports 1.2× real time for Medium c16r4 acoustic decoding on a Pi 4 with one thread. That is a different board. Sustained throughput on the Zero 2 W remains unknown.

## Reproduce on the development Mac

From the MyMe directory, point ET at the installed ExecuTorch 1.5 package with shared libraries, next to the torch package containing build headers. Use the MyMe private Python interpreter. Setup fetches pinned public files and checks SHA-256. The benchmark itself runs offline.

```sh
ET="$HOME/Library/Application Support/MyMe/venv/lib/python3.11/site-packages/executorch"
PY="$HOME/Library/Application Support/MyMe/private/venv/bin/python"
"$PY" scripts/build_asr_et.py "$ET"
"$PY" scripts/asr_fixtures.py tmp/voices.npz
for model in stream_c16r4 moon stream_c32r8
do
  "$PY" scripts/stream_bench.py "$model" tmp/voices.npz 3 > "tmp/$model.streaming.log" || exit 1
done
"$PY" scripts/stream_scores.py tmp/*.streaming.log
```

For physical validation, transfer the synthetic fixture, model and pinned decoder offline. Rebuild the bridge for Linux ARM64 with matching ExecuTorch, XNNPACK and threadpool libraries. The Linux build path is unverified. Measure whole-device peak memory and concurrent audio deadlines before selecting a production tier.

## Longer context with adaptive endpointing

The follow-up feeds each recognizer the same kind of provisional audio segment from MyMe’s adaptive endpoint. When the user resumes, capture merges the segments before asking the recognizer again. Each FUTO decode runs the chosen ExecuTorch tier on the available audio, padding missing context at the end. There is no speculative inference during speech or delay to collect the rest of a full model window. The recognizer’s text can change the adaptive silence deadline.

FUTO’s 7.62% published macro WER uses 256 frames per commit and 64 frames of right context. The shipped INT8 bundle reaches 32 frames of right context at c256r32. The other tiers use 8, 16 and 24 frames. These settings and the synthetic replay corpus differ from the [published evaluation](https://huggingface.co/futo-org/asr4all-m).

| Recognizer | WER | Noisy WER | Exact /192 | Commands /72 | Early stops /140 | Median / p95 speech end to text | Peak RSS |
|---|---:|---:|---:|---:|---:|---:|---:|
| Moonshine Tiny | 9.22% | 11.32% | 135 | 42 | 7 | 687 / 1083 ms | 250.4 MiB |
| FUTO c32r8 | 9.07% | 9.46% | 126 | 44 | 14 | 686 / 1061 ms | 254.0 MiB |
| FUTO c64r16 | 8.68% | 9.77% | 129 | 46 | 15 | 702 / 1059 ms | 248.2 MiB |
| FUTO c128r24 | 8.06% | 8.84% | 130 | 46 | 15 | 692 / 1059 ms | 265.3 MiB |
| FUTO c256r32 | 7.67% | 8.53% | 131 | 47 | 12 | 735 / 1059 ms | 369.2 MiB |

Keep Moonshine as the default. Longer FUTO tiers made fewer word edits and routed more commands correctly, with fewer fully exact sentences than Moonshine. The 24-frame tier was closest to Moonshine’s median latency among the longer tiers. It stopped early on twice as many pause trials, including seven incomplete stems. Moonshine preserved all incomplete stems. The longest tier left roughly 15 MiB of the stage budget and added 47 ms at the median. The results measure tier changes, which increase both right context and commit size. They do not isolate right context alone.

Each run starts a fresh process and uses three inference threads. The 192 ordinary clips measure word error rate, exact command routing with arguments, and time from the last clean speech sample to final text. The 140 pause trials use five gaps from 300 to 1,200 ms and count early stops. One warm replay per input. Peak process RSS is compared with MyMe’s 384 MiB stage budget. Timings are from an Apple M4 with virtual 40 ms microphone arrivals. They exclude startup, IPC, AEC, generation and playback. The memory check is a budget comparison and board speed and total memory remain unmeasured.

After preparing the fixtures and native bridge from the earlier benchmarks, run:

```sh
for tier in moon stream_c256r32 stream_c64r16 stream_c128r24 stream_c32r8
do
  "$PY" scripts/bench_endpoint.py adaptive "$tier" > "tmp/$tier.long-context.log" || exit 1
done
"$PY" scripts/score_endpoint.py tmp/*.long-context.log
```
