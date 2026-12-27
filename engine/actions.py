"""Parse only the current user's explicit request. No model or history input."""

import re
from weather_intent import weather_intent
from everyday_intent import everyday_intent

NUMBERS = dict(
    zip(
        "one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty".split(),
        range(1, 21),
    )
)
NUMBERS.update(thirty=30, forty=40, fifty=50, sixty=60, a=1, an=1)


def request_text(text):
    text = " ".join(text.lower().replace("’", "'").strip(" .!?,").split())
    text = re.sub(
        r"^(?:(?:hello|hi|hey|okay|ok|my ?me|please|just|kindly|(?:can|could|would|will) you) ){1,6}",
        "",
        text,
    )
    return re.sub(r"(?: (?:please|for me|thanks|thank you))+$", "", text)


def action(text):
    q = request_text(text)
    if re.search(r"\b(?:do not|don't|dont|never|not|instead of|rather than)\b", q):
        return None
    if result := weather_intent(q):
        if result[0] != "web" or (
            len(result[1]) <= 120
            and all(c.isalnum() or c in " '-.," for c in result[1])
        ):
            return result
        return "error", "Try a shorter search with simple words."
    q = re.sub(
        r"^(?:remind me in|give me|put (?:a )?timer for) (?=(?:[a-z]+|\d+) (?:second|minute|hour)s?$)",
        "set a timer for ",
        q,
    )
    q = re.sub(
        r"^(?:look up|search for) (.+) on the internet$", r"look online for \1", q
    )
    pick = re.fullmatch(
        r"(?:select|choose|highlight|open|show me) (?:the )?(first|second|third|fourth|fifth|[1-5]) (?:result|one|option)",
        q,
    )
    if pick:
        ordinal = pick[1]
        return "highlight", ordinal if ordinal.isdigit() else str(
            "first second third fourth fifth".split().index(ordinal) + 1
        )
    if q in (
        "cancel timer",
        "stop timer",
        "cancel the timer",
        "stop the timer",
        "cancel my timer",
        "stop my timer",
    ):
        return "timer", "cancel"
    if q in (
        "how much time is left",
        "check timer",
        "show timer",
        "show my timer",
        "time left",
        "how much time is left on my timer",
    ):
        return "timer", "status"
    timer = re.fullmatch(
        r"(?:(?:set|start) (?:a |an )?)?(?:timer (?:for )?)?([a-z]+|\d{1,5})[ -](seconds?|minutes?|hours?)(?: timer)?",
        q,
    )
    if timer and ("timer" in q or q.startswith(("set ", "start "))):
        value = int(timer[1]) if timer[1].isdigit() else NUMBERS.get(timer[1], 0)
        seconds = value * dict(s=1, m=60, h=3600)[timer[2][0]]
        return (
            ("timer", str(seconds))
            if 1 <= seconds <= 86400
            else ("error", "Use a timer between one second and one day.")
        )
    if q in ("set a timer", "start a timer", "timer"):
        return "error", "Try set a timer for five minutes."
    patterns = [
        (
            "instant",
            r"(?:ask duck ?duck ?go(?: about)?|search duck ?duck ?go for|instant answer for|define online) (.+)",
        ),
        (
            "news",
            r"(?:find |show me |search for )?(?:the )?(?:latest )?news (?:about|on|for) (.+)",
        ),
        (
            "images",
            r"(?:find |show me |search for )?(?:images|pictures|photos) of (.+)",
        ),
        (
            "maps",
            r"(?:show me directions to|directions to|navigate to|open maps for|find on maps|show me a map of|map of) (.+)",
        ),
        (
            "youtube",
            r"(?:search (?:on )?(?:youtube|you tube|you to) for|play (?:on )?(?:youtube|you tube|you to)(?: for)?) (.+)",
        ),
        ("youtube", r"(?:play|find|search for) (.+) (?:on|in) (?:youtube|you tube)"),
        (
            "web",
            r"(?:google|search (?:the )?(?:internet|web|google) for|look online for) (.+)",
        ),
        ("search", r"(?:search for|look up|search wikipedia for|wikipedia) (.+)"),
    ]
    for kind, pattern in patterns:
        match = re.fullmatch(pattern, q)
        if match:
            result = kind, match[1].strip()
            break
    else:
        result = everyday_intent(q)
    if result:
        kind, query = result
        if not 0 < len(query) <= 120 or not all(
            c.isalnum() or c in " '-.," for c in query
        ):
            return "error", "Try a shorter search with simple words."
        return result
    return None
