"""Explicit one-shot voice schedules. Resolve local times to absolute seconds once."""

import math
import re
import secrets
import time
from datetime import timedelta
import region

from actions import NUMBERS, request_text
from memory import _SENSITIVE

_DAYS = "monday tuesday wednesday thursday friday saturday sunday".split()
_DAY = r"(?:today|tomorrow|" + "|".join(_DAYS) + ")"
_HELP = "Try saying, remind me to call Sam tomorrow at 9 AM, or set an alarm in ten minutes."
_CREATE = re.compile(
    r"(?:(?:set|create|add) (?:an? )?(alarm|reminder)|remind me|wake me up|alarm)(?: (.*))?$"
)


def number(words):
    if words.isascii() and words.isdigit() and len(words) <= 5:
        return int(words)
    if words in NUMBERS:
        return NUMBERS[words]
    parts = words.replace("-", " ").split()
    if len(parts) == 2 and parts[0] in ("twenty", "thirty", "forty", "fifty"):
        unit = NUMBERS.get(parts[1], 0)
        if 1 <= unit <= 9:
            return NUMBERS[parts[0]] + unit


def due_time(phrase, now):
    phrase = phrase.casefold().strip(" ,").removeprefix("for ")
    duration = re.fullmatch(r"in (.+?) (seconds?|minutes?|hours?|days?)", phrase)
    if duration:
        count = number(duration[1])
        if count:
            seconds = count * dict(s=1, m=60, h=3600, d=86400)[duration[2][0]]
            if seconds <= 365 * 86400:
                return math.ceil(now + seconds)
        return None
    day = None
    if m := re.fullmatch(rf"(?:on )?({_DAY}) (.+)", phrase):
        day, phrase = m.groups()
    elif m := re.fullmatch(rf"(.+?) (?:on )?({_DAY})", phrase):
        phrase, day = m.groups()
    phrase = phrase.removeprefix("at ").strip()
    phrase = {"noon": "12 pm", "midnight": "12 am"}.get(phrase, phrase)
    phrase = re.sub(r"([ap])\.?\s*m\.?$", r"\1m", phrase)
    phrase = phrase.replace(" oh ", " ")
    clock = re.fullmatch(
        r"(\d{1,2}|[a-z]+)(?:[: ]([a-z -]+?|\d{2}))?\s*(am|pm)?", phrase
    )
    if not clock:
        return None
    h, minute, suffix = clock.groups()
    # Separate the meridiem before parsing spoken minutes.
    if not suffix and minute in ("am", "pm"):
        suffix, minute = minute, None
    hour = number(h)
    minute = number(minute) if minute else 0
    if hour is None or minute is None or hour > 23 or minute > 59 or h in ("a", "an"):
        return None
    if suffix:
        if not 1 <= hour <= 12:
            return None
        hour = hour % 12 + (12 if suffix == "pm" else 0)
    local = region.local(now)
    if day in _DAYS:
        offset = (_DAYS.index(day) - local.weekday()) % 7
    else:
        offset = int(day == "tomorrow")
    target = local.replace(
        hour=hour, minute=minute, second=0, microsecond=0
    ) + timedelta(days=offset)
    if target.timestamp() <= now:
        if day in ("today", "tomorrow"):
            return None
        target += timedelta(days=7 if day else 1)
    stamp = int(target.timestamp())
    # Reject nonexistent local times during a spring-forward transition.
    return stamp if region.local(stamp) == target else None


def reminder_parts(text, now):
    # Both "in ten minutes to call" and "to call in ten minutes".
    for match in re.finditer(r" (?:to|about|for) ", text):
        if due := due_time(text[: match.start()], now):
            return due, text[match.end() :]
    text = re.sub(r"^(?:to|about|for) ", "", text)
    for match in re.finditer(rf" (?:at|in|on|{_DAY}) ", text):
        if re.search(rf"\b{_DAY}$", text[: match.start()]):
            continue
        if due := due_time(text[match.start() + 1 :], now):
            return due, text[: match.start()].strip(" ,")
    return None, None


def describe(alert):
    local = region.local(alert["due"])
    clock = local.strftime("%I:%M:%S %p" if local.second else "%I:%M %p").lstrip("0")
    when = f"{local:%A, %B} {local.day} at {clock}"
    return f"{alert['label']} on {when}."


def schedule_turn(raw, alerts, tasks, now=None):
    q = request_text(raw.replace(", ", " "))
    if re.fullmatch(r"remind me in (?:[a-z]+|\d+) (?:second|minute|hour)s?", q):
        return None  # Existing unlabeled countdown.
    create = _CREATE.fullmatch(q)
    listing = re.fullmatch(
        r"(?:list|show(?: me)?|read|what are|check) (?:my |the )?(alarms|reminders)(?: page (\w+))?",
        q,
    )
    cancel = re.fullmatch(
        r"(?:cancel|delete|remove|stop) (?:my |the )?(alarm|reminder)(?: (?:number )?(.+))?",
        q,
    )
    if not (create or listing or cancel):
        return None
    if alerts is None:
        return "Please update the desktop engine to use scheduled alerts.", None
    if listing or cancel:
        kind = (listing or cancel)[1].rstrip("s")
        items = sorted(
            (a for a in alerts if a["alarm"] == (kind == "alarm")),
            key=lambda a: a["due"],
        )
        if not items:
            return f"You have no {kind}s.", None
        if listing:
            page = number(listing[2] or "one")
            if not page or (page - 1) * 4 >= len(items):
                return "That page is empty.", None
            start = (page - 1) * 4
            reply = " ".join(
                f"{i}. {describe(a)}"
                for i, a in enumerate(items[start : start + 4], start + 1)
            )
            if start + 4 < len(items):
                reply += f" Say list {kind}s page {page + 1} for more."
            return reply, None
        target = cancel[2]
        index = number(target) if target else (1 if len(items) == 1 else None)
        if not index or index > len(items):
            return (
                f"Say list my {kind}s, then cancel {kind} number one, for example.",
                None,
            )
        item = items[index - 1]
        return f"Cancelled {describe(item)}", ("alert-remove", str(item["id"]))

    now = time.time() if now is None else now
    alarm = create[1] == "alarm" or q.startswith(("wake me up", "alarm"))
    text = create[2] or ""
    if re.search(
        r"\b(?:every|daily|weekly|weekdays|weekends|instead|never|don't|not|cancel)\b",
        text,
    ):
        return (
            "Nothing scheduled. Please give one specific time for a single alert.",
            None,
        )
    if alarm:
        due, label = due_time(text, now), "Alarm"
    else:
        due, label = reminder_parts(text, now)
        if label in ("my next task", "the next task", "my first task"):
            if not tasks:
                return "Your task list is empty. Nothing scheduled.", None
            label = tasks[0]
    if not due or not label:
        return _HELP, None
    if len(label) > 100 or _SENSITIVE.search(label):
        return "Use a short reminder without sensitive information.", None
    if len(alerts) >= 64:
        return "You have 64 alerts. Cancel one first.", None
    if any(
        a["due"] == due
        and a["label"].casefold() == label.casefold()
        and a["alarm"] == alarm
        for a in alerts
    ):
        return "That alert is already scheduled.", None
    alert = dict(id=secrets.randbits(63), alarm=alarm, due=due, label=label)
    return ("I set an " if alarm else "I'll remind you about ") + describe(alert), (
        "alert-add",
        alert,
    )
