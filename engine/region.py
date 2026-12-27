"""One local clock for voice, schedules and transcript display."""

import re
from datetime import datetime
from functools import lru_cache
from zoneinfo import ZoneInfo, available_timezones

from actions import request_text

selected = "Device"
zone = None


@lru_cache(maxsize=1)
def regions():
    return ["Device"] + sorted(available_timezones() - {"localtime", "Factory"})


def select(name):
    global zone, selected
    if name not in regions():
        raise ValueError("Choose a listed region.")
    zone = None if name == "Device" else ZoneInfo(name)
    selected = name


def local(stamp=None):
    if stamp is None:
        return datetime.now(zone)
    return datetime.fromtimestamp(stamp, zone)


def display(stamp):
    if not stamp:
        return "Time unavailable"
    value = local(stamp)
    if zone is None:
        value = value.astimezone()
    return value.strftime("%Y-%m-%d  %H:%M:%S  %Z  %z")


def clock_answer(text):
    q = request_text(text).replace("’", "'")
    q = re.sub(r"^(?:tell me |do you know |give me |show me )", "", q)
    place = None
    if " in " in q:
        q, place = q.rsplit(" in ", 1)
        place = re.sub(r" (?:right )?now$", "", place)
    q = re.sub(r"^(?:what(?:'s|s| is)? |which )", "", q)
    q = re.sub(r"^(?:the |my |local |current |today's )+", "", q)
    q = re.sub(
        r"(?: is it| it is| is today| today| here| right now| now| please)+$", "", q
    )
    if q in (
        "time",
        "time and date",
        "date and time",
        "date",
        "day",
        "day of the week",
        "day of the week is it",
    ):
        if place:
            matches = [
                z
                for z in regions()
                if z.split("/")[-1].replace("_", " ").casefold() == place
            ]
            if len(matches) != 1 or matches[0] == "Device":
                return None
            value = datetime.now(ZoneInfo(matches[0]))
        else:
            value = local()
        date = f"{value:%A}, {value:%B} {value.day}, {value.year}"
        clock = value.strftime("%I:%M %p").lstrip("0")
        if q == "time":
            return f"It's {clock} in {place.title()}." if place else f"It's {clock}."
        if "time" in q:
            return f"It's {clock} on {date}."
        return f"Today is {date}."
