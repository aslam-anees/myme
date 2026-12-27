"""Answer public questions using linked Wikidata claims and Wikipedia summaries."""

import datetime
from decimal import Decimal, InvalidOperation
import json
import re
import urllib.parse
import urllib.request

try:
    from .online import wiki
except ImportError:
    from online import wiki


def _key(s):
    return " ".join(s.casefold().split())


def _get(url, limit):
    raise PermissionError("External queries disabled")


def _summary(title):
    path = urllib.parse.quote(title.replace(" ", "_"), safe="")
    return _get("https://en.wikipedia.org/api/rest_v1/page/summary/" + path, 200_000)


def _item(item):
    return _get(
        f"https://www.wikidata.org/wiki/Special:EntityData/{item}.json", 5_000_000
    )["entities"][item]


def _claims(item, prop, cache, read=None):
    def load(ident):
        if ident not in cache:
            if len(cache) >= 4:
                raise ValueError("Linked item limit reached")
            if read is None:
                cache[ident] = _item(ident)
            else:
                if not re.fullmatch(r"Q[0-9]{1,12}",ident):
                    raise ValueError("Invalid item identifier")
                with read(f"https://www.wikidata.org/wiki/Special:EntityData/{ident}.json") as stream:
                    cache[ident]=json.loads(stream.read(5000000))["entities"][ident]
        return cache[ident]

    if not re.fullmatch(r"Q\d+", item):
        return []
    claims = load(item).get("claims", {}).get(prop, [])
    claims = [
        c
        for c in claims
        if c.get("rank") != "deprecated" and "datavalue" in c.get("mainsnak", {})
    ]
    # Exclude ended claims and future claims. This matters for former capitals.
    today = datetime.datetime.now(datetime.timezone.utc).strftime("+%Y-%m-%dT%H:%M:%S")

    def times(claim, qualifier):
        return [
            q.get("datavalue", {}).get("value", {}).get("time", "")
            for q in claim.get("qualifiers", {}).get(qualifier, [])
        ]

    claims = [
        c
        for c in claims
        if not times(c, "P582") and not any(t > today for t in times(c, "P580"))
    ]
    if not claims:
        return []
    if prop == "P1082":
        claims = [
            c for c in claims
            if not any(t > today for t in times(c, "P585"))
        ]
        if not claims:
            return []
        claims = [max(claims, key=lambda c: max(times(c, "P585"), default=""))]
    else:
        preferred = [c for c in claims if c.get("rank") == "preferred"]
        claims = preferred or claims
        if prop == "P36" and len(claims) > 1 and not preferred:
            starts = [max(times(c, "P580"), default="") for c in claims]
            latest = max(starts)
            if latest:
                claims = [c for c, start in zip(claims, starts) if start == latest]
            else:
                # Multiple undated capitals cannot be safely resolved here.
                return []
    values = []
    truncated = len(claims) > 3 and all(
        "id" in c["mainsnak"]["datavalue"]["value"]
        for c in claims
        if isinstance(c["mainsnak"]["datavalue"]["value"], dict)
    )
    for claim in claims[:3] if truncated else claims:
        value = claim["mainsnak"]["datavalue"]["value"]
        if isinstance(value, dict) and "id" in value:
            ident = value["id"]
            if not re.fullmatch(r"Q\d+", ident):
                continue
            value = load(ident).get("labels", {}).get("en", {}).get("value")
        if value is not None:
            values.append((value, max(times(claim, "P585"), default="")))
    if truncated:
        values.append((None, "more"))
    return values


def fact_answer(query, read=None):
    """Accept a canonical English question and return display hits."""
    def summary_for(title):
        if read is None:
            return _summary(title)
        path = urllib.parse.quote(title.replace(" ", "_"),safe="")
        with read("https://en.wikipedia.org/api/rest_v1/page/summary/"+path) as stream:
            return json.loads(stream.read(200000))

    q = query.strip().rstrip("?.! ")
    patterns = [
        (
            "metric",
            r"what (?:is|are) the (capital|population|area|size|height|length|currency|language|languages|official language|diameter|mass|age|speed|orbit|largest city|national anthem|national flag) of (.+)",
        ),
        ("born", r"when was (.+?) born"),
        ("birthplace", r"where was (.+?) born"),
        ("location", r"where (?:is|are) (.+)"),
        ("measure", r"how (tall|high|old|big|large|far|heavy|fast|long) is (.+)"),
        ("creator", r"who (invented|discovered|created|developed|wrote|founded) (.+)"),
        ("definition", r"(?:what (?:is|are)|who (?:is|was)) (.+)"),
    ]
    metric = None
    for kind, pattern in patterns:
        m = re.fullmatch(pattern, q, re.I)
        if m:
            if kind in ("metric", "measure", "creator"):
                metric, entity = m[1].lower(), m[2].strip()
            else:
                entity = m[1].strip()
            break
    else:
        return []
    fail = [
        dict(
            page=0,
            title=entity,
            body=(f"I heard {entity}. Could you spell the name for me?"
                  if q.lower().startswith(("who is ", "who was "))
                  else f"I couldn't verify the answer for {entity}. Can you clarify the question?"),
            source="",
        )
    ]
    if not 1 <= len(entity) <= 100 or not all(
        c.isalnum() or c in " '.-," for c in entity
    ):
        return fail
    props = {
        "capital": "P36",
        "population": "P1082",
        "currency": "P38",
        "language": "P37",
        "languages": "P37",
        "official language": "P37",
        "area": "P2046",
        "height": "P2048",
        "diameter": "P2386",
        "mass": "P2067",
        "length": "P2043",
        "national anthem": "P85",
        "national flag": "P163",
        "tall": "P2048",
        "high": "P2048",
        "heavy": "P2067",
        "long": "P2043",
        "invented": "P61",
        "discovered": "P61",
        "wrote": "P50",
        "created": "P170",
        "developed": "P178",
        "founded": "P112",
    }
    prop = props.get(metric)
    if kind in ("metric", "measure", "creator") and not prop:
        return fail
    if kind == "born":
        prop = "P569"
    elif kind == "birthplace":
        prop = "P19"
    try:
        lookup = re.sub(r"^the\s+", "", entity, flags=re.I)
        # Spoken titles often capitalize conjunctions.
        lookup = re.sub(
            r"\b(And|Of|The|In|To|For|A|An)\b", lambda m: m[0].lower(), lookup
        )
        try:
            summary = summary_for(lookup)
            if summary.get("type") != "standard" or _key(summary["title"]) != _key(
                lookup
            ):
                raise ValueError("Different title")
        except (OSError, ValueError, KeyError):
            hits = wiki({"query": lookup}, read=read) if read is not None else wiki({"query": lookup})
            exact = [h for h in hits if _key(h["title"]) == _key(lookup)]
            qualified = [
                h
                for h in hits
                if _key(re.sub(r" \([^)]*\)$", "", h["title"])) == _key(lookup)
            ]
            selected = exact or qualified
            if len(selected) != 1 or "disambiguation" in selected[0]["title"].lower():
                return fail
            summary = summary_for(selected[0]["title"])
            if summary.get("type") != "standard" or _key(summary["title"]) != _key(
                selected[0]["title"]
            ):
                return fail
        title = summary["title"]
        body = re.sub(r"\([^()]*\)", "", summary.get("extract", ""))
        sentences = re.split(
            r"(?<![A-Z]\.)(?<=[.!?])\s+(?=[A-Z])", " ".join(body.split())
        )

        def result(line, source, measure=None):
            hit = dict(page=0, title=title, body=line[:650], source=source)
            if source == "Wikidata" and re.fullmatch(r"Q[0-9]{1,12}", summary.get("wikibase_item", "")):
                hit["url"] = "https://www.wikidata.org/wiki/" + summary["wikibase_item"]
            if measure is not None:
                hit["measure"] = measure
            detail = next(
                (
                    s
                    for s in sentences[1:5]
                    if 35 <= len(s) < 300
                    and _key(s) not in _key(line)
                    and not s.startswith(("It ", "Its "))
                ),
                None,
            )
            if detail:
                hit["detail"] = detail
            return [hit]

        if kind == "definition":
            if sentences and re.search(
                r"\b(?:is|was|are|were|refers to)\b", sentences[0], re.I
            ):
                return result(sentences[0], "Wikipedia")
            return fail
        cache = {}
        item = summary.get("wikibase_item", "")
        if kind == "location":
            values = []
            for location_prop in ("P131", "P276", "P17", "P30"):
                values = [
                    (v, d) for v, d in _claims(item, location_prop, cache, read)
                    if isinstance(v, str) and _key(v) != _key(title)
                ]
                if values:
                    break
        else:
            values = _claims(item, prop, cache, read)
            if not values and metric in ("height", "tall", "high"):
                values = _claims(item, "P2044", cache, read)
                if values:
                    metric = "elevation"
        if not values:
            return fail
        value, date = values[0]
        if kind == "born" and isinstance(value, dict):
            match = re.match(r"\+(\d{4})-(\d\d)-(\d\d)T", value.get("time", ""))
            if match and value.get("precision", 0) >= 11:
                day = datetime.date(*map(int, match.groups()))
                return result(
                    f"{title} was born on {day.strftime('%B')} {day.day}, {day.year}.",
                    "Wikidata",
                )
            return fail
        if isinstance(value, str):
            names = list(dict.fromkeys(v for v, _ in values if isinstance(v, str)))
            joined = ", ".join(names)
            if any(v is None and d == "more" for v, d in values):
                joined += " and others"
            if kind == "location":
                return result(f"{title} is located in {joined}.", "Wikidata")
            if kind == "birthplace":
                return result(f"{title} was born in {joined}.", "Wikidata")
            if metric == "capital":
                return result(f"The capital of {title} is {joined}.", "Wikidata")
            if metric in ("language", "languages", "official language"):
                return result(
                    f"The official language{'s' if len(names) > 1 else ''} of {title}: {joined}.",
                    "Wikidata",
                )
            if metric == "currency":
                return result(f"The currency of {title} is {joined}.", "Wikidata")
            if metric == "wrote":
                return result(f"{title} was written by {joined}.", "Wikidata")
            if kind == "creator":
                verb = {"invented": "invented", "discovered": "discovered",
                        "created": "created", "developed": "developed",
                        "founded": "founded"}[metric]
                return result(f"{title} was {verb} by {joined}.", "Wikidata")
            if metric in ("national anthem", "national flag"):
                return result(f"The {metric} of {title} is {joined}.", "Wikidata")
        if isinstance(value, dict) and "amount" in value:
            try:
                amount = Decimal(value["amount"])
            except InvalidOperation:
                return fail
            if not amount.is_finite() or amount <= 0:
                return fail
            def spoken(number):
                return format(number, ",f").rstrip("0").rstrip(".") if number % 1 else format(number, ",.0f")
            if metric == "population":
                year = re.match(r"\+(\d{4})-", date)
                suffix = f" in {year[1]}" if year else ""
                return result(
                    f"The population of {title} was {spoken(amount)}{suffix} according to Wikidata.",
                    "Wikidata",
                    dict(property="population", unit="people", value=float(amount),
                         year=int(year[1]) if year else None),
                )
            unit = value.get("unit", "").rsplit("/", 1)[-1]
            length_units = {"Q11573": Decimal(1), "Q174728": Decimal("0.01"),
                            "Q3710": Decimal("0.3048")}
            if metric in ("height", "tall", "high", "elevation", "length", "long", "diameter") and unit in length_units:
                amount *= length_units[unit]
                label = "elevation" if metric == "elevation" else "height" if metric in ("height", "tall", "high") else "length" if metric in ("length", "long") else "diameter"
                measure = dict(property="height", unit="meters", value=float(amount), year=None) if label == "height" else None
                return result(f"The {label} of {title} is {spoken(amount)} meters.", "Wikidata", measure)
            if metric == "area" and unit in ("Q712226", "Q25343"):
                if unit == "Q25343":
                    amount /= Decimal(1000000)
                return result(f"The area of {title} is {spoken(amount)} square kilometers.",
                              "Wikidata", dict(property="area", unit="square kilometers", value=float(amount), year=None))
            if metric in ("mass", "heavy") and unit == "Q11570":
                return result(f"The mass of {title} is {spoken(amount)} kilograms.", "Wikidata")
        return fail
    except (OSError, ValueError, KeyError, IndexError, TypeError):
        return fail
