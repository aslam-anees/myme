"""Compare paired Tiny-only and hybrid transcripts and costs, including cold retries."""

import json
import sys
from pathlib import Path

import numpy as np
from asr_compare import intent
from stream_scores import words, distance
from pause_fixtures import PAIRS


def pair(row):
    got = intent(row["tiny"])
    return list(got) if got else None


def times(values):
    return np.round(np.percentile(values, [50, 95]), 1).tolist() if values else []


def score(file):
    *rows, end = map(json.loads, Path(file).read_text().splitlines())
    assert len(rows) == 332 and "peak" in end
    ordinary, pauses = rows[:192], rows[192:]
    print(file, "retry model", rows[0].get("retry_size", "legacy Small"))
    assert sum(bool(r["expected"]) for r in ordinary) == 72
    for key in ("tiny", "text"):
        errors = sum(distance(words(r["truth"]), words(r[key])) for r in ordinary)
        total = sum(len(words(r["truth"])) for r in ordinary)
        expected = [r["expected"] for r in ordinary]
        parsed = [pair(r) if key == "tiny" else r["got"] for r in ordinary]
        print(
            key,
            "WER",
            round(100 * errors / total, 2),
            "actions",
            sum(bool(a) and a == b for a, b in zip(expected, parsed)),
            "false",
            sum(not a and bool(b) for a, b in zip(expected, parsed)),
            "p50/p95 ms",
            times([r["tiny_delay" if key == "tiny" else "delay"] for r in ordinary]),
            "last word",
            sum(
                words(r[key])[-1:] == words(PAIRS[r["i"] // 2][1])[-1:] for r in pauses
            ),
        )
    for label, group in (("ordinary", ordinary), ("pauses", pauses)):
        retries = [r for r in group if "retry_ms" in r]
        print(
            label,
            "attempts",
            len(retries),
            "fallbacks",
            sum(not r["retry_ok"] for r in retries),
            "retry p50/p95 ms",
            times([r["retry_ms"] for r in retries]),
            "cut",
            sum(r["cut"] for r in group),
        )
    print("child RSS MiB", end["peak"])

    return rows


def compare(baseline, candidate):
    wins = losses = fewer = more = 0
    for i, (a, b) in enumerate(zip(baseline, candidate, strict=True)):
        for key in ("i", "noisy", "gap", "truth", "tiny", "expected", "samples"):
            assert a.get(key) == b.get(key), (i, key)
        assert ("retry_ms" in a) == ("retry_ms" in b), i
        if "truth" not in a:
            continue
        if a["expected"]:
            correct = a["got"] == a["expected"]
            revised = b["got"] == b["expected"]
            wins += revised and not correct
            losses += correct and not revised
        truth = words(a["truth"])
        first = distance(truth, words(a["text"]))
        second = distance(truth, words(b["text"]))
        fewer += second < first
        more += second > first
    print(
        "candidate commands gained/lost",
        wins,
        losses,
        "clips with fewer/more word errors",
        fewer,
        more,
    )


if __name__ == "__main__":
    baseline = score(sys.argv[1])
    if len(sys.argv) > 2:
        compare(baseline, score(sys.argv[2]))
