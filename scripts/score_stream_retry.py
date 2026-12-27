"""Estimate quality only when rerunning longer or blank Tiny turns on Medium."""

import json
import sys
from pathlib import Path
from stream_scores import words, distance


def read(file):
    rows = list(map(json.loads, Path(file).read_text().splitlines()))
    assert len(rows) == 333 and "peak" in rows[-1]
    return rows[:192]


tiny, medium = map(read, sys.argv[1:])
chosen = []
retries = 0
for a, b in zip(tiny, medium, strict=True):
    assert all(a[k] == b[k] for k in ("i", "noisy", "truth", "expected"))
    retry = a["samples"] > 3 * 16000 or not a["text"].strip()
    retries += retry
    chosen.append(b if retry and b["text"].strip() else a)
errors = sum(distance(words(r["truth"]), words(r["text"])) for r in chosen)
total = sum(len(words(r["truth"])) for r in chosen)
print(
    "Medium retries",
    retries,
    "WER",
    round(100 * errors / total, 2),
    "actions",
    sum(bool(r["expected"]) and r["expected"] == r["got"] for r in chosen),
    "false",
    sum(not r["expected"] and bool(r["got"]) for r in chosen),
)
