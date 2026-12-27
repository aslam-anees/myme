# Private processor

The Rust process owns the AES-256-GCM vault and the conversation. It starts one Python runtime over inherited standard input and output. The display starts the sibling `myme-engine` executable. Headless ARM builds run that executable directly. The desktop Type-C simulator enables local history for 60 seconds. Headless UART builds reject archive browsing. The local Pi console launches a separate process with `--local-options` for [Options](../docs/guide.md#options). The Rust launcher disables file-based audio diagnostics. Nearby and enrollment audio stay out of diagnostics.

## Local preferences

The encrypted SQLite archive stores the selected IANA time zone, speaker embeddings and editable names. The optional 16 kHz CAM++ extractor runs locally through sherpa-onnx. Stable speaker IDs link turns to profiles. The sparse recall index uses keyed tokens for words and speaker IDs. Options searches decrypted text locally in timestamp order and returns up to 40 matches per page. A rare substring can require scanning the entire archive. Voice identification compares separated utterances and cannot isolate simultaneous speech.

## Voice loop

All three inference targets use the same SHA-256 pinned files in `prepare.py`. The ESP32-S3 has no inference runtime. Windows and macOS load each language model on first use and keep it resident. Headless Linux runs one active inference stage at a time. Live chat loads recognition during capture. The Qwen3.5 GGUF stays resident while Kitten streams audio.

- Moonshine Streaming Medium processes microphone blocks locally on Apple Silicon and Pi 5. See [setup and ambient memory](../docs/guide.md#local-ambient-memory).
- [Moonshine Tiny English and Silero VAD](https://github.com/k2-fsa/sherpa-onnx/releases/tag/asr-models) run through sherpa-onnx. The microphone delivers 16 kHz mono in 40 ms blocks. Silence detection uses adaptive live pauses and 800 ms in single-turn mode, preserving up to 300 ms on each side of speech for recognition. Capture stops after seven seconds without speech and has a 24 second hard limit. A dropped block prompts a retry. A continuous 65 Hz high-pass filter reduces low rumble. The detector estimates level from each block while ignoring isolated peaks. Recognition uses a single bounded gain across the phrase. A two-way tie between repeated transcripts returns an unclear result. Short turns prefer matching decodes and can recover a lone usable transcript or a word-level near match. On disputed short speech, two speed-adjusted decodes must agree with an original hypothesis to recover it. Otherwise MyMe requests a repeat.
- The staged `myme` conversation model uses [Peymandc Qwen3.5 0.8B Uncensored V2 GGUF](https://huggingface.co/Peymandc/Qwen3.5-0.8B-Uncensored-Peymandc-V2-GGUF), pinned to the `Q4_K_M` INT4 file (SHA-256 checked during setup). `llama-cpp-python` runs it locally with a 2048 token context and a 100 token reply limit. Setup installs the inference runtime and downloads the model into private storage. MyMe's name, creator and perspective are application settings in `profile_myme.py`. The runtime handles identity questions locally, clarifies simple requests for greeting suggestions and checks the opening for name placeholders before speech. The checkpoint was not retrained. There is no added topic blocklist. Model refusals and factual errors remain possible.
- [Kitten TTS 2 Mini](https://huggingface.co/KittenML/kitten-tts-2-mini) runs the 47.5 MB INT4 ONNX graph on CPU at 24 kHz with ONNX Runtime. Setup pins the graph, vocabulary and voice packs by SHA-256. No PyTorch or Transformers is needed. MyMe uses Misaki and eSpeak for English phonemes. Priya uses the Hindi voice style with English phonemes. Serena, Grace and Danny use English styles. Silent voice selection saves a name in `private/voice.txt`. Set `MYME_VOICE` to override it on startup.

Fixed social greetings use locally rendered Kitten clips in `greetings.npz`. Rebuild them with `python scripts/build_greetings.py` from an installed voice environment. The archive contains only fixed replies for the available voices. Missing clips fall back to normal synthesis. User content is never added to the archive.

Live chat reuses one input stream and [adaptive endpoint detection](../docs/endpoint.md). The microphone stays open through generation and playback. WebRTC AEC3 aligns the microphone and render clocks, removes speaker echo and suppresses noise. Silero and an adaptive energy threshold confirm sustained speech. A fresh turn ID after playback preserves journal history. Quiet windows are retried without adding messages or synthesizing an error.

The synthesis queue holds two buffers. Live playback accepts two more so adjacent chunks can share a 20 ms output block. It waits for the final speaker timestamp before committing each phrase. Kitten uses fixed gain with soft peak limiting and trims excess trailing silence at internal word splits. A button press cancels playback in 20 ms blocks. Only delivered phrases enter conversation context. Idle speech goes to an encrypted local transcript index. Voice turns use separate capture. Ambient audio never enters the action router or audio diagnostics. Talk is a one-turn voice session. Source playback and lookup cues require live voice. Alerts are visual only.

**Live Debug** is a desktop-only, opt-in session. Events pass over inherited pipes and the app creates no log file. The window shows timestamped raw transcripts and replies labeled by model or local source. Resource usage and turn timings appear in the header. It never fetches old chat. An answer can still mention earlier information. Close the window before sharing your screen. The separate Type-C mic check bypasses chat, model generation and transcript logging. Headless builds ignore debugging, voice preview and mic check commands.

## Private storage

The current vault is `private/vault.v1` below the MyMe application-data directory. macOS uses Keychain and Windows uses Credential Manager. If secure storage fails, the app switches to session-only memory and reports it. The previous character vault and keys are untouched. They are not automatically imported. Set `MYME_SESSION_ONLY=1` for tests. Changing `MYME_DATA_DIR` changes the parent of the private directory. `MYME_HOME` points to a folder containing `engine/worker.py` and `MYME_PYTHON` can override the interpreter.

On a fresh Pi installation the launcher creates a local owner-only device key alongside the vault unless an external key or session mode is configured. When running the Linux binary directly, provide `MYME_KEY_FILE` pointing to a separately provisioned 32-byte secret with owner-only permissions. Without one the Pi runs session-only. Keep the key off the same removable storage in a production design. Never put a key or vault in Git. Hardware-backed key provisioning remains open work. The UART display link uses a separately paired key.

The macOS worker uses a network denial profile. On Linux the Python worker requires libseccomp2 and restricts new sockets to AF_UNIX before starting model threads. Windows needs external isolation for equivalent OS enforcement. The desktop app and its helper still share an OS account. Neither that account nor compromised dependencies are sandboxed from every local resource. Voice searches pass a type and screened query to a short-lived helper with a cleared environment. Rust accepts one search per eligible turn and cancels superseded helpers. The desktop can request one image using only a tag from the current result. Incoming evidence has size and type limits. Qwen selects a source sentence and cannot authorize actions from it. Manual BBC refresh is independent.

The offline English topic index in `public_topics.gz` uses titles from [Wikipedia Vital articles](https://en.wikipedia.org/wiki/Wikipedia:Vital_articles/Level/4) and [Wikimedia aggregate top pageviews](https://wikimedia.org/api/rest_v1/) sampled in 2025 and 2026. Entries starting with an exclamation mark exclude ambiguous given names from the ordinary word list. They come from the macOS propernames dictionary. No runtime vocabulary download is needed. Setup is a separate trusted installation step.

## Board transport

The paired UART gateway authenticates device controls and sends only display
state. See [local conversation and connection](../docs/local-context.md) for
provisioning, build steps, timeouts and verification. Raw transcripts and
camera frames never cross the display link.

## Local vision

The camera thread publishes a 144 × 108 RGB desktop preview and keeps a single current observation frame. Voice questions reject frames over 1.5 seconds old. Mirage produces structured detections. Qwen can select an evidence sentence by number. Image observations and external headlines bypass the action planner and are journaled separately from conversation context.

The local capital lookup uses [GeoNames](https://www.geonames.org/) data via geonamescache when internet access is off. This is an offline snapshot, and country records may list a single capital where several exist. See the [GeoNames attribution and licensing information](https://www.geonames.org/export/).

## Spoken replies and search

Qwen is prompted to answer directly with natural punctuation, varied short sentences and conversational warmth. The Mini ONNX model uses punctuation for pauses and intonation. Expression tags and the expressive decoding presets described for the larger KittenTTS 2 model are not supported by Mini.

Explicit requests such as “Just search internet and tell me when was Tune3 released” are screened after removing the request wrapper. If a search is unavailable or cannot be sent safely, MyMe can answer locally from Qwen’s knowledge. When a release date cannot be verified, it reports that limitation. Local answers may be inaccurate, especially for current events.
