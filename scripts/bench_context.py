#!/usr/bin/env python3
"""Synthetic, offline retrieval benchmark. No personal data is read."""
import argparse
import json
import os
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine"))
from recall import Retriever, lexical

FACTS = [
    "My favorite drink is jasmine tea.",
    "I live in Berlin.",
    "My cat is named Pepper.",
    "I work as a software engineer.",
    "My sister lives in Oslo.",
    "I prefer quiet places when studying.",
    "I drive a blue bicycle to work.",
    "I am allergic to peanuts.",
]
QUERIES = [
    ("What beverage do I like most?", 0),
    ("Which city is my home?", 1),
    ("What is my pet called?", 2),
    ("What is my profession?", 3),
    ("Where does my sister live?", 4),
    ("What environment helps me study?", 5),
    ("How do I commute?", 6),
    ("What food allergy should you remember?", 7),
]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--staged", action="store_true")
    args = parser.parse_args()
    if args.staged:
        os.environ["MYME_STAGED"] = "1"
    retriever = Retriever()
    result = []
    for query, expected in QUERIES:
        start = time.monotonic()
        scores = retriever.rank(query, FACTS, len(FACTS))
        elapsed = time.monotonic() - start
        order = sorted(range(len(scores)), key=scores.__getitem__, reverse=True)
        lex = sorted(range(len(FACTS)), key=lambda i: lexical(query, FACTS[i]), reverse=True)
        result.append(dict(query=query, expected=expected, rank=order.index(expected) + 1,
                           lexical_rank=lex.index(expected) + 1, seconds=round(elapsed, 3)))
    print(json.dumps(dict(cases=result, recall_at_1=sum(r["rank"] == 1 for r in result) / len(result),
                          lexical_at_1=sum(r["lexical_rank"] == 1 for r in result) / len(result)), indent=2))


if __name__ == "__main__":
    main()
