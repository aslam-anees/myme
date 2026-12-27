"""Bounded extractive reading. Page text never enters the command router."""

import re
from collections import Counter

STOP = set(
    "a an and as at are about be by can could do did does for from give how i in is it its me more of on or page result say says show tell that the their them these they this to was were what when where which who why with would you".split()
)


def terms(text):
    return {
        w.removesuffix("s")
        for w in re.findall(r"[a-z0-9]+", text.lower())
        if w not in STOP and len(w) > 1
    }


def excerpt(body, question=""):
    text = re.sub(r"https?://\S+|\[\d+\]", "", body[:6000])
    parts = [
        " ".join(p.split())
        for p in re.split(r"(?<!Bros\.)(?<![A-Z]\.)(?<=[.!?])\s+|\n+", text)
    ]
    parts = list(dict.fromkeys(p for p in parts if p))
    # Prefer text shared across paragraphs, retaining the opening for context.
    clean = [
        p
        for p in parts
        if not re.search(
            r"accept (all )?cookies|privacy policy|subscribe (now|to)|sign up for|all rights reserved|enable javascript",
            p,
            re.I,
        )
    ]
    parts = clean or parts
    if len(parts) > 4:
        counts = Counter(word for p in parts for word in terms(p))

        def relevance(p):
            words = terms(p)
            return sum(min(counts[w] - 1, 5) for w in words) / max(8, len(words)) ** 0.5

        lead = next((p for p in parts if len(p) > 40), parts[0])
        parts.remove(lead)
        key = max(parts, key=relevance)
        parts.remove(key)
        parts = [lead, key] + parts
    if not parts:
        return "There is no readable text in this result."
    q = question.lower().strip(" .!?")
    query = terms(q)
    if not q or q in {
        "summary",
        "summarize",
        "summarize it",
        "read it",
        "repeat",
        "read that again",
        "what is this about",
        "what does it say",
    }:
        chosen = parts[:2]
    elif q in {
        "tell me more",
        "more",
        "go on",
        "continue",
        "what else",
        "read more",
        "keep reading",
    }:
        chosen = parts[2:4]
    else:

        def score(p):
            points = len(terms(p) & query) * 3
            if q.startswith("when") and re.search(
                r"\b\d{4}\b|\b(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b",
                p,
                re.I,
            ):
                points += 1
            if q.startswith("why") and re.search(
                r"\b(because|due to|since)\b", p, re.I
            ):
                points += 1
            return points

        best = max(parts, key=score)
        chosen = [best] if score(best) else []
    if not chosen:
        return "I couldn't find that in this result. Press to go back to the list."
    answer = " ".join(chosen)
    return answer if len(answer) <= 380 else answer[:380].rsplit(" ", 1)[0] + "…"
