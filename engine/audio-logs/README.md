# Local microphone diagnostics

The worker checks for an empty `.enabled` file here at the start of each microphone turn. Create it with `touch engine/audio-logs/.enabled` from the project root. Remove it to stop logging new turns, or launch with `MYME_AUDIO_LOGS=0`. The app under `bin/macos` writes to this same folder. Installed copies outside the project do not use this marker.

Each turn has a UTC timestamp, turn ID and random suffix. The following files are 16 kHz mono IEEE float WAVs. At 64 kB per second per track, a long live session can consume over a gigabyte per hour. Files remain until you delete them. The files are unencrypted and can contain nearby voices, quiet windows, lead-in audio and speaker output. Only this README belongs in Git.

| File | Contents |
|---|---|
| `01-captured.wav` | Input samples before echo cancellation, including any buffered lead-in used by this turn |
| `02-after-echo.wav` | Input passed to capture after optional echo cancellation |
| `03-processed.wav` | High-pass filtered samples |
| `04-vad.wav` | Gain-adjusted samples sent to speech detection |
| `clear-NN-input.wav` | Trimmed waveform evaluated by Clear, if invoked |
| `clear-NN-denoised.wav` or `clear-NN-bypassed.wav` | Clear output or unchanged samples when skipped |
| `asr-NN.wav` | Exact input for each decoder pass, including lead-in, retries and flush padding |
| `passes.json` | Per-pass transcripts and final recognition result. A discarded pass can have a null transcript. |

Small streams the first pass before Clear runs. Clear can trigger a second pass. Quiet or cancelled turns may have no decoder input. Detector tracks include overlap reprocessed during quiet-window resets. Staged workers put their own tracks and pass results under `warm-asr`, `recognize` or `moon-retry`. The final result is in the turn's top-level JSON. Nothing is uploaded by the logger.
