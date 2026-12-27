"""Exercise the real AEC, Silero VAD and Moonshine on deterministic room mixes.

Run with the private Python environment. No audio devices or files are used.
"""

import os
from pathlib import Path
import sys
import time
from difflib import SequenceMatcher

import numpy as np

sys.dont_write_bytecode = True
sys.path.insert(
    0,
    os.environ.get(
        "MYME_TEST_ENGINE", str(Path(__file__).resolve().parents[1] / "engine")
    ),
)
from echo import EchoCanceller  # noqa: E402
from speech import Capture, InputIssue, Kokoro, Moonshine, command_text, make_vad  # noqa: E402

MIC_RATE = 16000
SPEAKER_RATE = 24000
MIC_BLOCK = 640
SPEAKER_BLOCK = 480


def resample(samples):
    return np.interp(
        np.arange(0, len(samples) - 1, 1.5), np.arange(len(samples)), samples
    ).astype("f")


def delay(samples, count):
    return np.pad(samples, (count, 0))[: len(samples)]


def rms(samples):
    return float(np.sqrt(np.mean(np.square(samples, dtype=np.float64))))


def vad_events(samples):
    vad = make_vad()
    active = False
    for i in range(0, len(samples) - MIC_BLOCK + 1, MIC_BLOCK):
        vad.accept_waveform(samples[i : i + MIC_BLOCK])
        active |= vad.is_speech_detected()
    vad.flush()
    return bool(active or not vad.empty())


def recognize(samples, ears):
    capture = Capture(ears)
    for i in range(0, len(samples) - MIC_BLOCK + 1, MIC_BLOCK):
        if capture.push(samples[i : i + MIC_BLOCK]):
            break
    return capture.finish()


def room(speaker, delay_ms):
    direct = int(MIC_RATE * delay_ms / 1000)
    return (
        0.20 * delay(speaker, direct)
        + 0.070 * delay(speaker, direct + 144)
        - 0.035 * delay(speaker, direct + 368)
        + 0.018 * delay(speaker, direct + 752)
    ).astype("f")


def run_aec(speaker, mic):
    aec = EchoCanceller()
    cleaned, elapsed = [], []
    for m in range(0, len(mic), MIC_BLOCK):
        # Two 20 ms speaker writes precede each 40 ms microphone read.
        p = m * SPEAKER_RATE // MIC_RATE
        for offset in (0, SPEAKER_BLOCK):
            aec.playback(speaker[p + offset : p + offset + SPEAKER_BLOCK])
        t = time.perf_counter()
        output = np.asarray(aec.process(mic[m : m + MIC_BLOCK]), dtype="f").reshape(-1)
        elapsed.append((time.perf_counter() - t) * 1000)
        assert len(output) == MIC_BLOCK and np.isfinite(output).all()
        cleaned.append(output.copy())
    return np.concatenate(cleaned), elapsed


def main():
    rng = np.random.default_rng(17)
    # Kokoro's ONNX graph contains stochastic operators.
    import onnxruntime as ort

    ort.set_seed(17)
    voice, ears = Kokoro(), Moonshine()
    playback = voice.speak("The weather forecast calls for sunshine tomorrow.", "Heart")
    user_phrase = "Please tell me the capital of Japan."
    user = resample(voice.speak(user_phrase, "Michael"))

    # 400 ms pre-roll gives the canceller a realistic playback start, followed
    # by two seconds of room decay. Round to complete 40 ms device blocks.
    speaker = np.pad(playback, (9600, SPEAKER_RATE * 2))
    needed = int(np.ceil((int(0.85 * MIC_RATE) + len(user) + 2 * MIC_RATE) * 1.5))
    size = ((max(len(speaker), needed) + 959) // 960) * 960
    speaker = np.pad(speaker, (0, size - len(speaker))).astype("f")
    speaker16 = resample(speaker)
    mic_size = size * 2 // 3
    speaker16 = np.pad(speaker16, (0, mic_size - len(speaker16)))

    all_times = []
    silent_playback = np.zeros(SPEAKER_RATE * 3, "f")
    for level in (0.0, 0.0003, 0.002, 0.01):
        ambient = rng.normal(0, level, MIC_RATE * 3).astype("f")
        clean, timings = run_aec(silent_playback, ambient)
        all_times.extend(timings)
        result = recognize(clean, ears)
        print(f"Ambient RMS {level:g}: {result}", flush=True)
        assert result in (InputIssue.SILENT, InputIssue.NO_SPEECH), result

    for ms in (40, 80, 140, 240):
        echo = room(speaker16, ms)
        # Independent low-level room noise on each trial.
        noise = rng.normal(0, 0.0003, mic_size).astype("f")
        mic = echo + noise
        clean, timings = run_aec(speaker, mic)
        all_times.extend(timings)
        active = np.abs(echo) > 0.001
        attenuation = 20 * np.log10(
            max(rms(mic[active]), 1e-9) / max(rms(clean[active]), 1e-9)
        )
        raw_vad, clean_vad = vad_events(mic), vad_events(clean)
        print(
            f"Echo {ms:3d} ms: {attenuation:5.1f} dB attenuation, "
            f"VAD raw={raw_vad} clean={clean_vad}",
            flush=True,
        )
        assert raw_vad, f"Invalid test: raw echo at {ms} ms did not trigger VAD"
        assert not clean_vad, f"Speaker echo triggered VAD at {ms} ms"
        assert attenuation > 6, f"Insufficient echo attenuation at {ms} ms"

    # Start the output immediately as a physical device would, with no
    # reference history. Test both echo convergence and early interruption.
    cold_speaker = np.pad(speaker[9600:], (0, 9600))
    cold_16 = np.pad(speaker16[6400:], (0, 6400))
    cold_echo = room(cold_16, 80)
    cold_noise = rng.normal(0, 0.0003, mic_size).astype("f")
    cold_clean, timings = run_aec(cold_speaker, cold_echo + cold_noise)
    all_times.extend(timings)
    active = np.abs(cold_echo) > 0.001
    attenuation = 20 * np.log10(
        max(rms((cold_echo + cold_noise)[active]), 1e-9)
        / max(rms(cold_clean[active]), 1e-9)
    )
    cold_vad = vad_events(cold_clean)
    print(f"Cold echo: {attenuation:.1f} dB attenuation, VAD={cold_vad}", flush=True)
    assert not cold_vad, "Cold speaker echo triggered VAD"
    assert attenuation > 6

    # Different voices overlap, including an interruption 200 ms after start.
    for label, ref, ref16, start in (
        ("warm", speaker, speaker16, int(0.85 * MIC_RATE)),
        ("cold + 200 ms", cold_speaker, cold_16, int(0.2 * MIC_RATE)),
    ):
        size = len(ref16)
        assert start + len(user) + MIC_RATE * 2 <= size
        near = np.zeros(size, "f")
        near[start : start + len(user)] = user * 0.6
        echo = room(ref16, 80)
        noise = rng.normal(0, 0.0003, size).astype("f")
        clean, timings = run_aec(ref, near + echo + noise)
        all_times.extend(timings)
        raw_user = recognize(near + noise, ears)
        heard = recognize(clean, ears)
        print(f"{label} user alone: {raw_user!r}\nDouble-talk: {heard!r}", flush=True)
        expected = command_text(user_phrase)
        assert isinstance(raw_user, str) and isinstance(heard, str), (raw_user, heard)
        assert SequenceMatcher(None, expected, command_text(heard)).ratio() >= 0.70, heard
    print(
        "AEC process timing: p50 %.2f ms, p95 %.2f ms, max %.2f ms"
        % tuple(np.percentile(all_times, [50, 95, 100])),
        flush=True,
    )


if __name__ == "__main__":
    main()
