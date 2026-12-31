"""Bounded conversational arithmetic and unit conversions."""

import re
from decimal import Decimal, ROUND_HALF_UP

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


def _split_bill(text):
    match = re.fullmatch(
        r"(?:split (?:a |the )?)?\$?(\d{1,6}(?:\.\d{1,2})?)"
        r"(?: dollars?)?(?: dinner| bill)? (?:among |between |for )?"
        r"(\d{1,3}) people(?: (?:with )?(?:a )?(\d{1,3}(?:\.\d{1,2})?)"
        r"(?:%| percent) tip)?", text
    )
    if not match or not (text.startswith("split ") or match[3]):
        return None
    amount, count, tip = match.groups()
    people = int(count)
    rate = Decimal(tip or 0)
    if not people or rate > 100:
        return "Use at least one person and a tip between zero and 100 percent."
    cents = int((Decimal(amount) * (100 + rate)).to_integral_value(rounding=ROUND_HALF_UP))
    share, extra = divmod(cents, people)
    if extra:
        def group(n, amount):
            who = "One person pays" if n == 1 else f"{n} people pay"
            return f"{who} ${amount / 100:.2f}"
        return f"{group(extra, share + 1)}. {group(people - extra, share)}."
    if people == 1:
        return f"${share / 100:.2f} total."
    return f"${share / 100:.2f} each for {people} people."


def calculate_turn(question, lead):
    """Answer a calculation or a narrow follow-up, clearing stale state on failure."""
    previous = getattr(lead, "calculation", None) if lead is not None else None
    if lead is not None:
        lead.calculation = None
    text = " ".join(question.lower().strip().rstrip("?.!").split())
    text = _numbers(text)
    if split := _split_bill(text):
        return split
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
