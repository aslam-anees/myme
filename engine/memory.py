"""Explicit, bounded conversational memories. Persistence is handled by the caller."""

import re

MAX_MEMORIES = 64
MAX_LENGTH = 240

_SENSITIVE = re.compile(
    r"\b(password|passcode|pin|secret|api[ _-]?key|access[ _-]?token|"
    r"private[ _-]?key|credit[ -]?card|social security|ssn|seed phrase)\b|"
    r"-----BEGIN|\b\d{3}-\d{2}-\d{4}\b|\b\d{13,19}\b",
    re.I,
)
_REMEMBER = re.compile(r"^(?:please\s+)?remember\s+that\s+(.+)$", re.I | re.S)
_FORGET = re.compile(r"^(?:please\s+)?forget\s+(.+)$", re.I | re.S)
_RECALL = re.compile(
    r"^(?:what (?:do you|have you) remember(?: about me)?|"
    r"what do you know about me|list (?:your )?memories|show (?:your )?memories)[?.!]*$",
    re.I,
)


def _clean(value):
    return " ".join(value.split()).strip()


def fact_key(text):
    """Identify a single-valued explicit fact, conservatively."""
    text = _clean(text).rstrip(".!?").casefold()
    if match := re.fullmatch(r"(my [a-z][a-z -]{0,45}?) is .+", text):
        return match[1]
    if re.fullmatch(r"i (?:live|reside) in .+", text):
        return "i live in"
    return None


def memory_turn(question, memories):
    """Return (reply or None, updated list). Only explicit commands mutate memories."""
    items = list(memories)
    question = _clean(question)
    match = _REMEMBER.fullmatch(question)
    if match:
        fact = _clean(match.group(1))
        if not fact or len(fact) > MAX_LENGTH or _SENSITIVE.search(fact):
            return "I can’t save sensitive or overly long information.", items
        key = fact_key(fact)
        if key:
            items = [item for item in items if fact_key(item) != key or item.casefold() == fact.casefold()]
        if not any(item.casefold() == fact.casefold() for item in items):
            if len(items) >= MAX_MEMORIES:
                return (
                    "My memory is full. Please forget an existing memory first.",
                    items,
                )
            items.append(fact)
        return "I’ll remember that.", items
    # An explicit correction can update an existing fact. It cannot create
    # a new memory from an unrelated conversational statement.
    correction = re.fullmatch(r"(?:actually|correction|no)[, ]+(.+)", question, re.I)
    if correction:
        fact = _clean(correction[1])
        key = fact_key(fact)
        if key and not _SENSITIVE.search(fact) and len(fact) <= MAX_LENGTH and any(
            fact_key(item) == key for item in items
        ):
            return "I’ve updated that memory.", [item for item in items if fact_key(item) != key] + [fact]
    match = _FORGET.fullmatch(question)
    if match:
        target = _clean(match.group(1)).rstrip(".!?").casefold().removeprefix("that ")
        if target in {"everything", "all memories", "all your memories"}:
            return "I’ve cleared my memories.", []
        matches = [
            i for i, item in enumerate(items) if item.rstrip(".!?").casefold() == target
        ]
        if len(matches) == 1:
            del items[matches[0]]
            return "I’ve forgotten that.", items
        return "I couldn’t find an exact matching memory.", items
    if query := re.fullmatch(
        r"(?:what is|what's|whats) my (.+?)[?.!]*", question, re.I
    ):
        prefix = "my " + query[1].casefold() + " is "
        for item in reversed(items):
            if item.casefold().startswith(prefix):
                return "Your " + item[3:].rstrip(".") + ".", items
    if _RECALL.fullmatch(question):
        return (
            "Here’s what I remember. " + ". ".join(items)
            if items
            else "I don’t have any saved memories."
        ), items
    return None, items


def relevant_memories(question, memories):
    """Select up to eight saved facts with meaningful words shared with the query."""
    stop = {
        "that",
        "this",
        "what",
        "when",
        "where",
        "have",
        "with",
        "your",
        "about",
        "does",
        "from",
        "would",
        "could",
        "should",
        "please",
        "tell",
        "know",
    }

    def words(text):
        return {
            word
            for word in re.findall(r"\b\w+\b", text.casefold())
            if len(word) >= 4 and word not in stop
        }

    query = words(question)
    ranked = [(len(query & words(item)), i, item) for i, item in enumerate(memories)]
    ranked.sort(key=lambda row: (-row[0], -row[1]))
    return [item for score, _, item in ranked if score > 0][:8]
