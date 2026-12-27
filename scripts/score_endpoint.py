"""Report endpoint latency and early finalization by pause duration."""

import json
import sys
from pathlib import Path
import numpy as np
from stream_scores import words, distance
from pause_fixtures import PAIRS

for file in sys.argv[1:]:
    *rows, end = map(json.loads, Path(file).read_text().splitlines())
    assert len(rows) == 332 and "peak" in end
    normal = rows[:192]
    print(file, round(end["peak"], 1), "MiB")
    print(
        "p50/p95",
        np.percentile([r["delay"] for r in normal], [50, 95]),
        "WER",
        100
        * sum(distance(words(r["truth"]), words(r["text"])) for r in normal)
        / sum(len(words(r["truth"])) for r in normal),
        "actions",
        sum(bool(r["expected"]) and r["got"] == r["expected"] for r in normal),
        "false",
        sum(not r["expected"] and bool(r["got"]) for r in normal),
    )
    for gap in (300, 500, 700, 900, 1200):
        group = [r for r in rows if r.get("gap") == gap]
        print(
            gap,
            "early",
            sum(r["cut"] for r in group),
            "incomplete",
            sum(r["cut"] for r in group[:20]),
            "final word correct",
            sum(
                words(PAIRS[r["i"] // 2][1])[-1:] == words(r["text"])[-1:]
                for r in group
            ),
        )
