# Offline English streaming ASR trial

Use **Moonshine Streaming Tiny** for the next Zero 2 W trial. Run `./Try-Moonshine.command --pi-sim` from the repository root on the configured Mac. The launcher selects the checkout's private engine for this session. The ordinary app still uses the existing offline Moonshine Tiny. For a configured 64-bit Linux worker set `MYME_ASR=moon-tiny`. No model download happens during recognition.

## Measurements

| Replay | WER | Clean | Noisy | Commands /72 | Early stops /140 | Final word /140 | Median / p95 ms | Peak MiB |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| moon | 9.22% | 7.13% | 11.32% | 42 | 7 | 124 | 688 / 1083 | 250.3 |
| futo | 8.06% | 7.29% | 8.84% | 46 | 0 | 130 | 734 / 1625 | 262.8 |
| futo-stream | 7.98% | 7.29% | 8.68% | 47 | 0 | 130 | 858 / 1628 | 263.2 |
| zip-20m | 67.75% | 64.19% | 71.32% | 3 | 20 | 70 | 1006 / 1628 | 160.0 |
| zip-large | 20.08% | 16.90% | 23.26% | 23 | 25 | 80 | 644 / 1059 | 275.1 |
| moon-tiny | 7.29% | 3.88% | 10.70% | 54 | 10 | 119 | 654 / 1059 | 269.7 |
| moon-tiny-live | 7.29% | 3.88% | 10.70% | 54 | 0 | 128 | 694 / 1489 | 261.2 |
| moon-small | 4.88% | 3.26% | 6.51% | 57 | 11 | 124 | 725 / 1067 | 583.3 |
| moon-medium | 4.88% | 4.03% | 5.74% | 59 | 11 | 124 | 684 / 1078 | 971.6 |

- **moon** uses the existing nonstreaming Moonshine Tiny with multiple decodes. **futo** runs Medium INT8 c128r24 on the trimmed utterance. **futo-stream** feeds the same native ExecuTorch tier continuously. Both use FUTO's existing longer pause rules.
- **zip-20m** and **zip-large** use [Icefall](https://github.com/k2-fsa/icefall) streaming transducers through sherpa-onnx. Greedy decoding retains encoder state across chunks and flushes 320 ms of right context. The 20M export lost beginnings of many short commands. Treat that as a failure of this configuration. An FP32 encoder probe and the standard export also lost prefixes on five examples.
- **moon-tiny**, **moon-small** and **moon-medium** use [Moonshine Voice](https://github.com/moonshine-ai/moonshine/blob/main/docs/models/available-models.md) 0.1.6 with the quantized English streaming models and 480 ms partial update interval. The English catalog has no Base Streaming download. [Noa](https://huggingface.co/spaces/aizip/Noa-Demo/blob/main/README.md) had no public weights available for this trial.
- **moon-tiny-live** adds a 1.4 second pause allowance for expandable commands, weather queries and likely misheard trailing prepositions. It leaves short greetings at 480 ms. All ten initial Tiny cutoffs occurred at a 1.2 second gap. The guard was tuned on these fixtures. It costs latency and needs validation with independent speech. A final word match does not imply the entire sentence was correct.

## Tiny first with a Medium retry

A retrospective selection used Medium on blank Tiny transcripts or trimmed audio longer than three seconds. It used Tiny alone on 155/192 clips. Selecting the matching Medium outputs on 37 clips yielded 6.82% WER, 59/72 correct commands and zero false actions. This estimates quality only. It excludes loading, reprocessing and latency, and the threshold needs independent testing. Medium alone exceeded the Pi stage budget, so the launcher keeps this retry disabled.

## Scope

The same 32 prompts in three synthetic voices were replayed clean and at 12 dB SNR with seeded white noise. Command success requires both action and argument. No tested configuration triggered an action on the 120 noncommands. Scoring runs the parser without executing tools. Each pause group contains 28 continuations at 300, 500, 700, 900 or 1200 ms. The streaming paths consume filtered 16 kHz audio in 40 ms blocks. A resumed utterance replays the retained prefix after provisional decoding closes the stream. Only the final transcript goes to the assistant.

One warm pass on Apple M4 per configuration. The virtual arrival clock charges measured serial processing and backlog from the last clean speech sample to final text. Some runs overlapped, so small timing differences are inconclusive. Startup, microphone scheduling, echo cancellation, IPC, language generation and speech playback are excluded. Peak process RSS includes Python, the model and the replay harness. The 384 MiB stage check is applied after measurement. The 512 MiB Zero 2 W must also fit Linux and the rest of MyMe. ARM64 wheels exist, but board compatibility, speed, total RAM and natural microphone accuracy remain unverified. No competitor was measured.

## Reproduce

Use the MyMe Python environment. Install `moonshine-voice==0.1.6` in that environment or in the private `moon-runtime` directory. The Mac trial used the latter with the environment's existing dependencies. Run `python scripts/fetch_moon_stream.py` for Tiny alone. The [FUTO setup](streaming-asr.md) and [replay fixtures](endpoint.md) are prerequisites for the comparison. For Zipformer extract the two [sherpa-onnx release](https://github.com/k2-fsa/sherpa-onnx/releases/tag/asr-models) archives into the private models directory, keeping their directory names.

- `sherpa-onnx-streaming-zipformer-en-20M-2023-02-17-mobile.tar.bz2`
- `sherpa-onnx-streaming-zipformer-en-2023-06-26.tar.bz2`

Run the full suite on a development host with sufficient RAM. On the Pi copy the generated fixtures and run only the Tiny live tier first.

```sh
python scripts/fetch_moon_stream.py --all
python scripts/check_stream_stage.py
for tier in moon futo futo-stream zip-20m zip-large moon-tiny moon-tiny-live moon-small moon-medium
do
  python scripts/bench_endpoint.py adaptive "$tier" > "tmp/$tier.replay.log" || exit 1
  python scripts/score_endpoint.py "tmp/$tier.replay.log"
done
python scripts/score_stream_retry.py tmp/moon-tiny-live.replay.log tmp/moon-medium.replay.log
```
