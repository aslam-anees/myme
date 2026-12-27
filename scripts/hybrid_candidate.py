"""Experimental command candidate selector; no inference or side effects."""

import re
from collections import Counter
from speech import command_text
from difflib import SequenceMatcher

_NEG = re.compile(r"\b(?:not|don't|dont|never|without|no)\b")
_PREFIX = re.compile(
    r"^(?:(?:hey )?my ?me |please |(?:can|could|would) you (?:please )?){1,3}"
)
_UNIT = r"(?:seconds?|minutes?|hours?)"
_GRAMMAR = re.compile(
    rf"(?:set|start) (?:a |an )?timer for (?:\d{{1,5}}|[a-z]+)[ -]{_UNIT}|"
    rf"(?:\d{{1,5}}|[a-z]+)[ -]{_UNIT}(?: timer)?|"
    r"(?:check|show)(?: my)? timer|(?:how much time is left(?: on my timer)?|time left)|"
    r"(?:select|choose|highlight|open|show me) (?:the )?(?:first|second|third|fourth|fifth|[1-5]) (?:result|one|option)|"
    r"(?:connect to|connect me to|join) (?:the )?wifi|(?:turn|switch) (?:the )?wifi (?:on|off)|"
    r"(?:play(?: on)? (?:youtube|you tube|you to)(?: for)? .+|search (?:on )?(?:youtube|you tube|you to) for .+|"
    r"(?:look up|search for) .+ on the internet|search for .+|look up .+)",
    re.I,
)


def _norm(s):
    return re.sub(r"\s+", " ", s.lower().replace("’", "'").strip())


def _parse(s):
    prefix = _PREFIX.match(s)
    head = prefix[0] if prefix else ""
    body = s[len(head) :]
    body = re.sub(
        r"^(play |play on |search on |search )(you tube|you to) for ",
        r"\1youtube for ",
        body,
    )
    body = re.sub(r"^(set|start) (a |an )?time (for .+)$", r"\1 \2timer \3", body)
    body = re.sub(
        r"^(show me|choose|select|highlight|open) (the )?forth (result|one|option)$",
        r"\1 \2fourth \3",
        body,
    )
    body = re.sub(
        r"^(connect to|connect me to|join) (the )?(wi fi|wi-fi|wifey)$",
        r"\1 \2wifi",
        body,
    )
    return head + body if _GRAMMAR.fullmatch(body) else None


def choose(hypotheses, baseline, names=()):
    """Only select corrections supported by multiple existing decodes."""
    b = command_text(baseline)
    others = [command_text(h) for h in hypotheses if h]
    if not b or len(b) > 120 or any(_NEG.search(h) for h in [b, *others]):
        return baseline
    tokens = b.split()
    for name in names:
        n = _norm(name)
        if n == tokens[0] or SequenceMatcher(None, n, tokens[0]).ratio() < 0.65:
            continue
        proposed = " ".join([n, *tokens[1:]])
        if proposed in others and others.count(proposed) >= others.count(b):
            return proposed
    target = _parse(b)
    if target and target != b and sum(_parse(h) == target for h in others) >= 2:
        return target
    # Rescue a single disputed fixed phrase only when all remaining words agree.
    votes = Counter(filter(None, (_parse(h) for h in others)))
    if votes and not target:
        candidate, count = votes.most_common(1)[0]
        if (
            count >= 2
            and candidate in ("show timer", "check timer", "time left", "show my timer")
            and SequenceMatcher(None, b, candidate).ratio() >= 0.85
        ):
            return candidate
    return baseline
