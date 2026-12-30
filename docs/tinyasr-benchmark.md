# TinyASR evaluation

## English replay on Apple M4

| Backend | Median | 95th percentile | Word edits | Word error rate |
| --- | ---: | ---: | ---: | ---: |
| TinyASR INT4, beam 4 | 23.6 ms | 33.0 ms | 12 / 215 | 5.58% |
| Moonshine Streaming Medium, phased | 290.3 ms | 358.9 ms | 12 / 215 | 5.58% |

The same 32 generated Priya clips from the [English corpus](../scripts/asr_corpus.py) were used for each decoder. They contain about 72 seconds of audio. The run warms each decoder once, calls the existing recognizer interface on complete 16 kHz utterances, then calculates word edit distance after MyMe text normalization. The reported time covers recognition and its preprocessing in this replay. Live streaming can overlap work with recording, and these values do not measure end-to-end response time. The synthetic corpus does not establish accuracy for accents, real rooms, or other languages. Raspberry Pi and Windows measurements are pending.

Run with MyMe’s private Python interpreter after setup.

```sh
python scripts/bench_tinyasr.py
python scripts/check_quiet.py
```

For the side-by-side comparison, install the optional phased Moonshine Medium runtime on Apple silicon or Linux ARM64 with `MYME_ASR=moon-medium python3.11 engine/prepare.py`, then run `python scripts/bench_tinyasr.py --compare` with the private interpreter. The script reports individual references and hypotheses in JSON.

## Model and runtime

The installed TinyASR model archive is 33,400,935 bytes (31.9 MiB). Its own Silero archive adds 1.85 MiB. The upstream package supports three languages in this pack. MyMe currently requests English on both the desktop and Pi paths. Its turn capture still uses MyMe’s existing input and endpoint logic. See the [upstream model card](https://huggingface.co/TelegramMessenger/TinyASR) for model details and public evaluation datasets.
