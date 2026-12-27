# Local speech recognition on macOS

Moonshine Streaming Small is the macOS default. To try Whistle for one session, run `./Try-Whistle.command` on a Mac with its local weights installed.

Native staged Mac chat keeps Whistle loaded across turns. The microphone supplies 16 kHz mono blocks. A high-pass filter removes low rumble. Silero gets separate level adjustment for speech detection. Whistle uses one bounded gain per phrase, ignoring isolated spikes when estimating the level. Complete release, director and forecast questions can close after 560–620 ms of silence. Commands and incomplete questions get more time.

## Personal vocabulary

On macOS, add up to 16 public names or titles to `~/Library/Application Support/MyMe/private/speech-terms.txt`, one per line, then restart MyMe. Set `MYME_ASR_TERMS` to override the file with newline-separated terms, or set it to an empty string to disable the file. Hints can bias similar-sounding words. Keep sensitive details out of this file because a recognized public search query can go online. Audio recognition runs locally.

Whistle can reuse the active film title in native Mac chat. For short corrections that sound like letters followed by a sequel number, it retries with the title spelled out. If the spelling and number cannot be confirmed, MyMe asks for a repeat.

## Synthetic benchmark on this Mac

| Recognizer | Word errors / 258 | Word error rate | Exact clips / 40 | Median decode | 95th percentile |
| --- | ---: | ---: | ---: | ---: | ---: |
| Whistle, English | 22 | 8.53% | 27 | 10.5 ms | 23.9 ms |
| Whistle, tuned without personal terms | 16 | 6.20% | 29 | 10.8 ms | 15.4 ms |
| Moonshine Streaming Small | 12 | 4.65% | 31 | 160.4 ms | 262.3 ms |

Run `python scripts/compare_whistle.py` with the MyMe virtual environment. Each recognizer gets the same 40 Kokoro clips across four voices. Timings cover warm, complete-clip transcription. Moonshine can process speech while you talk, so this comparison overstates the difference in live response time. Results vary with generated audio and do not predict accuracy in a particular room or accent.

Run `python scripts/check_live_lookups.py bin/macos/MyMe.app/Contents/MacOS/myme-engine --native` for an offline conversation replay with simulated microphone and speaker. Add `--asr moon-small` to compare. The final Whistle run with the local “Dune 3” hint routed all ten turns correctly. Earlier runs missed the title or its spelled correction. This replay measures routing with personalization and is separate from the benchmark.

## Adaptive noise reduction

Setup downloads the pinned [Clear Studio ONNX weights](https://huggingface.co/desert-ant-labs/clear/tree/6b562fe4204c69680ccbcae54cf714bfaf47ee99) and checks SHA-256. See the [Desert Ant license](https://license.desertant.com/) and [third-party notices](https://huggingface.co/desert-ant-labs/clear/blob/main/THIRD_PARTY_NOTICES.md) before distribution.

Whistle uses Clear automatically for noisy utterances. The echo canceller and speech detector stay on the microphone path. Denoising runs on the captured phrase in memory, before recognition, so it does not block the microphone callback. The model uses 48 kHz spectral features and a two-frame lookahead. The worker returns to 16 kHz and mixes 8–32% of the enhanced signal according to the estimated speech level. Clear's podcast loudness mastering is omitted. Whistle still normalizes the final phrase. If Clear fails or is missing the original signal remains usable.

Set `MYME_CLEAR=0` to bypass, or `MYME_CLEAR=1` to process every eligible phrase. Pi simulation bypasses automatic processing. A noisy turn checks the original transcript too. Disagreement on sensitive requests or digits triggers a repeat. Do not assume noise suppression separates overlapping speakers.

Run `python scripts/check_clear.py` with MyMe's private interpreter. In a 36-clip synthetic replay with two voices, hum and white noise at 5, 10 and 15 dB SNR, both configurations matched 32 transcripts exactly. Median noise reduction over the leading quiet margin was 3.3 dB. Warm enhancement alone took a median 23.4 ms and a 95th percentile of 43.9 ms. This excludes both recognition passes, detection, reply generation and playback.
