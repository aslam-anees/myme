"""Offline Clear Studio front end for local speech recognition. No audio files or network access.

Feature conventions follow the Desert Ant Clear reference implementation
https://github.com/Desert-Ant-Labs/desert-ant-core/tree/main/Sources/Clear
"""

import os
from functools import lru_cache
import numpy as np
from paths import MODELS

MODEL = MODELS / "clear-studio.onnx"
WIDTHS = np.array(
    [2] * 13 + [5, 5, 7, 7, 8, 10, 12, 13, 15, 18, 20, 24, 28, 31, 37, 42, 50, 56, 67]
)
STARTS = np.cumsum(WIDTHS) - WIDTHS
WINDOW = np.sin(np.pi / 2 * np.sin(np.pi * (np.arange(960) + 0.5) / 960) ** 2).astype(
    "f"
)
# Symmetric low-pass filter. Compensate its group delay in both directions.
FIR = np.sinc(np.arange(-36, 37) / 3) * np.kaiser(73, 8)
FIR = (FIR / FIR.sum()).astype("f")


def noisy(audio, floor_ratio=0.0025):
    """Estimate persistent noise from the quietest 20 ms frames, including VAD margins."""
    blocks = audio[: len(audio) // 320 * 320].reshape(-1, 320)
    if len(blocks) < 12:
        return False
    low, high = np.percentile(np.mean(blocks * blocks, axis=1), [15, 90])
    return low > 1e-8 and high > low * 1.4 and low > high * floor_ratio


def features(z):
    mag = np.abs(z)
    power = np.add.reduceat(mag**2, STARTS, axis=1) / WIDTHS.astype("f")
    db = 10 * np.log10(power + 1e-10)
    erb = np.empty_like(db)
    detail = np.empty_like(z[:, :96])
    mean = np.linspace(-60, -90, 32, dtype="f")
    level = np.linspace(0.001, 0.0001, 96, dtype="f")
    for i, row in enumerate(db):
        mean = 0.99 * mean + 0.01 * row
        level = 0.99 * level + 0.01 * mag[i, :96]
        erb[i] = (row - mean) / 40
        detail[i] = z[i, :96] / np.sqrt(level)
    return erb, detail


@lru_cache(maxsize=1)
def session():
    import onnxruntime as ort

    options = ort.SessionOptions()
    options.intra_op_num_threads = 3
    options.inter_op_num_threads = 1
    options.add_session_config_entry("session.intra_op.allow_spinning", "0")
    return ort.InferenceSession(str(MODEL), options, providers=["CPUExecutionProvider"])


def enhance(audio, model):
    # 16 kHz mono -> 48 kHz -> 20 ms windows with a 10 ms hop.
    up = np.zeros(len(audio) * 3, dtype="f")
    up[::3] = audio
    up = np.convolve(up, 3 * FIR, "same")
    padded = np.pad(up, (480, 960 + (-len(up) % 480)))
    frames = np.lib.stride_tricks.sliding_window_view(padded, 960)[::480]
    z = (np.fft.rfft(frames * WINDOW, axis=1) / 960).astype("complex64")
    erb, detail = features(z)
    out = np.zeros_like(padded)
    # Two frames of feature lookahead. Supply left context on subsequent chunks.
    for offset in [0, *range(200, len(z), 180)]:
        start = max(0, offset - 20)
        count = min(200, len(z) - start)

        def batch(values, look=0):
            block = values[start + look : start + look + 200]
            return np.pad(block, ((0, 200 - len(block)), (0, 0)))[None, None]

        def pairs(values):
            return values.view("f").reshape(*values.shape, 2)

        pred = model.run(
            ["spec_enhanced"],
            {
                "spec": pairs(batch(z)),
                "feat_erb": batch(erb, 2),
                "feat_spec": pairs(batch(detail, 2)),
            },
        )[0][0, 0, offset - start : count]
        spectrum = pred[..., 0] + 1j * pred[..., 1]
        waves = np.fft.irfft(spectrum, axis=1) * 960 * WINDOW
        for i, wave in enumerate(waves, offset):
            out[i * 480 : i * 480 + 960] += wave
        if start + count >= len(z):
            break
    return np.convolve(out[480 : 480 + len(up)], FIR, "same")[::3].copy()


def denoise(audio, *, floor_ratio=0.0025):
    import audio_log

    result = _denoise(audio, floor_ratio=floor_ratio)
    audio_log.denoised(audio, result)
    return result


def _denoise(audio, *, floor_ratio=0.0025):
    mode = os.getenv("MYME_CLEAR", "auto").lower()
    if mode in ("0", "off") or len(audio) < 3840 or not MODEL.is_file():
        return audio
    if mode != "1" and (os.getenv("MYME_PI_SIM") == "1" or not noisy(audio, floor_ratio)):
        return audio
    try:
        clean = enhance(audio, session())
        if (
            clean.shape == audio.shape
            and np.isfinite(clean).all()
            and np.max(np.abs(clean)) > 1e-5
        ):
            # Preserve unvoiced consonants. Full suppression can damage ASR.
            # Strong suppression between words, light processing on speech.
            # Smooth the gain across 20 ms boundaries to avoid clicks.
            def energy(x):
                frames = np.pad(x, (0, -len(x) % 320)).reshape(-1, 320)
                return np.mean(frames**2, axis=1)

            ratio = np.sqrt(energy(clean) / (energy(audio) + 1e-10))
            wet = np.interp(ratio, [0.03, 0.35, 0.75], [0.32, 0.18, 0.08])
            mix = np.interp(
                np.arange(len(audio)), np.arange(len(wet)) * 320 + 160, wet
            ).astype("f")
            return audio + mix * (clean - audio)
    except Exception as exc:
        # Missing or incompatible ONNX runtimes must never take down voice.
        import logging

        logging.getLogger(__name__).warning("Clear bypassed (%s)", type(exc).__name__)
    return audio
