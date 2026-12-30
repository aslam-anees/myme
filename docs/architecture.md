# MyMe architecture

## Runtime architecture

```mermaid
flowchart LR
    subgraph S[Simulator on one desktop account]
      UI[Round MyMe UI\nbutton and scroll simulation]
      DISP[myme display process\nRust · presentation · local preview]
      CORE[myme-engine process\nRust · encrypted journal · turn IDs]
      PY[Private Python voice runtime]
      UI --> DISP
      DISP <-->|Narrow JSON pipe\nturn events and display actions| CORE
      CORE <-->|Inherited stdin/stdout\nlocal voice protocol| PY
    end

    subgraph P[Private voice boundary]
      MIC[Microphone]
      LEAD[Ambient transcription\nSilero VAD · endpointing]
      AEC[WebRTC AEC3\nactual speaker reference]
      ASR[TinyASR INT4 · English]
      WORDS[Encrypted vocabulary] --> ASR
      CAM[Explicit camera session] --> MIR[Local Mirage] -->|Object descriptions| CHAT
      ROUTE[Needle 3 · validated actions\nidentity · arithmetic · routing]
      CHAT[Qwen3.5 0.8B Q4_K_M\nconversation]
      TTS[Kitten TTS 2 Mini INT4\nstreamed phrase audio]
      SPK[Speaker]
      VAULT[(AES-256-GCM\nencrypted local journal)]
      MIC --> AEC --> LEAD --> ASR
      SPK -. playback reference .-> AEC
      ASR -->|voice only| ROUTE
      ASR -->|idle speech| INDEX[(Encrypted transcript index)]
      INDEX -->|Qwen3 embedding retrieval| CHAT
      ROUTE -->|conversation and evidence selection| CHAT
      ROUTE -->|local action or answer| TTS
      CHAT --> TTS
      TTS --> SPK
      ROUTE --> VAULT
      ASR -->|recognized turn| VAULT
      CHAT -->|delivered phrases only| VAULT
    end

    PY --- LEAD
    PY --- ASR
    PY --- ROUTE
    PY --- CHAT
    PY --- TTS
    CORE --- VAULT

    PY -->|Screened voice topic| CORE
    CORE -->|One authorized query| WEB[Bounded HTTPS helper]
    WEB -->|Evidence and image tag| CORE
    CORE -->|Source text| PY
    CORE -->|Verified thumbnail pixels| DISP

    subgraph N[Manual public read]
      GET[Isolated fixed GET] --> RSS[BBC world feed]
      RSS --> TITLE[Bounded plain titles]
    end
    DISP -->|Refresh button only| GET
    TITLE -->|Local filtering| PY

    subgraph HW[Pi prototype]
      PI[Raspberry Pi 5 · 1 GB\nprivate voice and journal]
      ESP[ESP32-S3 + display\ncontrols and status]
      PI <-->|Authenticated UART| ESP
      PI -->|Separate key · status only| MIRROR[Second ESP32-S3 display]
    end
```

## Turn and interruption sequence

```mermaid
sequenceDiagram
    participant U as User
    participant M as Mic and AEC
    participant E as myme-engine
    participant A as ASR and action router
    participant L as Local model
    participant T as Kitten
    participant S as Speaker
    participant D as Display and network
    U->>M: Speak while live session listens
    M->>E: In-memory audio blocks
    E->>A: Endpointed utterance
    opt Screened public voice question
      A->>E: Needle proposal checked against spoken terms and public subject
      E->>E: Fetch bounded evidence from fixed providers
      E->>A: Source text and optional subject tag
      A->>E: Request illustration for that tag only
      E-->>D: Matching RGB thumbnail while speech continues
    end
    A->>L: Conversation or evidence selection
    L-->>T: First complete phrase
    T-->>S: First synthesized audio chunk
    L-->>T: Continue generation after audio starts
    S-->>M: Actual DAC samples feed echo cancellation
    U->>M: Speak over answer
    M->>E: AEC-cleaned, sustained speech candidate
    E->>S: Stop current playback and invalidate old turn
    E->>A: Decode buffered interruption as next turn
    opt User enables camera and asks in voice mode
      U->>D: Triple-click Home
      D->>E: Enable local camera
      E->>L: Fresh Mirage observations and spoken question
      L-->>E: Evidence sentence index
      E->>T: Speak selected description
    end
```

## Live turn timing

[OpenAI’s GPT-Live overview](https://openai.com/index/introducing-gpt-live/) and [RisingStack’s analysis](https://blog.risingstack.com/chatgpt-live-new-architecture-of-voice-ai/) describe continuous listening and delegation. MyMe applies these ideas at the audio and worker boundaries. Recognition, reasoning and synthesis still use separate local models. Speaking over a result replaces the current turn. MyMe cannot reliably distinguish a conversational “yeah” from a request to stop.

- The microphone keeps up to two seconds of audio in RAM. When speech is confirmed, capture retains up to 640 ms leading into confirmation plus subsequent buffered audio, within that limit. A confirmed short interruption can finish entirely within that buffer. Ordinary pre-activation speech remains excluded.
- The answer producer serializes local model calls. The playback loop polls for speech while the producer selects evidence or synthesizes audio. A native call can finish after cancellation, so the next inference may still wait for the lock.

Run `python -m unittest discover -s engine -p test_live_handoff.py` with MyMe’s private Python from the repository root. Use `python scripts/bench_turn.py --full --runs 3` for synthetic speech timing. The latter uses a silent output and cannot measure acoustic echo or physical speaker latency.

## Trust and deployment notes

- The Mac simulator runs both binaries under the same OS account. It demonstrates software ownership boundaries, but it cannot enforce hardware isolation against a compromised desktop account.
- The Mac worker has an IP denial profile. Linux filters sockets through libseccomp. Windows needs OS-level isolation. A fixed manual headline refresh exposes connection metadata. Web providers can see allowed query terms. Disable web access for sensitive sessions.
- The Pi keeps camera frames and the encrypted transcript archive locally. The prototype ESP32 indicates sensor activity over a trusted local UART.
- The Qwen GGUF weights and trained layers are not modified. MyMe identity and perspective live in its harness.
- `/` in the diagrams denotes process-local in-memory communication. The private journal is stored encrypted. Raw microphone samples are kept in memory for active turns and short lead-in only.

See [the runtime notes](../engine/README.md), [the model measurements](../MODEL_COMPARISON.md) and [the hardware guide](local-context.md).
