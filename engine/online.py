"""Provider parsers. A separate read-only process supplies the HTTPS transport."""

import re
import json
import http.client
from html.parser import HTMLParser
import ipaddress
import socket
import ssl
import sys
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET


def blocked(*args, **kwargs):
    raise PermissionError("External queries disabled")


def wiki(value, *, film=False, read=None):
    if value.get("page"):
        number = int(value["page"])
        params = dict(
            prop="extracts",
            pageids=number,
            exintro=1,
            explaintext=1,
            **({} if value.get("full_intro") else {"exchars": 4000}),
        )
    else:
        query = value["query"].strip()
        if not 0 < len(query) <= 120 or not all(
            c.isalnum() or c in " '.-," for c in query
        ):
            raise ValueError("Bad query")
        if film:
            # Retrieve ranked candidates and introductions together. A second
            # page request is only necessary for an incomplete extract.
            params = dict(generator="search", gsrsearch=query, gsrlimit=5,
                          prop="extracts", exintro=1, explaintext=1, exlimit=5)
        else:
            params = dict(list="search", srsearch=query, srlimit=5, srprop="")
    url = "https://en.wikipedia.org/w/api.php?" + urllib.parse.urlencode(
        dict(action="query", format="json", formatversion=2, **params)
    )
    request = urllib.request.Request(
        url, headers={"User-Agent": "MyMe/0.2 (local voice simulator)"}
    )
    with (read or blocked)(request, timeout=7) as response:
        result = json.loads(response.read(256000 if film else 65536))
    if "error" in result:
        raise ValueError("Wikipedia lookup unavailable")
    result = result.get("query", {})
    if film:
        return [
            dict(title=item["title"][:120], page=int(item["pageid"]), body=item.get("extract", "")[:10000])
            for item in sorted(result.get("pages", []), key=lambda item: item.get("index", 99))
        ]
    if value.get("page"):
        item = result["pages"][0]
        return [
            {
                "title": item["title"][:120],
                "page": 0,
                "body": item.get("extract", "")[:4000],
                "source": "en.wikipedia.org",
            }
        ]
    return [
        {
            "title": item["title"][:90],
            "page": int(item["pageid"]),
            "body": item.get("snippet", "")[:240],
            "source": "en.wikipedia.org",
        }
        for item in result["search"]
    ]


def _similar_series(left, right):
    """A candidate for clarification only. Never silently substitute a title."""
    left, right = left.lower(), right.lower()
    if min(len(left), len(right)) < 4 or left == right:
        return False
    if len(left) == len(right) and sum(a != b for a, b in zip(left, right)) == 1:
        return True

    def sound(word):
        word = re.sub(r"e$", "", word)
        word = re.sub(r"[aeiou]+", "a", word)
        return re.sub(r"[mn]$", "n", word)

    return sound(left) == sound(right)


_MONTH = r"(?:January|February|March|April|May|June|July|August|September|October|November|December)"


def _release_line(name, sentence):
    # Preserve the source's tense, territory and date. Only elide the premiere
    # when the same sentence supplies a single unambiguous year.
    years = set(re.findall(r"\b(?:19|20)\d\d\b", sentence))
    release = re.search(
        rf"\b(was released|is scheduled to be released|will be released)"
        rf"( in (?:the )?[A-Z][A-Za-z ]{{1,42}}?)?"
        rf"(?: by [A-Z][\w .&-]{{1,60}}?)? on ({_MONTH} \d{{1,2}})(?=,|\.|$)",
        sentence,
    )
    if not release or len(years) != 1:
        # Name the match so listeners can spot a different film immediately.
        return re.sub(r"^(?:The film|It) (?=was released|will be released|is scheduled)", lambda _: name + " ", sentence)
    verb, territory, date = release.groups()
    return f"{name} {verb}{territory or ''} on {date}, {next(iter(years))}."


def film_answer(query, read=None):
    """Resolve a public title and extract a sourced sentence, never a model guess."""
    title, _, topic = query.rpartition(" movie ")
    _query(title)
    words = "Zero One Two Three Four Five Six Seven Eight Nine".split()
    romans = ("", "I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX")
    variants = [title]
    numbered = re.search(r"\b([1-9])$", title)
    if numbered:
        n = int(numbered[1])
        prefix = title[: numbered.start()].rstrip()
        variants.extend(
            f"{prefix} {suffix}" for suffix in (f"Part {words[n]}", words[n], romans[n])
        )

    # Search spelling variants because Wikipedia often uses a subtitle or
    # a written-out number for sequels. Prefer exact title matches.
    def key(text):
        return re.sub(r"[^a-z0-9]", "", text.lower())

    exact = {key(v) for v in variants}

    def title_rank(hit):
        name = re.sub(r" \([^)]*film\)$", "", hit["title"])
        if key(name) in exact:
            return 0
        if ":" in name and key(name.split(":", 1)[0]) in exact:
            return 1
        return 2

    def candidates():
        # Stop at the first verified film. Avoid four sequential network
        # searches when the first result already identifies the sequel.
        seen = set()
        alternatives = {}
        queries = [variants[1], title] if numbered else [title]
        for variant in queries:
            hits = wiki({"query": variant + " film"}, film=True, read=read)
            for hit in sorted(hits, key=title_rank):
                if title_rank(hit) < 2 and hit["page"] not in seen:
                    seen.add(hit["page"])
                    yield hit, False
                elif numbered:
                    # Only use series names actually suggested by this public
                    # search. A different installment is never itself an answer.
                    match = re.fullmatch(
                        r"([A-Za-z][A-Za-z' -]{2,40}):? Part ([A-Za-z]+)(?: \(.*film\))?",
                        hit["title"],
                    )
                    if (
                        match
                        and match[2] in words
                        and _similar_series(prefix, match[1])
                    ):
                        alternatives[match[1]] = (
                            hit if match[2] == words[n] else alternatives.get(match[1])
                        )
        if read is None and len(alternatives) == 1:
            series, hit = next(iter(alternatives.items()))
            target = f"{series} Part {words[n]}"
            if hit is None and read is None:
                hit = next(
                    (
                        h
                        for h in wiki({"query": target + " film"}, film=True)
                        if key(re.sub(r" \([^)]*film\)$", "", h["title"]))
                        == key(target)
                    ),
                    None,
                )
            if hit is not None and hit["page"] not in seen:
                yield hit, True

    for hit, alternate in candidates():
        name = re.sub(r" \([^)]*film\)$", "", hit["title"])
        body = hit.get("body") or wiki({"page": hit["page"], "full_intro": True}, read=read)[0]["body"]
        if not re.search(r"\bfilm\b", body[:260], re.I) or re.search(
            r"\bis (?:a |an )?[^.]{0,75}\bvideo game\b", body[:160], re.I
        ):
            continue
        parts = re.split(r"(?<!Bros\.)(?<![A-Z]\.)(?<=[.!?])\s+(?=[A-Z])", body)
        pattern = {
            "overview": r"\bfilm\b",
            "release date": r"\b(?:released?|premiered?|opens?|opening)\b",
            "director": r"directed by",
            "cast": r"\b(?:stars|starring|cast|plays)\b",
            "runtime": r"\d+ minutes",
            "plot": r"\b(?:follows|story|plot|set in|forced to)\b",
        }.get(topic)
        if not pattern:
            raise ValueError("Bad movie topic")
        matches = [s for s in parts if re.search(pattern, s, re.I)]
        if topic == "release date":
            matches = [s for s in matches if re.search(r"\b(?:19|20)\d\d\b", s)]

            def release_rank(sentence):
                explicit = re.search(r"\b(?:released|opens|opening)\b", sentence, re.I)
                date = re.search(
                    r"\b(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2}\b|\b\d{1,2}\s+(?:January|February|March|April|May|June|July|August|September|October|November|December)\b",
                    sentence,
                    re.I,
                )
                return (not bool(explicit), not bool(date))

            matches.sort(key=release_rank)
        summary = (
            matches[0]
            if matches
            else f"I found {name}, but couldn't verify the {topic}."
        )
        if matches and topic == "release date":
            summary = _release_line(name, summary)
        if alternate:
            if not matches:
                continue
            if summary.startswith(name + " "):
                summary = f"If you meant {name}, it {summary[len(name) + 1 :]}"
            else:
                summary = f"If you meant {name}, here's what I found. {summary}"
        return [dict(page=0, title=name, body=summary[:600], source="Wikipedia")]
    return [
        dict(
            page=0,
            title=title,
            body=f"I heard {title}, but couldn't verify that film. Can you say or spell the title again?",
            source="Wikipedia",
        )
    ]


def _query(query):
    if not 0 < len(query) <= 120 or not all(c.isalnum() or c in " '.-," for c in query):
        raise ValueError("Bad query")


def live_search(query, news=False, read=None):
    """Return bounded Bing RSS snippets; never fetch result pages."""
    _query(query)
    endpoint = (
        "https://www.bing.com/news/search" if news else "https://www.bing.com/search"
    )
    url = endpoint + "?" + urllib.parse.urlencode({"q": query, "format": "rss"})
    req = urllib.request.Request(
        url, headers={"User-Agent": "MyMe/0.2 (local voice simulator)"}
    )
    with (read or blocked)(req, timeout=7) as response:
        xml = response.read(65536)
    if read is not None:
        xml = xml.decode("utf-8","strict")
        if "<!DOCTYPE" in xml.upper() or "<!ENTITY" in xml.upper():
            raise ValueError("Unexpected XML declaration")
    root = ET.fromstring(xml)
    hits = []
    seen = set()
    for item in root.findall("./channel/item"):
        if len(hits) >= 5:
            break
        title = (item.findtext("title") or "").strip()
        desc = (item.findtext("description") or "").strip()
        link = (item.findtext("link") or "").strip()
        if title:
            host = urllib.parse.urlsplit(link).hostname or "bing.com"
            if news and host.endswith("bing.com"):
                params = urllib.parse.parse_qs(urllib.parse.urlsplit(link).query)
                link = (params.get("url") or params.get("u") or [link])[0]
                host = urllib.parse.urlsplit(link).hostname or host
            key = (title.casefold(), host)
            if key in seen:
                continue
            seen.add(key)
            hits.append(
                {
                    "title": title[:120],
                    "page": len(hits) + 1,
                    "body": desc[:360],
                    "source": host.removeprefix("www.")[:80],
                    "url": link[:2048],
                }
            )
    return hits


def voice_search(query, news=False):
    """Rank snippets by query overlap, retaining one attributable source."""
    from reader import terms
    keywords = terms(query)
    hits = live_search(query, news)
    ranked = []
    for hit in hits:
        words = set(re.findall(r"\w+", (hit["title"] + " " + hit["body"]).casefold()))
        score = len(keywords & words)
        if score and hit["body"]:
            ranked.append((score, hit))
    if not ranked:
        return []
    hit = max(ranked, key=lambda item: item[0])[1]
    return [dict(page=0, title=hit["title"], body=hit["body"], source=hit["source"])]


class _Readable(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.skip = 0
        self.parts = []
        self.current = []

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "nav", "footer", "header", "noscript"):
            self.skip += 1
        elif not self.skip and tag == "p":
            self.current = []

    def handle_endtag(self, tag):
        if (
            tag in ("script", "style", "nav", "footer", "header", "noscript")
            and self.skip
        ):
            self.skip -= 1
        elif tag == "p" and not self.skip and self.current:
            text = " ".join(" ".join(self.current).split())
            if len(text) >= 35:
                self.parts.append(text)
            self.current = []

    def handle_data(self, data):
        if not self.skip and data.strip():
            self.current.append(data)


def _article_url(value):
    try:
        parsed = urllib.parse.urlsplit(value)
        host = parsed.hostname
        if (
            parsed.scheme.lower() != "https"
            or not host
            or parsed.username is not None
            or parsed.password is not None
            or parsed.port not in (None, 443)
            or (parsed.path and not parsed.path.startswith("/"))
            or len(value) > 2048
        ):
            return None
        host = host.encode("idna").decode("ascii").lower().rstrip(".")
        try:
            ipaddress.ip_address(host)
            return None
        except ValueError:
            pass
        return host, urllib.parse.urlunsplit(
            ("", "", parsed.path or "/", parsed.query, "")
        )
    except (ValueError, UnicodeError):
        return None


def article(value):
    return []


def fetch(host, params, read=None):
    url = host + "?" + urllib.parse.urlencode(params)
    for timeout in (6, 9):
        try:
            with (read or blocked)(url, timeout=timeout) as response:
                return json.loads(response.read(65536))
        except TimeoutError:
            if timeout == 9:
                raise


def instant(query):
    if not 0 < len(query) <= 120 or not all(c.isalnum() or c in " '.-," for c in query):
        raise ValueError("Bad query")
    data = fetch(
        "https://api.duckduckgo.com/",
        dict(q=query, format="json", no_html=1, no_redirect=1),
    )
    text = data.get("Answer") or data.get("AbstractText") or data.get("Definition")
    if not text:
        return []
    source = data.get("AbstractSource") or data.get("DefinitionSource") or "DuckDuckGo"
    return [dict(title=source[:48], body=text[:750], source=source[:48], page=0)]


def weather(city, forecast=False, read=None):
    def download(host, params):
        return fetch(host, params, read)

    if not 1 <= len(city) <= 120 or not all(c.isalnum() or c in " '.-," for c in city):
        raise ValueError("Bad city")
    places = download(
        "https://geocoding-api.open-meteo.com/v1/search", dict(name=city, count=1)
    ).get("results", [])
    if not places:
        # Spoken place names often include a country. Match the suffix
        # against the provider before using a shortened city lookup.
        words = city.replace(",", " ").split()
        for suffix in (1, 2):
            if len(words) <= suffix:
                break
            region = " ".join(words[-suffix:]).casefold()
            candidates = download(
                "https://geocoding-api.open-meteo.com/v1/search",
                dict(name=" ".join(words[:-suffix]), count=5),
            ).get("results", [])
            places = [
                item
                for item in candidates
                if region
                in {
                    str(item.get(key, "")).casefold()
                    for key in ("country", "admin1", "country_code")
                }
            ]
            if places:
                break
    if not places:
        return []
    place = places[0]
    if not (-90<=float(place["latitude"])<=90 and -180<=float(place["longitude"])<=180):
        return []
    if forecast:
        daily = download(
            "https://api.open-meteo.com/v1/forecast",
            dict(
                latitude=float(place["latitude"]),
                longitude=float(place["longitude"]),
                daily="temperature_2m_min,temperature_2m_max,precipitation_probability_max",
                timezone="auto",
                forecast_days=3,
            ),
        )["daily"]
        lines = [f"{place['name']}, {place['country_code']}"]
        spoken = []
        for day, lo, hi, rain in zip(
            daily["time"],
            daily["temperature_2m_min"],
            daily["temperature_2m_max"],
            daily["precipitation_probability_max"],
        ):
            lines.append(f"{day} · {lo} to {hi} °C · Rain {rain}%")
            label = ("Today", "Tomorrow", "The day after tomorrow")[len(spoken)]
            chance = (
                f", with a {rain} percent chance of rain" if rain is not None else ""
            )
            spoken.append(
                f"{label} in {place['name']}, {lo} to {hi} degrees Celsius{chance}."
            )
        return [
            dict(
                title="\n".join(lines),
                page=0,
                body=" ".join(spoken),
                source="Open-Meteo",
            )
        ]
    data = download(
        "https://api.open-meteo.com/v1/forecast",
        dict(
            latitude=float(place["latitude"]),
            longitude=float(place["longitude"]),
            current="temperature_2m,apparent_temperature,wind_speed_10m,precipitation",
            timezone="auto",
        ),
    )
    now = data["current"]
    title = (
        f"{place['name']}, {place['country_code']} · {now['time'][-5:]} local\n"
        f"{now['temperature_2m']} °C · Feels like {now['apparent_temperature']} °C\n"
        f"Wind {now['wind_speed_10m']} km/h\nPrecipitation {now['precipitation']} mm"
    )
    spoken = (
        f"In {place['name']}, it's {now['temperature_2m']} degrees Celsius and feels like {now['apparent_temperature']}. "
        f"Wind is {now['wind_speed_10m']} kilometers per hour, with {now['precipitation']} millimeters of precipitation."
    )
    return [dict(title=title, page=0, body=spoken, source="Open-Meteo")]


if __name__ == "__main__":
    # The display process may run with isolated Python (-I -S).
    import os
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    request = json.load(sys.stdin)
    kind = request.get("kind", "search")
    if kind == "fact":
        from fact_source import fact_answer
        results = fact_answer(request["query"])
        if results and not results[0].get("source") and request["query"].lower().startswith("what is "):
            try:
                results = voice_search(request["query"]) or results
            except (OSError, ValueError, ET.ParseError):
                pass
    elif kind == "movie":
        results = film_answer(request["query"])
    elif kind == "instant":
        results = instant(request["query"])
    elif kind in ("weather", "forecast"):
        results = weather(request["query"], kind == "forecast")
    elif kind == "search":
        results = wiki(request)
    elif kind in ("research", "headlines"):
        results = voice_search(request["query"], kind == "headlines")
    elif kind in ("web", "news"):
        results = live_search(request["query"], kind == "news")
    elif kind == "article":
        results = article(request.get("query", ""))
    else:
        raise ValueError("Unknown provider")
    print(json.dumps(results))
