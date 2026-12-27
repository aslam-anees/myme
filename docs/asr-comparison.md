# MyMe English recognition comparison

The release gate requires better recognition without slower responses or a memory regression beyond the Pi stage limit. Keep the current default unless the candidate clears that gate.

## Measurements

| Candidate | WER | Exact /192 | Actions /72 | Clean / noisy WER | p50 / p95 ms | Peak MiB |
|---|---:|---:|---:|---:|---:|---:|
| Moonshine Tiny | 9.38% | 135 | 42 | 6.98 / 11.78% | 38.77 / 85.05 | 245.4 |
| Moonshine hybrid | 9.38% | 135 | 42 | 6.98 / 11.78% | 38.72 / 84.76 | 244.6 |
| FUTO Small raw | 14.57% | 98 | 36 | 14.26 / 14.88% | 36.71 / 42.66 | 248.8 |
| FUTO Small corrected | 12.87% | 111 | 39 | 12.09 / 13.64% | 42.43 / 49.82 | 274.5 |
| FUTO Medium raw | 10.39% | 116 | 41 | 9.15 / 11.63% | 71.08 / 74.38 | 387.0 |
| FUTO Medium corrected | 9.22% | 124 | 43 | 8.68 / 9.77% | 75.25 / 90.24 | 409.4 |

**Decision** — Keep Moonshine Tiny. The hybrid changed zero transcripts. All six configurations produced zero false actions on 120 noncommands. Moonshine and hybrid each got the first name right on only 6 of 24 name trials. Medium corrected improved noisy WER and got 19 of 36 noisy actions right versus Moonshine’s 16. It lost two clean actions, exceeded memory and nearly doubled median decode time. The small overall WER difference alone is inconclusive.

## Method and limits

- Ran each recognizer in a fresh process on an Apple M4, one model at a time, with three inference threads. Compared whole-process peak RSS including capture and Silero with MyMe’s 384 MiB stage budget. The harness records overages after completion. It does not throttle the M4 to Cortex-A53 speed, impose a Linux memory limit or measure the whole 512 MiB device.
- Generated 32 English prompts with macOS Samantha, Aman and Daniel. Replayed each clean and with deterministic white noise at 12 dB relative to the RMS of the padded clip. These 192 trials share 32 source sentences. They cannot establish performance on a particular accent, microphone, echo path or real room.
- Used the current 16 kHz capture filter, gain and live Silero endpoint. Each recognizer received the same endpointed waveform. Measured three warm decodes per input after a warmup, then took p50 and p95 across per-input median times. Times exclude capture, endpoint silence, startup, generation, synthesis and playback. First-audio timing on a physical Pi remains unverified.
- Scored case and punctuation normalized text with limited number normalization. Word error rate uses total word edits divided by total reference words, including empty recognitions. Commands require exact agreement with the reference action and argument from MyMe’s router. No actions were executed. The other 120 trials include 48 negative examples, 48 casual turns and 24 name examples.
- Hybrid reuses Moonshine’s existing padded and rate-adjusted guesses with fixed command grammar and four supplied names. This is transcript selection, not acoustic beam search. The prior [Femto](../TEST_| Candidate | WER | Exact /192 | Actions /72 | Clean / noisy WER | p50 / p95 ms | Peak MiB |
|---|---:|---:|---:|---:|---:|---:|
| Moonshine Tiny | 9.38% | 135 | 42 | 6.98 / 11.78% | 38.77 / 85.05 | 245.4 |
| Moonshine hybrid | 9.38% | 135 | 42 | 6.98 / 11.78% | 38.72 / 84.76 | 244.6 |
| FUTO Small raw | 14.57% | 98 | 36 | 14.26 / 14.88% | 36.71 / 42.66 | 248.8 |
| FUTO Small corrected | 12.87% | 111 | 39 | 12.09 / 13.64% | 42.43 / 49.82 | 274.5 |
| FUTO Medium raw | 10.39% | 116 | 41 | 9.15 / 11.63% | 71.08 / 74.38 | 387.0 |
| FUTO Medium corrected | 9.22% | 124 | 43 | 8.68 / 9.77% | 75.25 / 90.24 | 409.4 |

**Decision** — Keep Moonshine Tiny. The hybrid changed zero transcripts. All six configurations produced zero false actions on 120 noncommands. Moonshine and hybrid each got the first name right on only 6 of 24 name trials. Medium corrected improved noisy WER and got 19 of 36 noisy actions right versus Moonshine’s 16. It lost two clean actions, exceeded memory and nearly doubled median decode time. The small overall WER difference alone is inconclusive..md) PyTorch process already exceeded the stage budget, so no second acoustic model was loaded.
- [FUTO Small](https://huggingface.co/futo-org/asr4all-s/tree/main) and [Medium](https://huggingface.co/futo-org/asr4all-m) used the ONNX stream_c32r8 graph on completed utterances. Raw uses greedy CTC. Corrected adds the supplied c16 punctuation, capitalization and error correction model. Streaming during capture and the separate ExecuTorch INT8 export may behave differently.

## Reproduce

Use the MyMe Python environment from the repository root. Run fixture generation on macOS. The NPZ contains only synthetic audio and can be copied to the Pi. Fetch public weights on a connected development machine and copy the two asr4all model directories into the offline model store for a board run.

```sh
python scripts/asr_fixtures.py voices.npz
python scripts/fetch_asr4all.py
for model in moon hybrid s sp m mp
do
  python scripts/asr_compare.py "$model" voices.npz 3 > "$model.log" || exit 1
done
python scripts/asr_scores.py moon.log hybrid.log s.log sp.log m.log mp.log
```

The score files contain synthetic transcripts and timing measurements. For a 512 MiB board, start with moon, hybrid, s and sp. Measure total board memory before attempting the larger models.

See the [native ExecuTorch INT8 streaming comparison](streaming-asr.md) for the follow-up measurements.
