"""Short-lived public lookup state. Never feed a source back into prompts or tools."""

from dataclasses import dataclass
import json
import math
import re

from facts import fact_query, needs_confirmation, same_subject, fallback_web
from reader import excerpt


def after_dismissal(text):
    """Only split a clear topic change, never strip a negation or tool command."""
    return re.sub(
        r"^(?:(?:okay|ok|well|oh)[,.! ]+)?(?:leave (?:it|that)(?: part)?|never mind|nevermind|"
        r"skip that|moving on|anyway|new question|stop(?=[.!?,]| do you know ))[,.!? ]+(?:now )?"
        r"(?=(?:do you know )?(?:when |who |what |how |where |why |which ))",
        "", text.strip(), flags=re.I,
    )


def spoken_repeat(source, question):
    """Keep dates and qualifiers intact. Shorten only a single dated sentence."""
    match = re.fullmatch(
        r"(.+?) was released (in [A-Za-z ]{2,48}) on ([A-Z][a-z]+ \d{1,2}, \d{4})\.",
        source.body,
    )
    if not match or match[1] != source.title:
        return source.body
    title, territory, date = match.groups()
    if re.match(r"^(?:oh )?i mean(?:t)? ", question):
        return f"Got it, {title}. It came out {territory} on {date}."
    return f"{date}, {territory}."



_UNITS = {"population": "people", "area": "square kilometers", "height": "meters"}


def _measure(raw, source):
    if source.lower() != "wikidata" or not isinstance(raw, dict):
        return None
    prop, unit, value, year = (raw.get(k) for k in ("property", "unit", "value", "year"))
    if not isinstance(prop, str) or _UNITS.get(prop) != unit or not unit:
        return None
    if type(value) not in (int, float) or not math.isfinite(value) or not 0 < value <= 1e15:
        return None
    if year is not None and (type(year) is not int or not 1 <= year <= 9999):
        return None
    return (prop, unit, value, year)


def _number(n):
    return f"{n:,.2f}".rstrip("0").rstrip(".")


@dataclass
class Fact:
    query: str
    title: str = ""
    source: str = ""
    body: str = ""
    detail: str = ""
    measure: tuple | None = None
    previous: tuple | None = None
    comparison: str = ""

    def read(self, payload):
        hit = json.loads(payload)
        self.measure = None
        self.comparison = ""
        self.body = excerpt(hit["body"])
        self.title = hit["title"][:100]
        self.source = hit["source"][:60]
        self.measure = _measure(hit.get("measure"), self.source)
        if self.source and hit.get("detail"):
            self.detail = excerpt(hit["detail"])
        return self.body

    def compare(self, q):
        q = q.replace("’", "'").strip(" .?!").lower()
        requests = {
            "which has more people": "population", "which is more populous": "population",
            "which has the larger population": "population",
            "which is taller": "height", "which is higher": "height",
            "which is bigger": "area", "which is larger": "area",
            "how much bigger": "area", "how much taller": "height",
            "how much higher": "height", "how much more": None,
            "what's the difference": None, "what is the difference": None,
            "compare them": None, "compare the two": None, "how do they compare": None,
        }
        if q not in requests:
            return None
        if not self.previous or not self.measure or not self.source:
            return "I need comparable figures for both subjects first."
        title, previous = self.previous
        prop, unit, value, year = self.measure
        pprop, punit, pvalue, pyear = previous
        if prop != pprop or unit != punit or (requests[q] and requests[q] != prop):
            return "I don't have comparable figures for that question."
        if title.casefold() == self.title.casefold():
            return "Those figures are for the same subject."
        if value == pvalue:
            lead = "The figures are equal"
        else:
            larger = self.title if value > pvalue else title
            lead = f"{larger} has the larger figure"
        def dated(t, v, y):
            return f"{t} {_number(v)} {unit}" + (f" ({y})" if y else " (year unavailable)")
        self.comparison = (f"{lead}. {dated(title, pvalue, pyear)} and "
                           f"{dated(self.title, value, year)}. "
                           f"The difference is {_number(abs(value - pvalue))} {unit}.")
        return self.comparison

    def attribution(self, q):
        if q in {
            "source",
            "what's your source",
            "what is your source",
            "how do you know",
            "where did you get that",
            "where did you get that from",
            "where did you find that",
            "where did you read that",
            "what's the source",
            "what is the source",
        }:
            if not self.source:
                return "I haven't verified that yet."
            return f"I used {self.source} for {self.title}."

    def followup(self, q):
        comparison = self.compare(q)
        if comparison:
            return comparison
        if source := self.attribution(q):
            return source
        if q in {
            "more",
            "go on",
            "tell me more",
            "what else",
            "keep going",
            "continue",
            "tell me more about it",
            "tell me more about that",
        }:
            if not self.source:
                return "I haven't found a reliable answer yet."
            return self.detail or "That's all I could verify from this source."
        if repeat_request(q):
            return self.comparison or self.body or "I haven't finished checking that yet."


def repeat_request(q):
    return q in {
        "repeat",
        "repeat that",
        "say that again",
        "say it again",
        "what did you say",
        "repeat the answer",
        "repeat your answer",
        "one more time",
        "read that again",
    }


def offline_capital(raw, prior, lead):
    query = fact_query(raw, [{"role":"user","text":prior.query}] if prior else [])
    if not query or not query.startswith("what is the capital of "):
        return None
    name = query.removeprefix("what is the capital of ").casefold()
    try:
        from geonamescache import GeonamesCache
        countries = GeonamesCache().get_countries().values()
    except (ImportError, OSError, ValueError):
        return "I couldn't verify that offline."
    for country in countries:
        if country["name"].casefold() == name and country["capital"]:
            body = f"GeoNames lists {country['capital']} as the capital of {country['name']}."
            if lead is not None:
                lead.fact = Fact(query,title=country["name"],source="GeoNames",body=body)
            return body
    return "I couldn't verify that offline."


def fact_route(raw, prior, retry, online, lead):
    history = [{"role": "user", "text": prior.query}] if prior else []
    # After a missed name accept dictated letters, keeping the original
    # question and requiring confirmation for the newly spelled identity.
    if prior and not prior.source and prior.query.startswith(("who is ", "who was ")):
        letters = raw.lower().strip(" .?!").replace("’", "'")
        letters = re.sub(r"^(?:it is|it's|i mean|i meant|spelled)[, ]+", "", letters)
        groups = re.split(r"[, ]+space[, ]+|, +", letters)
        if len(groups) <= 4 and all(
            re.fullmatch(r"[a-z](?:[ .-]+[a-z]){1,23}", part) for part in groups
        ):
            raw = "I meant " + " ".join(re.sub("[^a-z]", "", part) for part in groups)
    query = prior.query if prior and retry else fact_query(raw, history)
    if not query:
        web = fallback_web(raw)
        if not web:
            return None
        if not online:
            return "reply", "Internet is off for private queries. I can only search locally."
        return "web", web
    if not online:
        return "reply", "Internet is off for private queries. I can only search locally."
    # Permission for a specific subject never covers a different name.
    approved = prior and prior.source and same_subject(prior.query, query)
    confirm = needs_confirmation(query) and not approved
    if lead is not None:
        previous = (prior.title, prior.measure) if prior and prior.title and prior.measure else None
        lead.fact = Fact(query, previous=previous)
    return ("fact-confirm" if confirm else "fact"), query
