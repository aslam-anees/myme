"""Score streaming ASR JSONL output, including compute and endpoint latency."""

import json
import re
import sys
from pathlib import Path

import numpy as np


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


def pct(vals):
    return np.round(np.percentile(vals, [50, 95]), 2).tolist() if vals else []


def score(path):
    info, *rows, end = map(json.loads, Path(path).read_text().splitlines())
    assert len(rows) == 192
    pairs = [(words(r["truth"]), words(r["result"])) for r in rows]
    total_words = sum(len(a) for a, _ in pairs)
    print(
        Path(path).name,
        "trials",
        len(rows),
        "exact",
        sum(a == b for a, b in pairs),
        "WER",
        round(100 * sum(distance(a, b) for a, b in pairs) / total_words, 2),
        "actions",
        sum(bool(r["expected"]) and r["expected"] == r["got"] for r in rows),
        "false",
        sum(not r["expected"] and bool(r["got"]) for r in rows),
    )
    residual = [float(np.median(r["ms"])) for r in rows]
    work = [float(np.median(r["work"])) for r in rows]
    ratios = [
        100 * w / r["duration"] for w, r in zip(work, rows) if r.get("duration", 0)
    ]
    endpoint = [
        r["endpoint"] + float(np.median(r["ms"]))
        for r in rows
        if r.get("ms") and "endpoint" in r
    ]
    offline = [v for r in rows for v in r.get("offline", [])]
    print(
        "peak MiB",
        round(end["peak_mib"], 1),
        "load",
        round(info["load_ms"], 1),
        "endpoint p50/95",
        pct([r["endpoint"] for r in rows]),
        "total p50/95",
        pct(endpoint),
    )
    for noisy in [False, True]:
        group = [r for r in rows if r["noisy"] == noisy]
        print(
            "noisy" if noisy else "clean",
            round(
                100
                * sum(distance(words(r["truth"]), words(r["result"])) for r in group)
                / sum(len(words(r["truth"])) for r in group),
                2,
            ),
        )
    print(
        "offline WER",
        round(
            100
            * sum(distance(words(r["truth"]), words(r["off"])) for r in rows)
            / total_words,
            2,
        ),
    )
    print(
        "residual_p50_p95_ms",
        pct(residual),
        "median_work_ms",
        round(float(np.median(work)), 2) if work else None,
        "median_work_pct_duration",
        round(float(np.median(ratios)), 2) if ratios else None,
        "median_endpoint_plus_residual_ms",
        round(float(np.median(endpoint)), 2) if endpoint else None,
        "median_offline_ms",
        round(float(np.median(offline)), 2) if offline else None,
    )


if __name__ == "__main__":
    for filename in sys.argv[1:]:
        score(filename)
