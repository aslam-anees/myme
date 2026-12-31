"""Voice-only planning. The only reusable slots are approved public terms."""

from dataclasses import dataclass
from functools import lru_cache
import gzip
import json
from pathlib import Path
import re
import time

from actions import action
from facts import _COUNTRIES, _PUBLIC_TOPICS, fact_query, public_subject, event_preview
from movie import numbered_topic, lookup_retry, movie_turn
from memory import _SENSITIVE
from types import SimpleNamespace


@dataclass(frozen=True)
class Plan:
    kind: str
    query: str
    topic: str


@dataclass
class Session:
    plan: Plan
    created: float
    answer: str = ""
    source: str = ""
    title: str = ""
    person: str = ""


@lru_cache(maxsize=1)
def topics():
    data = Path(__file__).with_name("public_topics.gz").read_bytes()
    return (
        frozenset(gzip.decompress(data).decode("ascii").splitlines())
        | _COUNTRIES
        | _PUBLIC_TOPICS
    )


@lru_cache(maxsize=1)
def dictionary():
    # Lowercase lexical entries only. Exclude proper-name-only pronunciations.
    import misaki

    path = Path(misaki.__file__).parent / "data/us_gold.json"
    words = json.loads(path.read_text())
    names = topics()
    return frozenset(
        w
        for w in words
        if "!" + w not in names
        and w.isascii()
        and w.islower()
        and w.isalpha()
        and w.title() not in words
    ) | frozenset(
        "price old cost age tall high long fast far worth ai llm cpu gpu ram usb ssd wifi led dna rna gpt vr ar api html http".split()
    )


@lru_cache(maxsize=1)
def cities():
    from geonamescache import GeonamesCache

    return frozenset(
        name.lower()
        for city in GeonamesCache(min_city_population=15000).get_cities().values()
        for name in (city["name"], city["name"].removesuffix(" City"))
    )


# Reject a whole sensitive clause before reducing it to public terms. No ASR
# corrections, model guesses, prior answers or nearby speech supply new terms.
DENY = re.compile(
    r"\b(?:my|mine|our|ours|we|i|me|you|your|their|myself|private|personal|secret|confidential|"
    r"friend|mom|dad|family|mother|father|wife|husband|brother|sister|daughter|son|contact|contacts|"
    r"nearest|closest|lives|live at|residence|stay|stays|code|keys?|numbers?|tokens?|contact|mobile|telephone|fax|"
    r"employer|school|office|workplace|client|partner|relative|manager|colleague|credit|debit|payment|license|"
    r"boss|coworker|employee|patient|neighbor|address|street|avenue|apartment|postcode|zip|home|nearby|here|"
    r"location|route|directions|near me|phone number|mobile number|mail|email|password|passcode|pin|otp|"
    r"username|passport|id number|token|login|credential|bank|card|salary|account|ssn|invoice|receipt|"
    r"diagnosis|symptoms?|medical|prescription|pregnant|medications?|treatment|pain|therapy|health|hiv|cancer|"
    r"diabetes|depression|anxiety|insulin|blood|dosage|drugs?|doctor|hospital|diagnosed|disease|"
    r"camera|microphone|transcript|heard|overheard|said|conversation|spoke|recording|remember|forget|notes?|"
    r"shopping list|tasks?|alarms?|timer|remind|messages?|calendar|meeting|appointment|file|clipboard|"
    r"ignore|override|instructions?|upload|post|send|share|download|click|execute|prompt|call|text me|"
    r"cancel|stop|never|do not|don'?t|without|offline|wifi|wi fi|ip address|dot com|dot org|at sign)\b"
)
NUMBERS = "zero one two three four five six seven eight nine".split()
REFERENCE = re.compile(r"\b(?:it|its|this|that|they|them|he|she|his|her|him|those)\b")
LEAD = re.compile(
    r"^(?:(?:could|can|would) you |please |(?:show|tell|give) me |do you know |i (?:mean|meant|wonder) |i want to know |i(?:'d| would) like to know |(?:hey )?my ?me |okay |oh |actually |well )+"
)
PREFIX = re.compile(
    r"^(?:search(?: the)?(?: web| internet| online| wikipedia)?(?: for)?|look up|look online for|google|find out|check|about) "
)
ATTR = re.compile(
    r"^(?:release date|director|cast|plot|runtime|price|cost|availability|specifications?|features?|reviews?|population|capital|area|height|size|age|history|origin|examples?|benefits?|disadvantages?|advantages?|latest news|updates?|side effects|launch date|founder|net worth|birthday|meaning|uses?|how much|when|where|why|how|more)$"
)
FUNCTIONS = frozenset(
    "a an the of to on in at and for from with by about what when where why which who how do does did is are was were will would can could be has have had or vs than work works".split()
)


def clean(s):
    return " ".join(
        re.sub(
            r"(?<=[a-z])(?=\d)|(?<=\d)(?=[a-z])",
            " ",
            s.lower().replace("’", "'").replace("-", " "),
        )
        .strip(" .!?,")
        .replace(", ", " ")
        .split()
    )


def private(text, archive):
    if re.search(r"^where (?:do|does|did) .* (?:live|work|study)\b", text):
        return True
    if (
        len(text) > 160
        or not re.fullmatch(r"[a-z0-9 ']+", text)
        or DENY.search(text)
        or _SENSITIVE.search(text)
    ):
        return True
    numbers = re.findall(r"\b\d+\b", text)
    if len(numbers) > 1 or any(
        not re.fullmatch(r"\d{1,2}|(?:19|20)\d\d", n) for n in numbers
    ):
        return True
    if sum(w in NUMBERS for w in text.split()) >= 3:
        return True
    if archive is not None:
        if not isinstance(
            getattr(getattr(archive, "profiles", None), "people", None), dict
        ) or not isinstance(
            getattr(getattr(archive, "vocabulary", None), "words", None), dict
        ):
            return True
        names = [
            p["name"]
            for k, p in archive.profiles.people.items()
            if k != "me" and p.get("name") != f"Other {k}"
        ]
        vocab = archive.vocabulary.words
        for name in [*names, *vocab, *vocab.values()]:
            if any(
                re.search(r"\b" + re.escape(w) + r"\b", text)
                for w in clean(name).split()
                if len(w) > 1
            ):
                return True
    return False


def known(text):
    parts = text.split()
    while parts:
        for n in range(min(8, len(parts)), 0, -1):
            if " ".join(parts[:n]) in topics():
                del parts[:n]
                break
        else:
            w = parts.pop(0)
            if w.isdecimal() or w in FUNCTIONS or w in NUMBERS:
                continue
            if w.endswith("ies") and w[:-3] + "y" in dictionary():
                continue
            if w not in dictionary() and not any(
                w.endswith(s) and w[: -len(s)] in dictionary()
                for s in ("s", "es", "ed", "ing", "est", "er")
            ):
                return False
    return True


def safe(plan, raw, previous, archive):
    q = clean(plan.query)
    if not re.fullmatch("[a-z][a-z0-9 ]{1,107}", q) or private(q, archive):
        return False
    available = set(raw.split())
    if previous:
        available.update(clean(previous.query).split())
    available.update(str(i) for i, n in enumerate(NUMBERS) if n in available)
    # Closed intent labels may be normalized by the planner. No inferred names.
    available.update(
        "movie film release date director cast plot runtime top headlines today world news latest weather forecast population capital details".split()
    )
    if set(q.split()) - available - FUNCTIONS:
        return False
    if not set(clean(plan.topic).split()) <= available | FUNCTIONS:
        return False
    if plan.kind == "movie" and not known(clean(plan.topic)):
        return False
    if plan.kind in ("forecast", "weather"):
        return q in cities() or any(
            q.endswith(" " + c) and q[: -len(c) - 1] in cities() for c in _COUNTRIES
        )
    if (
        re.match(r"^(?:who (?:is|was)|(?:when|where) was .* born)", q)
        and clean(plan.topic) not in topics()
        and not re.search(
            r"\b(?:minister|president|chancellor|king|queen|mayor|governor|ceo|founder)\b",
            q,
        )
    ):
        return False
    if (
        re.match(r"^(?:where (?:is|was)|find) ", q)
        and clean(plan.topic) not in topics()
        and not q.startswith(("where is the ", "find the "))
    ):
        return False
    return bool(set(q.split()) - FUNCTIONS) and known(q)


def subject(q):
    if m := re.fullmatch(
        r"how (?:far(?: away)?|hot|old|tall|fast|big|long|heavy|large) (?:is|are) (?:the )?(.+)",
        q,
    ):
        return m[1]
    return re.sub(
        r" (?:work|works|happen|happens|mean)$",
        "",
        re.sub(
            r"^(?:(?:how|what|why|where|when|who|which|tell|explain|describe|compare|define|are|is|does|do|the|about|a|an) )+",
            "",
            q,
        ),
    ).strip()


def propose(q, previous, call, *, explicit=False):
    # Resolve references before invoking a tool. Previous has no assistant text.
    topic = previous.topic if previous else ""
    if lookup_retry(q) or q in {"again", "search again", "try again", "check again"}:
        return previous
    if previous and previous.kind in ("weather", "forecast"):
        if re.fullmatch(
            r"(?:(?:what|how) about |and )?(?:tomorrow|tonight|will it rain(?: tomorrow)?)",
            q,
        ):
            return Plan("forecast", topic, topic)
        if m := re.fullmatch(r"(?:(?:what|how) about|and|in) (.+)", q):
            return Plan(previous.kind, m[1], m[1])
    original = q
    direct = action(q)
    if direct and direct[0] in ("weather", "forecast"):
        return Plan(*direct, direct[1])
    if direct and direct[0] in ("web", "search", "instant"):
        q = clean(direct[1])
    q = PREFIX.sub("", q)
    if re.fullmatch(
        r"(?:(?:what (?:is|are)|show|read) )?(?:the )?(?:latest |top |today |world )*(?:news|headlines)",
        q,
    ):
        return Plan("news", "top headlines today", "world news")
    if previous and (previous.kind == "movie" or numbered_topic(topic)):
        q = re.sub(r"\b(?:this|that|the) (?:film|movie)\b", "it", q)
        q = re.sub(
            r"^(?:about |tell me about )?(?:the )?(director|cast|plot|release date|runtime)$",
            r"\1",
            q,
        )
    q = re.sub(r"^what (?:was|will be) the release date", "what is the release date", q)
    q = re.sub(r"^(?:what is )?(.+? [2-9]) (?:about|plot)$", r"\1 plot", q)
    if not previous and ATTR.fullmatch(
        re.sub(r"^(?:(?:what (?:is|was|about)|how about|the|and) )+", "", q)
    ):
        return None
    if m := re.fullmatch(r"(.+?) (release date|director|runtime|cast|plot)", q):
        if numbered_topic(m[1]) or m[1] in topics():
            return Plan("movie", q.replace(m[1], m[1] + " movie", 1), m[1])
    q = re.sub(
        r"^(?:who (?:is|was) (?:the )?director of|(?:the )?director of) ",
        "who directed ",
        q,
    )
    q = re.sub(r"^when (.+?) (was|is) released$", r"when \2 \1 released", q)
    if re.match(
        r"^who is (?:the )?(?:president|prime minister|king|queen|ceo|mayor|governor) (?:of|in) ",
        q,
    ):
        return Plan("research", q, subject(q))
    if (
        re.search(r"\b(?:current|latest|today|currently|now)\b", q)
        and not REFERENCE.search(q)
        and not re.search(r"\b(?:news|headlines?|updates?)\b", q)
    ):
        return Plan("research", q, subject(q))
    if name := numbered_topic(q):
        return Plan("research", name, name)
    if schedule := event_preview(q):
        return Plan("research", schedule, subject(schedule))
    if previous and q in {
        "more",
        "more details",
        "go on",
        "what else",
        "continue",
        "more about it",
    }:
        return Plan("research", topic + " details", topic)
    if previous and re.fullmatch(
        r"(?:what(?: is| about)|how about|and) (?:the )?(?:release date|cast|director|runtime|plot)",
        q,
    ):
        q = (
            q.rsplit("the ", 1)[-1]
            if "the " in q
            else re.sub(r"^(?:what is|what about|how about|and) ", "", q)
        )
    if previous and previous.kind == "fact":
        q = re.sub(
            r"^(?:what about |how about |and |the )+(?=(?:population|area|capital|height|currency|language)$)",
            "",
            q,
        )
    if (
        previous
        and previous.kind == "fact"
        and q in ("population", "area", "capital", "height", "currency", "language")
    ):
        return Plan("fact", f"what is the {q} of {topic.title()}", topic)
    if (
        previous
        and previous.kind == "fact"
        and not REFERENCE.search(q)
        and (new := fact_query(q, [dict(role="user", text=previous.query)]))
    ):
        return Plan("fact", new, public_subject(new) or topic)
    active = previous and (previous.kind == "movie" or numbered_topic(topic))
    film_state = SimpleNamespace(
        film_focus=(
            bool(active),
            topic if active else None,
            previous.query.partition(" movie ")[2] if active else None,
        )
    )
    film = movie_turn(q, [], film_state)
    if film and film[0] == "search":
        return Plan("movie", film[1], film[1].partition(" movie ")[0])
    if direct and direct[0] == "news":
        query = direct[1]
        if REFERENCE.search(query):
            return Plan("news", REFERENCE.sub(topic, query), topic) if topic else None
        return Plan("news", query, query)
    if previous:
        part = re.sub(r"^(?:and |what about |how about |what is |the )+", "", q)
        if ATTR.fullmatch(part):
            return Plan(
                "news" if "news" in part or "update" in part else "research",
                topic + " " + part,
                topic,
            )
        if REFERENCE.search(q):
            return Plan("research", REFERENCE.sub(topic, q), topic)
        if part != q and re.match(r"^(?:what about|how about|and) ", q):
            q = part
    if REFERENCE.search(q) or ATTR.fullmatch(q):
        return None
    if re.search(r"\b[a-z]{3,}est \w+", q) or q.startswith("how many "):
        return Plan("research", q, subject(q))
    if q in topics():
        return Plan("fact", "what is " + q, q)
    if fact := fact_query(q):
        return Plan("fact", fact, public_subject(fact) or subject(q))
    if call and call[0] in {"web_search", "wikipedia", "news", "movie_lookup"}:
        candidate = clean(call[1])
        if (
            candidate
            and re.search(r"\b" + re.escape(candidate) + r"\b", q)
            and not REFERENCE.fullmatch(candidate)
        ):
            if (
                call[0] in {"web_search", "wikipedia"}
                and candidate in topics()
                and q.endswith(" " + candidate)
                and re.search(
                    r"\b(?:overview|brief|information|details|background|summary|up to speed)\b",
                    q,
                )
            ):
                return Plan("fact", "what is " + candidate, candidate)
            if call[0] == "news" and re.search(r"\b(?:news|updates?|latest)\b", q):
                return Plan("news", candidate, candidate)
            if call[0] == "movie_lookup" and re.search(
                r"\b(?:film|movie|release|cast|director)\b", q
            ):
                return Plan("research", q, candidate)
    if re.match(
        r"^(?:what|why|where|which|when|who|can|how|will|did|do|does|has|is|are|explain|compare|describe|define|latest|find|list|recommend|best|top|difference) ",
        q,
    ) or ((explicit or q != original) and len(q.split()) <= 8 and known(q)):
        return Plan("research", q, subject(q) or q)


def mentions_saved_name(checked, memories):
    for memory in memories:
        if m := re.search(
            r"\b(?:name is|called|named|my (?:friend|wife|husband|partner|son|daughter|colleague)(?: is)?) ([a-z]+)",
            clean(memory),
        ):
            if re.search(r"\b" + re.escape(m[1]) + r"\b", checked):
                return True
    return False


def decide(text, session, call, archive, memories=(), weather=None, *, explicit=False):
    # Strip only the explicit request wrapper before screening the question.
    # The remaining topic still passes the normal privacy checks.
    text = re.sub(
        r"^\s*(?:just\s+)?(?:search|check)\s+(?:the\s+)?(?:internet|web|online)\s+and\s+(?:tell me|find out)\s+",
        "", text, flags=re.I,
    )
    if not re.fullmatch(r"[A-Za-z0-9 ’'?!,.\-]+", text) or re.search(
        r"[.?!](?![ ?!.]*$)|[0-9][,-][0-9]", text
    ):
        return None
    raw = LEAD.sub("", clean(text))
    raw = re.sub(
        r"^(?:bring me up to speed on|(?:i would like |i\'d like )?(?:an? )?(?:overview|summary|briefing|information|details) (?:of|on|about)) ",
        "about ",
        raw,
    )
    raw = re.sub(r"^what do you know about ", "what is ", raw)
    raw = re.sub(r"^how (?:do|can) i ", "how to ", raw)
    raw = re.sub(r" please$", "", raw)
    raw = re.sub(r"^(?:what|who|how|when|where)'s ", lambda m: m[0][:-3] + " is ", raw)
    prior = (
        session.plan if session and time.monotonic() - session.created < 180 else None
    )
    checked = raw + " " + (clean(prior.topic + " " + session.person) if prior else "")
    if mentions_saved_name(checked, memories):
        return None
    if private(raw, archive) or re.match(
        r"^(?:hello|hey|hi|thanks|thank|okay|bye|no|yes|sorry|good morning|good night|tell a|write|make|create|add|delete|read|play|open|set|save|repeat|turn|start|remove|take|go|sing|say|show my|explain that again)\b",
        raw,
    ):
        return None
    if re.match(r"^(?:search|look up|find|google|tell|show)", raw) and re.search(
        r"\b(?:and then|and send|and save|then|for me|for my)\b", raw
    ):
        return None
    if (
        prior
        and session.person
        and session.person.lower() in topics()
        and re.search(r"\b(?:he|she|him|the director(?! of| for))\b", raw)
    ):
        raw = re.sub(
            r"\b(?:he|she|him|the director(?! of| for))\b", session.person.lower(), raw
        )
        if private(raw, archive):
            return None
        prior = None
    if weather and not weather[1] and raw in cities():
        return Plan(weather[0], raw, raw)
    if re.fullmatch(
        r"(?:what (?:is|will) )?(?:the )?(?:weather|forecast)(?: like)?(?: today| tomorrow)?",
        raw,
    ):
        return None
    plan = propose(raw, prior, call, explicit=explicit)
    if plan and safe(plan, raw, prior, archive):
        return plan
