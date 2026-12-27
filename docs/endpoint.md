# Live endpoint benchmark

Adaptive is the live default. Silero produces a candidate after 480 ms of silence. Moonshine decodes it locally. Short fragments and requests that might take arguments get more time, up to 1.4 seconds for incomplete phrases. A brief energy guard covers speech onset before Silero confirms it. When speech resumes, the next recognition covers both segments and the intervening pause. Only the final result reaches routing and storage. A staged turn reuses one recognizer process.

| Live mode | Early stops /140 | Median / p95 speech end to text | WER | Commands /72 | Peak RSS |
|---|---:|---:|---:|---:|---:|
| Fixed 560 ms | 84 | 702 / 940 ms | 9.38% | 42 | 248.6 MiB |
| Adaptive | 7 | 684 / 1083 ms | 9.22% | 42 | 250.2 MiB |
| Patient | 0 | 1480 / 1716 ms | 9.22% | 42 | 250.8 MiB |

| Pause | Fixed early stops | Adaptive early stops | Patient early stops |
|---|---:|---:|---:|
| 300 ms | 0 | 0 | 0 |
| 500 ms | 0 | 0 | 0 |
| 700 ms | 28 | 0 | 0 |
| 900 ms | 28 | 0 | 0 |
| 1200 ms | 28 | 7 | 0 |

Each gap used 14 paired sentences spoken by two synthetic voices. Ten stems were unfinished and four sounded complete. All seven adaptive early stops involved complete-sounding stems. An early stop means capture stopped before the continuation finished. Retaining audio does not guarantee a correct transcript. At 1200 ms, the final word matched on 18/28 adaptive trials and 25/28 patient trials. The benchmark informed tuning and needs independent validation on natural speech.

Timing and WER use the [192 ordinary clips](asr-comparison.md) with three voices, clean and noisy. One warm replay per input and mode, 40 ms virtual arrivals with measured processing charged to a serial worker. Timing starts at the last clean sample above 0.002 and ends when text is available. The modest median and WER differences may vary. No false actions occurred on the 120 noncommands. Longer waits on ambiguous input increase p95. ASR timing after capture excludes provisional recognition work.

Measurements used Apple M4, Moonshine Tiny with three threads, Silero and the 384 MiB Pi stage check. They exclude process startup, interprocess communication, echo cancellation, speech generation, the OS and other board services. Actual Zero 2 W timing and total 512 MiB fit remain unverified.

FUTO reports a Whisper-normalized 7.62% macro average across eight datasets at commit 256 and 64 frames of lookahead with correction. Our [streaming benchmark](streaming-asr.md) uses shorter windows and a different corpus and scoring normalization. See [upstream operating points](https://huggingface.co/futo-org/asr4all-m).

## Replay

Use the MyMe Python environment from the repository root on macOS.

```sh
python scripts/asr_fixtures.py tmp/voices.npz
python scripts/pause_fixtures.py
for mode in fixed adaptive patient
do
  python scripts/bench_endpoint.py "$mode" > "tmp/$mode.endpoint.log" || exit 1
done
python scripts/score_endpoint.py tmp/{fixed,adaptive,patient}.endpoint.log
```

Set MYME_ENDPOINT=patient before launching for a longer wait on every live turn. MYME_ENDPOINT=fixed restores the earlier threshold. Single-turn capture still uses 800 ms. The 24-second total capture limit still applies.

## FUTO Medium c128r24 trial

Close the running app and start `./Try-FUTO.command` on the development Mac. Add `--pi-sim` for staged inference. Live Debug shows FUTO in the header. A normal app launch selects Moonshine. The trial uses the [native bridge and local ExecuTorch files](streaming-asr.md) built with `scripts/build_asr_et.py`. The launcher requires the installed model and the ExecuTorch shared libraries on this Mac.

The trial gives short fragments, common commands and ambiguous endings up to 1.4 seconds to continue. It handles cases where recognition turns a trailing preposition into a homophone and adds a full stop. It decodes each provisional segment locally, then recomputes the full phrase if speech resumes.

| c128r24 | Early stops | Median / p95 speech end to text | WER | Commands | Peak RSS |
|---|---:|---:|---:|---:|---:|
| Original adaptive | 15/140 | 692 / 1059 ms | 8.06% | 46/72 | 265.3 MiB |
| Revised adaptive | 0/140 | 724 / 1625 ms | 8.06% | 46/72 | 262.0 MiB |

The final word matched on 26 of 28 trials at each gap. These are synthetic tuning cases on M4. A longer wait costs latency on short requests and cannot guarantee every natural pause. The Pi stage budget is 384 MiB. Board latency and total memory remain unmeasured.

```sh
python scripts/bench_endpoint.py adaptive futo > tmp/futo-live.log
python scripts/score_endpoint.py tmp/futo-live.log
```
