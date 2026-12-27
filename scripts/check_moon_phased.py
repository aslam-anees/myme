"""Check Medium one-shot output parity, including a pause and an eight-second turn."""

import json
import subprocess
import sys
from pathlib import Path


def probe(variant, index):
    import numpy as np

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine"))
    from moon_stream import MoonStream
    from staged import peak_mib

    with np.load("tmp/voices.npz") as bank:
        clip = bank[str(index)]
        if index == 1:
            clip = np.concatenate((clip, np.zeros(14400, "f"), bank["2"]))
        if index == 3:
            clip = np.tile(clip, 5)[:128000]
            assert len(clip) == 128000
    model = MoonStream(False, size="medium", low_memory=variant == "phased")
    result = model.transcribe(clip)
    print(json.dumps([result, peak_mib()]))


if __name__ == "__main__":
    if len(sys.argv) == 3:
        probe(sys.argv[1], int(sys.argv[2]))
    else:
        for index in (0, 1, 3, 12, 32, 75):
            original, phased = [
                json.loads(
                    subprocess.check_output(
                        [sys.executable, __file__, variant, str(index)]
                    )
                )
                for variant in ("stock", "phased")
            ]
            assert original[0] and original[0] == phased[0], (index, original, phased)
            print(
                index,
                "matched, stock / phased MiB",
                round(original[1], 1),
                round(phased[1], 1),
                flush=True,
            )
