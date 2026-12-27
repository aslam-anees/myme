"""Bounded conversational arithmetic and unit conversions."""

import re

try:
    from . import local_tools
except ImportError:
    import local_tools

_SMALL = dict(
    zip(
        "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split(),
        range(20),
    )
)
_SMALL.update(
    dict(
        zip(
            "twenty thirty forty fifty sixty seventy eighty ninety".split(),
            range(20, 100, 10),
        )
    )
)
_WORDS = "|".join(_SMALL)


def _numbers(text):
    def replace(match):
        words = match.group().replace("-", " ").split()
        if len(words) == 1:
            return str(_SMALL[words[0]])
        if len(words) == 2 and _SMALL[words[0]] >= 20 and _SMALL[words[1]] < 10:
            return str(_SMALL[words[0]] + _SMALL[words[1]])
        return match.group()

    return re.sub(rf"\b(?:{_WORDS})(?:[ -](?:{_WORDS}))?\b", replace, text)


def calculate_turn(question, lead):
    """Answer a calculation or a narrow follow-up, clearing stale state on failure."""
    previous = getattr(lead, "calculation", None) if lead is not None else None
    if lead is not None:
        lead.calculation = None
    text = " ".join(question.lower().strip().rstrip("?.!").split())
    text = _numbers(text)
    number = local_tools._NUMBER
    if previous:
        kind, value, *units = previous
        if kind == "convert":
            source, target = units
            match = re.fullmatch(rf"(?:what about|and|how about) ({number})", text)
            unit = re.fullmatch(r"(?:in|to) ([a-z]+)", text)
            if match:
                text = f"convert {match[1]} {source} to {target}"
            elif unit:
                text = f"convert {value} {source} to {unit[1]}"
        elif kind == "arithmetic":
            match = re.fullmatch(
                rf"(plus|minus|times|multiplied by|divided by|divide (?:that|it) by) ({number})",
                text,
            )
            if match:
                op = "divided by" if match[1].startswith("divide ") else match[1]
                text = f"{value} {op} {match[2]}"
            else:
                match = re.fullmatch(rf"(?:multiply (?:that|it) by) ({number})", text)
                if match:
                    text = f"{value} times {match[1]}"
    result = local_tools.answer(text)
    if result is None or result.startswith("Division by zero"):
        return result
    state = None
    conversion = re.fullmatch(rf"(?:convert )?({number})\s*([a-z]+) to ([a-z]+)", text)
    if conversion:
        state = ("convert", conversion[1], conversion[2], conversion[3])
    else:
        conversion = re.fullmatch(
            rf"how many ([a-z]+) (?:are )?in ({number})\s*([a-z]+)", text
        )
        if conversion:
            state = ("convert", conversion[2], conversion[3], conversion[1])
        elif re.fullmatch(
            rf"(?:(?:what is|calculate) )?{number}\s+(?:plus|minus|times|multiplied by|divided by)\s+{number}",
            text,
        ):
            value = result.rstrip(".")
            if re.fullmatch(number, value):
                state = ("arithmetic", value)
    if lead is not None:
        lead.calculation = state
    return result
