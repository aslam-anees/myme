"""Small, deterministic offline answers for common voice requests."""

import re
from decimal import Decimal, InvalidOperation

_NUMBER = r"[+-]?(?:\d{1,8}(?:\.\d{1,5})?|\.\d{1,5})"
_UNITS = {
    "mm": ("length", Decimal("0.001"), "mm"),
    "millimeter": ("length", Decimal("0.001"), "mm"),
    "millimeters": ("length", Decimal("0.001"), "mm"),
    "cm": ("length", Decimal("0.01"), "cm"),
    "centimeter": ("length", Decimal("0.01"), "cm"),
    "centimeters": ("length", Decimal("0.01"), "cm"),
    "m": ("length", Decimal(1), "m"),
    "meter": ("length", Decimal(1), "m"),
    "meters": ("length", Decimal(1), "m"),
    "km": ("length", Decimal(1000), "km"),
    "kilometer": ("length", Decimal(1000), "km"),
    "kilometers": ("length", Decimal(1000), "km"),
    "inch": ("length", Decimal("0.0254"), "in"),
    "inches": ("length", Decimal("0.0254"), "in"),
    "foot": ("length", Decimal("0.3048"), "ft"),
    "feet": ("length", Decimal("0.3048"), "ft"),
    "mile": ("length", Decimal("1609.344"), "mi"),
    "miles": ("length", Decimal("1609.344"), "mi"),
    "g": ("mass", Decimal("0.001"), "g"),
    "gram": ("mass", Decimal("0.001"), "g"),
    "grams": ("mass", Decimal("0.001"), "g"),
    "kg": ("mass", Decimal(1), "kg"),
    "kilogram": ("mass", Decimal(1), "kg"),
    "kilograms": ("mass", Decimal(1), "kg"),
    "pound": ("mass", Decimal("0.45359237"), "lb"),
    "pounds": ("mass", Decimal("0.45359237"), "lb"),
    "lb": ("mass", Decimal("0.45359237"), "lb"),
    "lbs": ("mass", Decimal("0.45359237"), "lb"),
    "c": ("temperature", Decimal(1), "°C"),
    "celsius": ("temperature", Decimal(1), "°C"),
    "f": ("temperature", Decimal(1), "°F"),
    "fahrenheit": ("temperature", Decimal(1), "°F"),
}


def _fmt(value):
    value = value.quantize(Decimal("0.000001")).normalize()
    return format(value, "f")


def _convert(text):
    match = re.fullmatch(rf"(?:convert )?({_NUMBER})\s*([a-z]+) to ([a-z]+)", text)
    if not match:
        match = re.fullmatch(
            rf"how many ([a-z]+) (?:are )?in ({_NUMBER})\s*([a-z]+)", text
        )
        if match:
            target, amount, source = match.groups()
        else:
            return None
    else:
        amount, source, target = match.groups()
    if source not in _UNITS or target not in _UNITS:
        return None
    source_kind, source_scale, source_label = _UNITS[source]
    target_kind, target_scale, target_label = _UNITS[target]
    if source_kind != target_kind:
        return None
    try:
        value = Decimal(amount)
    except InvalidOperation:
        return None
    if source_kind == "temperature":
        if source_label == target_label:
            result = value
        elif source_label == "°C":
            result = value * 9 / 5 + 32
        else:
            result = (value - 32) * 5 / 9
    else:
        result = value * source_scale / target_scale
    return f"{_fmt(value)} {source_label} is {_fmt(result)} {target_label}."


def _arithmetic(text):
    match = re.fullmatch(
        rf"(?:(?:what is|calculate) )?({_NUMBER})\s+"
        rf"(plus|minus|times|multiplied by|divided by)\s+({_NUMBER})",
        text,
    )
    if not match:
        return None
    try:
        left, operation, right = Decimal(match[1]), match[2], Decimal(match[3])
        if operation == "plus":
            result = left + right
        elif operation == "minus":
            result = left - right
        elif operation == "times":
            result = left * right
        elif operation == "multiplied by":
            result = left * right
        elif right == 0:
            return "Division by zero is undefined."
        else:
            result = left / right
    except (InvalidOperation, ArithmeticError):
        return None
    return f"{_fmt(result)}."


def answer(text):
    """Return a concise offline answer for a bounded calculation or conversion."""
    question = " ".join(text.lower().replace("’", "'").strip().rstrip("?").split())
    question = question.replace("degrees ", "").replace("°", "")
    match = re.fullmatch(
        rf"(?:which|what) (?:is|number is) (larger|bigger|greater|smaller|less|lower|higher),? "
        rf"({_NUMBER}) (?:or|and) ({_NUMBER})", question
    )
    if match:
        adjective, a, b = match.groups()
        if Decimal(a) == Decimal(b):
            return "They are equal."
        pick = min if adjective in {"smaller", "less", "lower"} else max
        return f"{pick(a, b, key=Decimal)} is {adjective}."
    return _convert(question) or _arithmetic(question)
