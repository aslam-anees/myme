# MyMe model comparison

MyMe now uses Haidass Chat 2.0 146M BF16 for all generated replies and evidence selection. The comparisons below document earlier experiments. The retired model profiles are no longer runtime options.

## Apple Silicon measurements

Each profile ran in a fresh process on the same six factual questions and four conversation prompts. Times include the first load, prompt processing and MyMe's opening checks. They exclude recognition, voice synthesis, playback and simulated delays. These are medians over ten different prompts, not a general accuracy benchmark.

| Profile | First text | Complete text | Process peak | Fact pattern matches |
| --- | ---: | ---: | ---: | ---: |
| SmolLM2 135M Q4_K_M | 74 ms | 83 ms | 216 MiB | 3/6 |
| Haidass Chat 2.0 146M BF16 | 179 ms | 282 ms | 330 MiB | 2/6 |
| Automatic desktop routing | 107 ms | 171 ms | 510 MiB | 4/6 |

The patterns check for expected words and numbers. They can overstate correctness. Haidass mentioned carbon dioxide but added incorrect details about photosynthesis. It also said Mumbai was India's capital. SmolLM2 correctly answered New Delhi but said plants absorb oxygen during photosynthesis. Both missed the spider leg question. The automatic profile handled the decimal comparison with local code.

On casual conversation, Haidass acknowledged the speaker catching a bus and suggested using a fan for wet shoes. SmolLM2 treated the bus comment as a writing exercise and suggested adding liquid to wet shoes. This qualitative difference drove the conversation choice.

Desktop auto mode can retain both models. The Pi profile now pauses Haidass and unmaps its weights during first-phrase synthesis. A two-run Mac simulation sampled up to 230 MiB for ASR, 222 MiB for SmolLM2, 318 MiB for Haidass and 345 MiB for speech synthesis on the France prompt. These individual process readings exclude the parent, OS and other services. They do not prove 512 MiB board fit or board latency.

## Reproduce

Use the private Python environment from the checkout after Setup. The last command needs psutil. No microphone, private history or internet access is used by the benchmarks.

```sh
python scripts/compare_chat.py smol
python scripts/compare_chat.py haidass
python scripts/compare_chat.py auto
python scripts/pi_budget.py --runs 2
```

The [published Haidass-chat GGUF](https://huggingface.co/mradermacher/Haidass-chat-GGUF/tree/c6cd9b5fabcf24a013959d9128da2cb2cbe34776) identifies umeiko/Haidass-chat as its source. It uses Qwen3 and a different vocabulary from DALab's 2.0 checkpoint. This comparison cannot isolate the effect of quantization. Neither GGUF is required for Setup. To reproduce with those files already in private/models, pass `haidass.gguf` (Q4_K_M) or `haidass-q8.gguf` (Q8_0) to compare_chat.py.

With llama-cpp-python 0.3.16 on the Mac CPU, all 64,000 next-token scores were non-finite for each of the ten prompts on both published GGUFs. Neither produced a usable answer in this runtime. A follow-up test isolated the failure to F16 key storage. Changing only the key cache to F32 restored finite scores. F32 values alone did not. The dequantized tensor checks were finite. This is consistent with key overflow, although we did not isolate the first failing layer. The benchmark now defaults to F32 keys. Add `--f16-keys` to reproduce the failure. Q8 then answered Paris correctly but named Kerala as India’s capital and echoed several questions. It remains a diagnostic option.

## End of speech to first useful response

Apple Silicon, staged Haidass forced, 14 prompt tokens/s and 10 generated tokens/s simulated, 560 ms live endpoint. Three repeats per case using the same synthetic input waveforms before and after. The clock starts at the last input sample above 0.002 and stops when the first output buffer reaches the silent sink plus its leading quiet samples. Timer timing ends at the action event. No filler or readiness sound counts. This excludes hardware DAC latency. ASR and Kokoro run at host speed. The old 2.66 s check started after recognition, so its timing is not comparable.

| Synthetic input | Before median | After median | After max |
| --- | ---: | ---: | ---: |
| Hello | 936 ms | 647 ms | 650 ms |
| Who made you? | 3 recognition failures | 736 ms | 745 ms |
| Five-minute timer (action only) | 944 ms | 677 ms | 679 ms |
| Capital of France | 3349 ms | 3054 ms | 3065 ms |
| Nervous about first day at work | 6467 ms | 3582 ms | 3600 ms |

Haidass generated the same full three-sentence response on a separate full playback-sink run. ASR omitted the initial “I” on the work example in both versions. All five clips were recognized after the change, four verbatim. Five generated prompts cannot establish real-world accuracy or listener preference. Live speech, room noise and raw speaker quality still need hardware evaluation.

For the work prompt, about 670 ms went to endpointing and ASR, 2.02 s to the first validated phrase, and 0.90 s to synthesized audio. Simulated generation alone exceeds the remaining budget. The revised path starts ASR loading while capturing and releases the Haidass weight mapping during speech. Peak sampled sum of Python process RSS reached 463 MiB on this Mac, down from 719 MiB in an intermediate version that relied on OS page eviction. Shared pages can count twice. This excludes the OS, Rust engine and physical audio devices. A 384 MiB per-stage check cannot guarantee fit on a 512 MiB Pi.

### Reproduce on the board

Run in the installed private Python environment with psutil available. Use the same fixture directory to compare builds. These are generated spoken prompts only. No internet requests or device actions are executed. The Pi command runs without simulated pacing. Use `--full` for complete synthesis through a silent sink.

```sh
MYME_PI_SIM=0 python scripts/bench_turn.py --runs 3 --fixtures /tmp/myme-synthetic
MYME_PI_SIM=1 python scripts/bench_turn.py --runs 3 --fixtures /tmp/myme-synthetic
```

### Action routing

The [SmolLM2 135M xLAM tool model](https://huggingface.co/Chloemp/smollm2-135m-xlam-fullft/tree/1a84fb52e94e9929fac8d80fef3849d3960abea2) took about 1.08–1.58 s per generation on the Mac with four CPU threads. It produced multiple calls on every prompt, including a negation and an ambiguous follow-up. It scored 0/10 for the required single action with correct argument or empty list. The revised rule router scored 10/10 on the same narrow set, including newly supported rain forecasts and explicit web searches. These examples overlap router development and are not a held-out generalization test. See `scripts/probe_tool_model.py` in the source tree. The probe requires torch, transformers and the local checkpoint under private/models/smollm2-xlam. No model output is executed. The runtime uses the deterministic router and retains confirmation before internet access.
