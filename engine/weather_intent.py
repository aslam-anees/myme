"""Recognize spoken city lookups without guessing a location."""

import re

CITY_PROMPT = "Which city should I check?"
_TOPIC = r"(?:weather(?: forecast| report| update| conditions| data| details| information)?|forecast|temperature|conditions outside|chance of rain|rain chances)"
_WHEN = r"(?:right now|now|currently|today|tomorrow|tonight|this morning|this evening|the day after tomorrow|over the next (?:three|3) days)"
_LEAD = re.compile(
    r"^(?:(?:what(?:'s| is|s)|how(?:'s| is|s)|what will|what would|tell me|"
    r"give me|show me|check(?: out)?|find(?: out)?|look up|do you know|i(?:'d| would) like to know|"
    r"i want to know|what about|how about) )+"
)


def weather_intent(q):
    if q in ("what is weather", "what is temperature", "what is a forecast"):
        return None
    q = re.sub(r"\bto morrow\b", "tomorrow", q)
    q = re.sub(r"^(will it rain|is it going to rain|weather) and ", r"\1 in ", q)
    original = q
    q = _LEAD.sub("", q)
    q = re.sub(r"^(?:about |what |whether (?=it )|if )", "", q)
    q = re.sub(r"^(?:it's |it is |it )?like outside in ", "weather in ", q)
    q = re.sub(r"^it will rain in ", "will it rain in ", q)
    q = q.replace(" over in ", " in ")
    q = re.sub(
        r"^(?:the |current |latest |today's |tomorrow's |local |live |real[ -]time )+",
        "",
        q,
    )
    q = re.sub(r"^whether (?=in |for |at |like )", "weather ", q)
    future = bool(
        re.search(
            r"\b(?:tomorrow|tonight|forecast|chance of rain|rain chances|next (?:three|3) days|will it rain|going to rain)\b",
            original,
        )
    )
    if re.search(r"\b(?:weather|forecast|temperature)\b", q) and re.search(
        r"\b(?:this week|next week|weekend|next month)\b", q
    ):
        return "web", original
    q = re.sub(rf"\b{_WHEN}\b", " ", q)
    q = " ".join(q.split())
    q = re.sub(r"^(?:the )?climate (?=in |at |for )", "weather ", q)
    q = re.sub(r" (?:is|will be|be like|going to be like|for) (in|at|for) ", r" \1 ", q)
    q = re.sub(r" (?:going to be like|be like|like|going to be|be)$", "", q)
    q = re.sub(
        r"^(?:is it|will it be|is it going to be) (?:hot|cold|warm|raining|sunny|humid) ",
        "weather ",
        q,
    )
    q = re.sub(
        r"^(?:will it rain|is it going to rain|do i need an umbrella|should i take an umbrella)(?= |$)",
        "forecast",
        q,
    )
    q = re.sub(r"^(?:how (?:hot|cold|warm) is it|how hot is)(?= |$)", "temperature", q)
    q = re.sub(r"^(?:the |current |latest )+", "", q)
    if re.fullmatch(rf"{_TOPIC}(?: in| at| for| outside)?", q):
        return "error", CITY_PROMPT
    match = re.fullmatch(
        rf"{_TOPIC}(?: like| going to be| be)?(?: in| for| at| of| around| near)? (.+)",
        q,
    )
    if match:
        city = match[1]
    elif match := re.fullmatch(rf"(?:in )?(.+?)(?:'s)? {_TOPIC}", q):
        city = match[1]
    else:
        return None
    city = city.strip(" ,.").removesuffix("'s")
    if city in (
        "",
        "here",
        "there",
        "outside",
        "me",
        "my area",
        "my city",
        "my location",
        "my current location",
        "where i am",
        "around me",
        "your area",
    ):
        return "error", CITY_PROMPT
    if re.search(
        r"\b(?:love|hate|explain|discuss|describe|meaning|prefer|understand|learn|affects|changes|does|good|bad|nice|beautiful|terrible|great|define)\b",
        city,
    ):
        return None
    if (
        len(city) > 80
        or len(city.split()) > 6
        or re.search(
            r"\b(?:i|you|we|my|me|is|what|why|how|tell|explain|means|the|and|or|will|causes|cause|can|please|to|like|in|for|about|next|week)\b",
            city,
        )
        or not all(c.isalpha() or c in " '-.," for c in city)
    ):
        return None
    return ("forecast" if future or q.startswith("forecast") else "weather"), city
