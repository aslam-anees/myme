"""Additional direct requests using the existing device action protocol."""

import re

from facts import update_topic


def everyday_intent(q):
    if q in (
        "how long on the timer",
        "how long is left on my timer",
        "check how much time is left",
        "how much time is remaining",
        "how much time is left on the timer",
        "how much longer on my timer",
    ):
        return "timer", "status"
    if q in (
        "turn off the timer",
        "make the timer stop",
        "stop my countdown",
        "cancel the countdown",
    ):
        return "timer", "cancel"
    if q in (
        "what is the current time",
        "what's the current time",
        "what is the current date",
        "what's the current date",
    ):
        return None
    if q in (
        "latest news",
        "the latest news",
        "what's the latest news",
        "what are today's headlines",
        "give me the news",
        "tell me the news",
        "what's in the news today",
    ):
        return "news", "top headlines today"
    if topic := update_topic(q):
        return "news", topic
    for kind, pattern in (
        (
            "news",
            r"(?:(?:what's|what is) happening (?:with|in)|catch me up on|what's new with|(?:give me |tell me |what's |what is )?(?:the )?(?:latest )?(?:news|headlines) (?:about|in|on|from|for)) (.+)",
        ),
        (
            "maps",
            r"(?:take me to|how do (?:i|we) get to|show me how to get to|get directions to|give me directions to) (.+)",
        ),
        (
            "youtube",
            r"(?:put on|pull up|play me|show me|watch) (.+) on (?:youtube|you tube)",
        ),
        (
            "web",
            r"(?:find out|check online for|search online for|search the web about|look up online|search up) (.+)",
        ),
        (
            "web",
            r"((?:what's|what is|who won|how much is) (?:the )?(?:current|latest|live) (?:price|score|exchange rate|stock price|headlines|updates?) .+)",
        ),
        (
            "web",
            r"((?:what(?:'s| is)|how much is) .+ (?:stock price|price today|score today|exchange rate))",
        ),
    ):
        match = re.fullmatch(pattern, q)
        if match:
            return kind, match[1].strip()
    return None
