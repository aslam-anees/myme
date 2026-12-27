"""Local parsing of factual questions. Queries still require the caller's privacy gate."""

import re

_PRIVATE = re.compile(
    r"\b(?:my|our|your|his|her|their|mine|ours|yourself|myself|someone|somebody|"
    r"private|personal|phone|address|email|password|contact|friend|mother|father|wife|husband|"
    r"boss|secret|secrets|token|credentials|login|account|medical|medicine|medication|"
    r"diagnosis|symptoms|disease|health|cancer|hiv|therapy|pregnant|mental|diabetes|depression|anxiety|insulin|blood|dosage|prescription|drug|drugs|pain|"
    r"device|router|wifi|wi-fi|network|ip|ssid|hostname|computer|laptop|server|"
    r"search|online|internet|offline|browse|browsing|lookup|look up|"
    r"weather|today|tomorrow|yesterday|now|current|time)\b"
)
_METRICS = r"capital|population|area|size|height|length|currency|language|languages|diameter|mass|age|speed|orbit|official language|largest city|national anthem|national flag"
# Country names from tzdb iso3166.tab, public domain (Arthur David Olson).
_COUNTRIES = frozenset(
    """andorra|united arab emirates|afghanistan|anguilla|albania|armenia|angola|antarctica|argentina|austria|australia|aruba|azerbaijan|barbados|bangladesh|belgium|burkina faso|bulgaria|bahrain|burundi|benin|st barthelemy|bermuda|brunei|bolivia|caribbean nl|brazil|bahamas|bhutan|bouvet island|botswana|belarus|belize|canada|switzerland|cook islands|chile|cameroon|china|colombia|costa rica|cuba|cape verde|christmas island|cyprus|czech republic|germany|djibouti|denmark|dominica|dominican republic|algeria|ecuador|estonia|egypt|western sahara|eritrea|spain|ethiopia|finland|fiji|falkland islands|micronesia|faroe islands|france|gabon|grenada|georgia|french guiana|guernsey|ghana|gibraltar|greenland|gambia|guinea|guadeloupe|equatorial guinea|greece|guatemala|guam|guinea-bissau|guyana|hong kong|honduras|croatia|haiti|hungary|indonesia|ireland|israel|isle of man|india|british indian ocean territory|iraq|iran|iceland|italy|jersey|jamaica|jordan|japan|kenya|kyrgyzstan|cambodia|kiribati|comoros|kuwait|cayman islands|kazakhstan|laos|lebanon|st lucia|liechtenstein|sri lanka|liberia|lesotho|lithuania|luxembourg|latvia|libya|morocco|monaco|moldova|montenegro|madagascar|marshall islands|north macedonia|mali|mongolia|macau|northern mariana islands|martinique|mauritania|montserrat|malta|mauritius|maldives|malawi|mexico|malaysia|mozambique|namibia|new caledonia|niger|norfolk island|nigeria|nicaragua|netherlands|norway|nepal|nauru|niue|new zealand|oman|panama|peru|french polynesia|papua new guinea|philippines|pakistan|poland|pitcairn|puerto rico|palestine|portugal|palau|paraguay|qatar|romania|serbia|russia|rwanda|saudi arabia|solomon islands|seychelles|sudan|sweden|singapore|st helena|slovenia|slovakia|sierra leone|san marino|senegal|somalia|suriname|south sudan|el salvador|syria|chad|togo|thailand|tajikistan|tokelau|east timor|turkmenistan|tunisia|tonga|turkey|tuvalu|taiwan|tanzania|ukraine|uganda|us minor outlying islands|united states|uruguay|uzbekistan|vatican city|st vincent|venezuela|vietnam|vanuatu|yemen|mayotte|south africa|zambia|zimbabwe|usa|uk|united kingdom|south korea|north korea|russia|czech republic|turkey""".split(
        "|"
    )
)
# A small set of unambiguously public subject matter can bypass confirmation.
_PUBLIC_TOPICS = frozenset(
    (
        "photosynthesis",
        "gravity",
        "general relativity",
        "special relativity",
        "relativity",
        "quantum mechanics",
        "quantum physics",
        "black holes",
        "black hole",
        "dark matter",
        "dark energy",
        "electricity",
        "magnetism",
        "atoms",
        "atom",
        "molecules",
        "molecule",
        "dna",
        "rna",
        "cells",
        "cell",
        "mitochondria",
        "evolution",
        "natural selection",
        "ecosystems",
        "ecosystem",
        "climate change",
        "global warming",
        "solar energy",
        "artificial intelligence",
        "machine learning",
        "deep learning",
        "neural networks",
        "algorithm",
        "quantum computing",
        "robotics",
        "water cycle",
        "periodic table",
        "hydrogen",
        "oxygen",
        "carbon",
        "helium",
        "water",
        "pi",
        "calculus",
        "algebra",
        "geometry",
        "prime numbers",
        "pythagorean theorem",
        "fibonacci sequence",
        "solar system",
        "the solar system",
        "universe",
        "the universe",
        "big bang",
    )
)


def _clean(text):
    s = " ".join(text.lower().replace("’", "'").split()).strip()
    s = re.sub(r"[?!.]+$", "", s).strip()
    s = re.sub(r"^oh[,!. ]+(?=(?:(?:no|sorry|actually)[, ]+)?i mean(?:t)? )", "", s)
    s = re.sub(
        r"^(?:(?:no,? |actually,? |sorry,? )?i meant |(?:no,? |actually,? |sorry,? )?i mean )",
        "what about ",
        s,
    )
    s = re.sub(r"^(?:(?:please|okay|ok|so|well|hey|actually)[, ]+)+", "", s)
    s = re.sub(r"^tell me about ", "what is ", s)
    s = re.sub(
        r"^(?:(?:can|could|would) you (?:please )?tell me |tell me |do you know )",
        "",
        s,
    )
    s = re.sub(
        r"^(?:what do you know about |tell me about |tell me who |tell me what )",
        lambda m: "who " if "who" in m[0] else "what is ",
        s,
    )
    s = re.sub(
        r"^what(?:'s| is) ([a-z -]+)'s (" + _METRICS + r")$", r"what is the \2 of \1", s
    )
    s = re.sub(
        r"^i wonder (?:what|who) ", lambda m: "what " if "what" in m[0] else "who ", s
    )
    s = re.sub(r" please$", "", s)
    return (
        s.replace("what's ", "what is ")
        .replace("who's ", "who is ")
        .replace("how's ", "how is ")
    )


def _entity(raw, antecedent=None, title=False):
    raw = raw.strip()
    if raw in ("he", "she", "it", "they", "him", "her", "that", "this"):
        raw = antecedent or ""
    if not re.fullmatch(r"[a-z][a-z' -]{1,64}", raw) or len(raw.split()) > 6:
        return None
    if raw in {
        "thanks",
        "thank you",
        "stop",
        "what else",
        "else",
        "okay",
        "yes",
        "no",
        "never mind",
        "nevermind",
        "cancel",
        "continue",
        "more",
        "what now",
    }:
        return None
    checked = re.sub(r"\band\b", "", raw) if title else raw
    if _PRIVATE.search(raw) or re.search(
        r"\b(?:i|you|we|he|she|it|they|is|was|are|were|am|do|does|did|and|or|but|if|because|"
        r"with|from|at|in|to|for|about|this|that|please|tell|know|want|need|called|named|born|"
        r"work|works|instructions|ignore|send|share|access|using|use|without|never|plus|minus|times|divided|multiplied|equals|calculate)\b",
        checked,
    ):
        return None
    return raw


def _display(raw):
    if raw in _PUBLIC_TOPICS:
        return raw
    return raw.title()


def _parse(s, antecedent=None, person=False):
    if not s or _PRIVATE.search(s):
        return None, None
    if re.search(r"\b(?:he|she|him|her)\b", s) and not person:
        return None, None

    def result(prefix, raw, suffix=""):
        e = _entity(raw, antecedent, title=prefix == "who wrote ")
        return (prefix + _display(e) + suffix, e) if e else (None, None)

    m = re.fullmatch(r"where (?:is|are) (.+)", s)
    if m:
        return result("where is ", m[1])
    m = re.fullmatch(r"who (is|was) (.+)", s)
    if m:
        return result("who " + m[1] + " ", m[2])
    m = re.fullmatch(r"(when|where) was (.+) born", s)
    if m:
        return result(m[1] + " was ", m[2], " born")
    m = re.fullmatch(r"what (?:is|are|was|were) the (" + _METRICS + r") of (.+)", s)
    if m:
        return result("what is the " + m[1] + " of ", m[2])
    m = re.fullmatch(r"what (?:is|are) (?:its|their) (" + _METRICS + r")", s)
    if m and antecedent:
        return result("what is the " + m[1] + " of ", antecedent)
    m = re.fullmatch(r"how many (?:people|persons) (?:live|are there) in (.+)", s)
    if m:
        return result("what is the population of ", m[1])
    m = re.fullmatch(
        r"how (tall|old|big|large|far|heavy|fast|long|high) (?:is|was|are) (.+)", s
    )
    if m:
        return result("how " + m[1] + " is ", m[2])
    m = re.fullmatch(
        r"who (invented|discovered|created|developed|wrote|founded) (.+)", s
    )
    if m:
        return result("who " + m[1] + " ", m[2])
    m = re.fullmatch(r"what (?:is|are|was|were) (.+)", s)
    if m:
        return result("what is ", m[1])
    return None, None


def fact_query(text, history=()):
    """Return a canonical public query or None. Only the last user turn supplies context."""
    s = _clean(text)
    previous = ""
    for msg in reversed(list(history)[-8:]):
        if msg.get("role") == "user":
            previous = _clean(msg.get("text", ""))
            break
    prior_query, prior_entity = _parse(previous)
    person = bool(
        prior_query
        and prior_query.startswith(("who is ", "who was ", "when was ", "where was "))
    )
    m = re.fullmatch(r"(?:what|how) about (.+)|and (.+)", s)
    if m and prior_query and prior_entity:
        replacement = _entity(m[1] or m[2])
        if replacement:
            candidate = previous.replace(prior_entity, replacement)
            return _parse(candidate)[0]
        return None
    if (
        re.fullmatch(r"[a-z][a-z' -]{1,64}", s)
        and not re.match(
            r"^(?:what|who|when|where|how|why|no|yes|i|it|its|tell|please)\b", s
        )
        and prior_query
        and prior_entity
        and text.strip().endswith("?")
    ):
        replacement = _entity(s)
        if replacement:
            return _parse(previous.replace(prior_entity, replacement))[0]
    return _parse(s, prior_entity, person)[0]


def needs_confirmation(query):
    """Require opt-in for everything except a recognized public science topic."""
    if not query:
        return True
    q = _clean(query)
    m = re.fullmatch(r"what is (.+)", q)
    if m and m[1] in _PUBLIC_TOPICS:
        return False
    country = re.fullmatch(
        r"(?:what is the (?:capital|population|area|currency|language|languages|official language|largest city|national anthem|national flag) of |where is )(.+)",
        q,
    )
    return not (country and country[1] in _COUNTRIES)


def same_subject(previous, query):
    """Compare subjects of canonical queries after a successful lookup."""
    if not previous or not query:
        return False
    _, a = _parse(_clean(previous))
    _, b = _parse(_clean(query))
    return bool(a and b and a == b)


def event_preview(text):
    """Recognize public schedules without sending arbitrary speech or history."""
    q = _clean(text).replace("when's ", "when is ")
    q = re.sub(r"^find (?:out )?(?=when )", "", q)
    if len(q) > 100 or _PRIVATE.search(q):
        return None
    match = re.fullmatch(
        r"(?:when (?:is|are|was|were|will|does|do|did)|"
        r"what (?:date|day) (?:is|was|will)|"
        r"what is (?:the )?(?:schedule|date|release date) (?:of|for)) "
        r"(.+?)(?: (?:be |going to be |going to )?(?:held|happen|happening|"
        r"scheduled|take place|taking place|begin|start|starting|end|"
        r"released|release|releasing|come out|coming out))?", q
    )
    if not match:
        return None
    subject = match[1]
    if not re.search(
        r"\b(?:cup|olympics|games|tournament|championships?|league|finals?|"
        r"festival|concert|conference|election|event|match|race|grand prix|"
        r"super bowl|awards|ramadan|eid|iphone|ipad|ios|android|playstation|xbox|game|album|software|console)\b",
        subject,
    ):
        return None
    # Accept edition years and version numbers, never arbitrary digit strings.
    words = " ".join(re.sub(r"\b(?:19\d\d|20\d\d|\d{1,2})\b", "", subject).split())
    if not _entity(words) or re.search(
        r"\b(?:don't|dont|not|no|never|cancel|stop|home|family|me|us|salary|bank|school)\b",
        words,
    ):
        return None
    return q


def fallback_web(text):
    """Return a bounded public-looking question for a user-confirmed web preview."""
    q = _clean(text)
    # Allow 'current' only in the public office template below.
    office = re.fullmatch(
        r"who is (?:the )?current (president|prime minister|king|queen|"
        r"chancellor|governor|mayor) of (.+)", q
    )
    checked = q.replace("current ", "", 1) if office else q
    if not q or len(q) > 100 or _PRIVATE.search(checked):
        return None
    if re.search(
        r"\b(?:not|never|no|don't|dont|can't|cannot|without|ignore|secret|"
        r"salary|income|bank|financial|credit|social security|address|"
        r"location|tracking|track|locate|medical|hospital|diagnosis|"
        r"weapon|weapons|gun|guns|rifle|bomb|explosive|ammunition|"
        r"plus|minus|times|divided|multiplied|equals|calculate)\b", checked
    ):
        return None
    patterns = (
        r"who is (?:the )?current (?:president|prime minister|king|queen|chancellor|governor|mayor) of (.+)",
        r"who won (.+)",
        r"how many (?:moons|planets|continents|countries|states|oceans) (?:does|do) (.+) have",
        r"which (?:is|are) (?:the )?(?:largest|smallest|highest|lowest|longest|tallest|oldest|fastest) [a-z ]+ (?:in|of) (.+)",
        r"when did (.+) happen",
        r"when (?:did|was) (.+) (?:start|begin|end|founded|established)",
        r"why (?:is|are|does|do) (.+)",
    )
    for pattern in patterns:
        m = re.fullmatch(pattern, q)
        if m and _entity(m[1]):
            # Reject clauses that can carry instructions or personal information.
            if re.search(r"\b(?:send|share|tell|show|find|me|us|password|home|family|children|born|or|and)\b", m[1]):
                return None
            return q
    return None


def update_topic(text):
    """Strip conversational wording before previewing a news search."""
    match = re.fullmatch(
        r"(?:(?:what is |give me |show me )?(?:the )?latest (?:updates?|information) "
        r"(?:on|about|for)|any (?:updates?|news) (?:on|about)|what is the latest on) "
        r"(.+?)(?: today| right now)?", _clean(text)
    )
    if match and not re.search(r"\b(?:no|not|cancel|stop|me|us|home|family)\b", match[1]):
        return _entity(match[1])


def public_terms(text):
    """Bound automatic voice searches to a single non-personal clause."""
    q = _clean(text)
    return bool(
        re.fullmatch(r"[a-z0-9][a-z0-9 '.-]{1,119}", q)
        and not _PRIVATE.search(re.sub(r"\b(?:today|current|now|tomorrow)\b", "", q))
        and not re.search(
            r"\d{5}|\b(?:i|me|we|us|you|he|she|someone|people here|home|family|nearby|"
            r"heard|remember|forget|said|spoke|conversation|bank|pin|passcode|salary|"
            r"stop|cancel|don't|dont|never|not|ignore|send|share)\b", q)
    )


def public_subject(query):
    """Recover the subject from the validated query, never from a provider."""
    return _parse(_clean(query))[1]


def public_question(text, topic=None):
    """Resolve references only against a public query from this voice session."""
    q = _clean(text)
    if not public_terms(q):
        return None
    if topic:
        if not public_terms(topic):
            return None
        if re.search(r"\b(?:it|its|that|this|they|them|those)\b", q):
            query = re.sub(r"\b(?:it|its|that|this|they|them|those)\b", lambda _: topic, q)
        elif re.match(r"^(?:what about|how about|and) ", q):
            query = topic + " " + q.split(" ", 2)[-1]
        elif len(q.split()) <= 4 and not re.match(
            r"^(?:who|when|where|what|why|which|how|is|are|do|does|did|can|will|explain|describe|compare|hello|hi|thanks|yes|no|okay|bye)\b", q
        ):
            query = topic + " " + q
        else:
            return None
        return query if len(query) <= 120 else None
    if re.match(r"^(?:how|why|which|what|where|when|does|do|did|can|will|is|are|explain|describe|compare) ", q) and len(q.split()) >= 3:
        return q
