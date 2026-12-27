"""Score exact text, corpus WER, parsed action plus arguments, and warm latency."""

import json
import re
import sys
import numpy as np
from pathlib import Path


def words(text):
    s = re.sub(r"[^a-z0-9 ]", "", text.lower().replace("’", "'"))
    return [{"7": "seven", "10": "ten", "4th": "fourth"}.get(w, w) for w in s.split()]


def distance(a, b):
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        old, row = row, [i]
        for j, y in enumerate(b, 1):
            row.append(min(row[-1] + 1, old[j] + 1, old[j - 1] + int(x != y)))
    return row[-1]


def score(path):
    info, *rows, end = map(json.loads, Path(path).read_text().splitlines())
    assert len(rows) == 192 and "peak_mib" in end
    assert all(bool(r["expected"]) == (r["category"] == "command") for r in rows)
    print(info, end)
    for noise in [None, False, True]:
        group = [r for r in rows if noise is None or r["noisy"] == noise]
        pairs = [(words(r["truth"]), words(r["result"])) for r in group]
        times = [np.median(r["ms"]) for r in group if r["ms"]]
        print(
            noise,
            "exact",
            sum(a == b for a, b in pairs),
            "WER",
            round(
                100
                * sum(distance(a, b) for a, b in pairs)
                / sum(len(a) for a, b in pairs),
                2,
            ),
            "actions",
            sum(bool(r["expected"]) and r["expected"] == r["got"] for r in group),
            "false",
            sum(not r["expected"] and bool(r["got"]) for r in group),
            "miss",
            len(group) - len(times),
            "p50/95",
            np.round(np.percentile(times, [50, 95]), 2),
        )


for path in sys.argv[1:]:
    score(path)
