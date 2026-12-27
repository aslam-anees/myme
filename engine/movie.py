"""Resolve short movie conversations without sending conversation history online."""

import re

from facts import _PRIVATE
from dialogue import after_dismissal


def _clean(text):
    text = " ".join(
        text.lower().replace("’", "'").replace(", ", " ").strip(" .!?,").split()
    )
    # Speech recognition often inserts sentence boundaries between corrections.
    text = re.sub(r"[.!?,:]+\s*", " ", text).strip()
    text = re.sub(r"^(?:(?:oh|wait|sorry|actually|well)\s+)+", "", text)
    text = re.sub(
        r"^(?:no )?(?:(?:i )?ask(?:ed)?|i mean|i meant|i was asking|what i mean is)\s+",
        "",
        text,
    )
    text = re.sub(r"\breleasinn?\b'?", "releasing", text)
    return text


_NUMBERS = dict(zip("two three four five six seven eight nine".split(), "23456789"))


def _sequel(text):
    text = re.sub(r"(?<=[a-z])-?([2-9])s?$", r" \1", text)
    return re.sub(
        r" (two|three|four|five|six|seven|eight|nine)$",
        lambda m: " " + _NUMBERS[m[1]],
        text,
    )


def _title(text):
    text = _clean(text)
    text = re.sub(r"^(?:it's|it is|its|the movie is|movie is|called) ", "", text)
    text = re.sub(r" (?:the movie|movie|film)$", "", text)
    text = re.sub(r"^(?:the )?(?:film|movie) ", "", text)
    text = re.sub(r"(?<=[a-z])-?([2-9])s?$", r" \1", text)
    # Join a spelled correction, e.g. “I meant H-A-L-O two”.
    text = re.sub(
        r"^(?:[a-z][ -]){2,}[a-z](?= |$)", lambda m: re.sub(r"[ -]", "", m[0]), text
    )
    # Limit bare titles to short, title-shaped replies in an established movie exchange.
    if not re.fullmatch(r"[a-z0-9][a-z0-9 '\-]{0,58}", text):
        return None
    if (
        _PRIVATE.search(text)
        or re.search(r"\d{5,}", text)
        or len(text.split()) > 7
        or re.search(
            r"\b(?:i|my|me|we|our|you|your|it|is|was|were|are|when|what|who|why|how|"
            r"tomorrow|today|yesterday|going|want|check|tell|please|private|address|"
            r"his|her|their|your|mine|personal|salary|medical|patient|password|pin|secret|token|remember|forget|email|phone|bank|account|key|yes|no|okay|ok|thanks|thank|there|here)\b",
            text,
        )
    ):
        return None
    return _sequel(text).title()


def _outing(text):
    return bool(
        re.fullmatch(
            r"(?:i'm|im|i am|we're|we are) (?:going|heading) (?:to )?(?:(?:watch|see) )?(?:(?:the|a) )?"
            r"(?:movie|movies|cinema|theater|theatre)(?: (?:tomorrow|tonight|today|this weekend))?",
            text,
        )
    )


_ASIDE = re.compile(
    r"(?:i'm|im|i am) (?:going to|gonna|about to) (?:check|look (?:it |that )?up)"
    r"(?: (?:it|that|(?:the )?internet|online))?(?: by the way)?"
)
_RETRY = re.compile(
    r"(?:now )?(?:please )?(?:(?:can|could|would) you |you (?:have to|need to|should|must) )?"
    r"(?:check (?:it|that|again|(?:the )?internet|online)|look (?:it|that) up|try again)"
    r"(?: (?:online|again|on the internet|please))?"
)
_QUESTIONS = (
    (r"(?:is|was) (.+?) (?:already )?(?:released|out)(?: yet)?", "release date"),
    (
        r"(?:has|had) (.+?) (?:already )?(?:been )?(?:released|come out)(?: yet)?",
        "release date",
    ),
    (
        r"(.+?) (?:is|was|has been) (?:already )?(?:released|out)(?: yet)?",
        "release date",
    ),
    (
        r"when (?:was|is|will|did|does) (.+?) (?:be |get )?(?:released|releasing|release|come out|coming out)",
        "release date",
    ),
    (r"(?:what is|what's|whats) (?:the )?release date (?:of|for) (.+)", "release date"),
    (r"who (?:directed|is directing|directs) (.+)", "director"),
    (r"who (?:stars in|starred in|is in) (.+)", "cast"),
    (r"(?:what is|what's) the (?:runtime|running time) (?:of|for) (.+)", "runtime"),
)
_FOLLOWUPS = {
    "director": (
        "who was the director",
        "who is the director",
        "who's the director",
        "who was its director",
        "who is its director",
        "who was the director of it",
        "who was director",
    ),
    "release date": (
        "what's its release date",
        "what is its release date",
        "what's the release date",
        "what is the release date",
        "release date",
        "releasing",
        "released",
        "coming out",
        "when is it coming",
        "when does it release",
        "when it release",
        "when will it release",
        "when is it out",
    ),
    "plot": (
        "tell me more",
        "more information",
        "give me some information",
        "tell me about it",
        "give me some information about it",
        "what's it about",
        "what is it about",
    ),
    "cast": ("who's in it",),
    "runtime": ("how long is it", "what's the runtime"),
}


def lookup_retry(text):
    return bool(_RETRY.fullmatch(_clean(text)))


_VIEWING = (
    r"(?:(?:i'm|im|i am|we're|we are) (?:planning|going|hoping) to |i want to )"
    r"(?:watch|see) "
)


def viewing_release(q):
    match = re.fullmatch(
        _VIEWING + r"(.+?) (?:and )?when (?:(?:will|does|is) )?it "
        r"(?:be )?(?:release[ds]?|releasing|come out|coming out)",
        _clean(q),
    )
    return _title(match[1]) if match else None


def _question(q, active):
    if name := viewing_release(q):
        return name, "release date"
    q = re.sub(r"^(?:no[, ]+)?(?:i asked|i was asking|i meant|i want to know) ", "", q)
    q = re.sub(
        r"^(?:now )?(?:just |please )?(?:(?:can|could|would) you |you (?:have to|need to) )?"
        r"(?:check(?: online| (?:the )?internet)?|look up|search(?: for)?|find(?: out)?|tell me) ",
        "",
        q,
    )
    # Whistle can hear "one was" for "when was" mid-conversation.
    if active and re.fullmatch(r"one was .+ released", q):
        q = "when" + q[3:]
    indirect = q.startswith(("if ", "whether "))
    q = re.sub(r"^(?:if|whether) ", "", q)
    if not (
        active
        or indirect
        or q.startswith(("is ", "was ", "has ", "had ", "when ", "what", "who "))
    ):
        return None
    q = re.sub(r"^when (.+?) (was|is) released$", r"when \2 \1 released", q)
    q = re.sub(r"^when were ", "when was ", q)
    for subject, phrases in _FOLLOWUPS.items():
        if active and (q in phrases or q == subject):
            return None, subject
    for pattern, subject in _QUESTIONS:
        if match := re.fullmatch(pattern, q):
            name = match[1]
            if name in ("it", "that", "the movie", "the film"):
                return (None, subject) if active else None
            # Avoid interpreting everyday availability questions as public titles.
            name = _sequel(name)
            if re.search(
                r"\b(?:game|software|update|version|package|order|payment|results|report|patient|prison|jail|custody|hospital|album|song|book|console|app|document|files?|records?|grades?|test|data)\b",
                name,
            ):
                return None
            if (
                not active
                and not (subject == "release date" and q.startswith("when "))
                and not re.search(r" \d$", name)
                and not re.search(
                    r"\b(?:film|movie|directed|stars|runtime|release date)\b", q
                )
            ):
                return None
            if title := _title(name):
                return title, subject
    return None


def _short_title(name, title):
    """Retain a subtitle or franchise reference within this film exchange."""
    if (
        not name
        or not title
        or len(name) < 4
        or name.lower() in ("part", "movie", "film")
    ):
        return False
    return title.endswith(" " + name) or (
        title.startswith(name + " ") and not re.search(r" [2-9]$", title)
    )


def movie_turn(raw, history, session=None):
    """Replay recent user requests locally. Only a validated title and topic leave."""
    active, title, subject = False, None, None
    originals = [m.get("text", "") for m in history if m.get("role") == "user"]
    # Live sessions retain the resolved title and last requested fact even
    # once the original utterance falls out of the small model context window.
    if session is not None:
        active, title, subject = getattr(session, "film_focus", (False, None, None))
        originals = []
    clarify = getattr(session, "clarify_film", None)
    for original in originals[-4:] + [raw]:
        awaiting_title = clarify == title and title is not None
        clarify = None
        confirm_release = False
        fresh = after_dismissal(original)
        if fresh != original.strip():
            active, title, subject = False, None, None
        q = _clean(fresh)
        correction = bool(
            re.match(
                r"^\s*(?:oh[,.! ]+)?(?:wait|no|sorry|actually|ask|asked|i ask|i asked|i mean|i meant)\b",
                original,
                re.I,
            )
        )
        pending = session is not None and getattr(session, "confirm_release", False)
        if active and correction:
            # A trailing aside belongs to the conversation, never the search term.
            q = re.sub(
                r" (?:(?:but|and) )?(?:i )?(?:just )?(?:looked at it|looked it up|saw it|checked it)$",
                "",
                q,
            )
        result = None
        if _outing(q) or q in ("movie", "movies", "the movie", "cinema"):
            active, title, subject = True, None, None
            result = (
                "reply",
                (
                    "What movie are you going to see?"
                    if _outing(q)
                    else "Which movie are you going to see?"
                ),
            )
        elif re.search(r"\b(?:do not|don't|dont|never|cancel|stop|not)\b", q):
            active, title, subject = False, None, None
        elif (
            active
            and title
            and subject
            and correction
            and (
                _short_title(_title(q), title)
                or (
                    q.startswith(title.split()[0].lower() + " ")
                    and re.fullmatch(r".+ (?:2|two|to) (?:day|the)", q)
                )
            )
        ):
            # "I mean [subtitle]" corrects the current lookup. A digit
            # followed by "day" may be a sequel, so check before choosing.
            if re.search(r" (?:2|two|to) (?:day|the)$", q):
                confirm_release = subject == "release date"
                result = "reply", f"Did you mean {title}?"
            else:
                result = "search", f"{title} movie {subject}"
        elif (
            (partial := re.fullmatch(r"(?:what|one) was (.+?) released", q))
            and not (active and q.startswith("one was "))
            and (name := _title(partial[1]))
        ):
            # An uncertain opening can still carry a topic. Confirm locally.
            active, title, subject = True, name, "release date"
            confirm_release = True
            result = "reply", f"Did you mean the release date for {title}?"
        elif (
            active
            and title
            and subject
            and correction
            and not pending
            and " " not in title
            and _title(q) == title
        ):
            clarify = title
            result = (
                "reply",
                f"Which {title} did you mean? Can you give me the full title?",
            )
        elif (
            active
            and title
            and subject == "release date"
            and (
                unclear := re.fullmatch(
                    r"(?:find |find out )?when (?:was|were|is) (.+?) (?:was|were|is) released",
                    q,
                )
            )
            and _title(unclear[1])
        ):
            # A duplicated auxiliary often accompanies a bad subtitle decode.
            # Don't silently change the film or send a guessed title.
            confirm_release = True
            result = "reply", f"Did you mean the release date for {title}?"
        elif (
            (
                plan := re.fullmatch(
                    _VIEWING + r"(.+?)(?: tonight| tomorrow| this weekend)?", q
                )
            )
            and not re.search(
                r"\b(?:when|where|who|release\w*|coming|watch|friends|family|live|news|videos?|youtube)\b",
                plan[1],
            )
            and (name := _title(plan[1]))
            and (active or re.search(r" [2-9]$|\b(?:movie|film)\b", _sequel(plan[1])))
        ):
            # A pause after the title is not consent to send a lookup.
            active, title, subject = True, name, None
            result = "reply", f"What would you like to know about {title}?"
        elif (
            active
            and title
            and q
            in (
                "any updates",
                "any updates on it",
                "any news about it",
                "what's the latest on it",
                "what is the latest on it",
            )
        ):
            result = "news", title + " movie"
        elif _ASIDE.fullmatch(q):
            result = "reply", "Okay."
        elif (
            active
            and subject
            and (repeated := re.fullmatch(r"(.+?) i want this (.+)", q))
            and (name := _title(repeated[2]))
            and re.search(r"\b" + re.escape(repeated[2]) + r"\b", repeated[1])
        ):
            # A repeated title can survive a noisy first fragment. Keep the
            # requested fact so a subsequent full-title correction can resolve it.
            title = name
            result = "search", f"{title} movie {subject}"
        elif lookup_retry(q):
            if title and subject:
                result = "search", f"{title} movie {subject}"
            elif active:
                result = "reply", "What would you like me to check?"
        elif (
            active
            and title
            and subject
            and re.fullmatch(r"(?:and |what about |how about )(.+)", q)
            and (name := _title(re.sub(r"^(?:and|what about|how about) ", "", q)))
            and re.search(r" [2-9]$", name)
        ):
            title = name
            result = "search", f"{title} movie {subject}"
        elif active and re.fullmatch(
            r"(?:part |number )?(?:[2-9]|two|three|four|five|six)", q
        ):
            if title and re.search(r" [2-9]$", title):
                number = q.split()[-1]
                title = title.rsplit(" ", 1)[0] + " " + _NUMBERS.get(number, number)
                result = (
                    ("search", f"{title} movie {subject}")
                    if subject
                    else ("reply", f"What would you like to know about {title}?")
                )
            else:
                result = "reply", "Which movie do you mean?"
        elif (
            (active or session is not None)
            and (partial := re.fullmatch(r"when (?:is|will|was|does) (.+)", q))
            and re.search(r" [2-9]$", _sequel(partial[1]))
            and (name := _title(partial[1]))
        ):
            # A pause may split “when is [title]” from “releasing?”.
            active, title, subject = True, name, None
            confirm_release = True
            result = "reply", f"Are you asking about the release date of {title}?"
        elif (
            active
            and title
            and q in ("yes", "yeah", "correct", "that's right")
            and pending
        ):
            subject = "release date"
            result = "search", f"{title} movie {subject}"
        elif (
            active
            and title
            and re.fullmatch(
                re.escape(title.split()[-1].lower())
                + r" when (?:was|is) (?:it|that) released",
                q,
            )
        ):
            subject = "release date"
            result = "search", f"{title} movie {subject}"
        elif (
            active
            and title
            and re.fullmatch(r".{1,48} (?:release|released|releasing)", q)
            and not re.search(
                r"\b(?:when|how|was|is|has|will|did|does|were|be|game|software|album|book)\b",
                q,
            )
            and not _PRIVATE.search(q)
            and not re.search(
                r"\b(?:i|you|we|they|he|she|please|check|find|search|tell|look|play|show|send|open|set|remind)\b",
                q,
            )
        ):
            # A clipped release fragment is not a verified person or a new title.
            confirm_release = True
            result = "reply", f"Are you asking when {title} was released?"
        elif question := _question(q, active):
            name, subject = question
            if _short_title(name, title) and not re.search(
                r"\b(?:original|instead|other|different)\b", q
            ):
                name = title
            active, title = True, name or title
            result = (
                ("search", f"{title} movie {subject}")
                if title
                else ("reply", "Which movie do you mean?")
            )
        elif (
            (active or correction or session is not None)
            and (name := numbered_topic(q))
        ):
            # Keep the topic even if the requested attribute comes next turn.
            if not correction:
                subject = None
            active, title = True, name
            result = (
                ("search", f"{title} movie {subject}")
                if subject
                else ("reply", f"What would you like to know about {name}?")
            )
        elif (
            active
            and (
                not title
                or correction
                or (
                    (awaiting_title or (subject and len(title.split()) == 1))
                    and q.endswith(" " + title.lower())
                    and len(q.split()) <= 4
                    and not re.search(
                        r"\b(?:talk|about|like|love|hate|watch|play|saw|read|prefer|discuss|explain)\b",
                        q,
                    )
                )
                or re.fullmatch(r"(?:[a-z][ -]){2,}[a-z](?: [a-z0-9]+)?", q)
                or re.match(r"^(?:it's|it is|its|the movie is|movie is|called) ", q)
            )
            and not re.match(
                r"^(?:set|cancel|start|play|search|find|open|show|stop|call|send|turn|list|read|remind) ",
                q,
            )
            and (name := _title(q))
        ):
            title = name
            result = (
                ("search", f"{title} movie {subject}")
                if subject
                else ("reply", f"What would you like to know about {name}?")
            )
        elif (
            active
            and title
            and subject
            and re.fullmatch(
                r"(?:i mean|i meant|sorry|wait|no|that one|the movie|the other one)", q
            )
        ):
            result = "reply", f"Which title did you mean instead of {title}?"
        else:
            active, title, subject = False, None, None
    if session is not None:
        session.film_focus = (active, title, subject)
        session.confirm_release = confirm_release
        session.clarify_film = clarify
    return result


def numbered_topic(raw):
    """Normalize a spoken sequel or model number without assuming a franchise."""
    q = re.sub(r"^(?:tell me about|what is|what's|what about|how about|about|look up|search for) ", "", _clean(raw))
    if not re.fullmatch(r"[a-z][a-z' -]{0,35} [2-9]", _sequel(q)):
        return None
    if re.search(r"\b(?:set|cancel|start|play|open|timer|volume|page|option|number|select|choose|result|plus|minus|times|divided|call|remind|send|take|turn|read|show|find|stop|channel|alarm|level|track|step|chapter)\b", q):
        return None
    return _title(q)
