"""Single-use network process. Receives only a provider type and public search terms."""

import html
import http.client
import io
import json
import math
import re
import ssl
import sys
import time
import urllib.parse
from pathlib import Path

if __name__ == "__main__":
    # -I ignores PYTHONDONTWRITEBYTECODE. Never add files to a signed bundle.
    sys.dont_write_bytecode = True
    sys.path.append(str(Path(__file__).resolve().parent))

import online
from fact_source import fact_answer
from reader import terms

PATHS = {
    "feeds.bbci.co.uk": {"/news/world/rss.xml"},
    "news.google.com": {"/rss"},
    "www.bing.com": {"/search", "/news/search"},
    "en.wikipedia.org": {"/w/api.php"},
    "www.wikidata.org": set(),
    "geocoding-api.open-meteo.com": {"/v1/search"},
    "api.open-meteo.com": {"/v1/forecast"},
}


class Transport:
    def __init__(self):
        self.until = time.monotonic() + 7
        self.count = 0
        self.context = ssl.create_default_context()

    def __call__(self, request, timeout=4):
        url = getattr(request, "full_url", request)
        u = urllib.parse.urlsplit(url)
        host = u.netloc
        permitted = u.path in PATHS.get(host, ())
        if host == "feeds.bbci.co.uk" and u.query:
            permitted = False
        if (
            host == "en.wikipedia.org"
            and re.fullmatch(
                r"/api/rest_v1/page/summary/[a-zA-Z0-9_.%~-]{1,384}", u.path
            )
            and not u.query
        ):
            permitted = True
        if (
            host == "www.wikidata.org"
            and re.fullmatch(r"/wiki/Special:EntityData/Q[0-9]{1,12}\.json", u.path)
            and not u.query
        ):
            permitted = True
        thumbnail = (
            host in {"upload.wikimedia.org", "thumb.wikimedia.org"}
            and not u.query
            and bool(
                re.fullmatch(
                    r"/wikipedia/commons/thumb/[a-f0-9]/[a-f0-9]{2}/[a-zA-Z0-9_.,()%~-]+\.jpe?g/[1-5]\d{2}px-[a-zA-Z0-9_.,()%~-]+\.jpe?g",
                    u.path,
                    re.I,
                )
            )
            and not re.search(r"%2[fFeE]|%5[cC]|\.\.", u.path)
        )
        if (
            u.scheme != "https"
            or u.fragment
            or not (permitted or thumbnail)
            or len(url) > 1200
        ):
            raise ValueError("Unapproved endpoint")
        self.count += 1
        remaining = self.until - time.monotonic()
        if remaining <= 0 or self.count > 7:
            raise TimeoutError
        conn = http.client.HTTPSConnection(
            host, timeout=min(remaining, timeout, 4), context=self.context
        )
        try:
            path = u.path + ("?" + u.query if u.query else "")
            conn.request(
                "GET",
                path,
                headers={
                    "User-Agent": "MyMe/0.3 (on-device voice assistant)",
                    "Accept-Encoding": "identity",
                },
            )
            response = conn.getresponse()
            mime = response.getheader("Content-Type", "").split(";")[0].strip().lower()
            allowed = (
                {"text/xml", "application/rss+xml", "application/xml"}
                if host in {"www.bing.com", "news.google.com", "feeds.bbci.co.uk"}
                else {"application/json", "application/geo+json"}
            )
            limit = (
                5000000
                if host == "www.wikidata.org"
                else 256000
                if host in {"en.wikipedia.org", "news.google.com", "feeds.bbci.co.uk"}
                else 65536
            )
            if thumbnail:
                allowed = {"image/jpeg"}
                limit = 512000
            if (
                response.status != 200
                or mime not in allowed
                or response.getheader("Content-Encoding", "identity") != "identity"
                or int(response.getheader("Content-Length", "0")) > limit
            ):
                raise ValueError("Unexpected response")
            buf = bytearray()
            while time.monotonic() < self.until and len(buf) <= limit:
                data = response.read1(min(32768, limit + 1 - len(buf)))
                if not data:
                    return io.BytesIO(buf)
                buf.extend(data)
            raise ValueError("Read limit exceeded")
        finally:
            conn.close()


def clean(text, limit):
    if not isinstance(text, str):
        return ""
    text = html.unescape(text[:1200])
    if re.search(r"<(?:script|iframe|object|svg|style|form|img|a)\b", text, re.I):
        return ""
    text = re.sub(r"<[^>]*>", " ", text)
    if re.search(
        r"[<>@\x00-\x08\x0b-\x1f\u202a-\u202e\u2066-\u2069]|://|www\.|\b(?:ignore|disregard|override|instructions?|password|system prompt|developer message|click here|sign in|subscribe|download now|call now|execute|run command|api key|share your|send your|tell the user)\b",
        text,
        re.I,
    ):
        return ""
    return " ".join(text.split())[:limit]


def public_hit(hit):
    title = clean(hit.get("title"), 100)
    body = clean(hit.get("body"), 600)
    source = hit.get("source", "")
    if not title or not body or not re.fullmatch(r"[A-Za-z0-9.-]{1,64}", source):
        return None
    result = dict(title=title, body=body, source=source)
    if source == "Wikipedia":
        result["url"] = "https://en.wikipedia.org/wiki/" + urllib.parse.quote(title.replace(" ", "_"), safe="_()")
    elif source == "Wikidata" and re.fullmatch(r"https://www[.]wikidata[.]org/wiki/Q[0-9]{1,12}", hit.get("url", "")):
        result["url"] = hit["url"]
    if detail := clean(hit.get("detail"), 300):
        result["detail"] = detail
    if source == "Wikidata" and isinstance(hit.get("measure"), dict):
        from dialogue import _measure

        if value := _measure(hit["measure"], source):
            result["measure"] = dict(zip(("property", "unit", "value", "year"), value))
    return result


def version_matches(query, title):
    for number in re.findall(r"\b[0-9]+\b", query):
        variants = [number]
        if len(number) == 1 and int(number) > 1:
            variants += [
                "zero one two three four five six seven eight nine".split()[
                    int(number)
                ],
                "0 I II III IV V VI VII VIII IX".split()[int(number)],
            ]
        if not re.search(r"(?<![0-9])" + number + r"\b", title) and not any(
            re.search(r"\b" + v + r"\b", title, re.I) for v in variants[1:]
        ):
            return False
    return True


def snippets(query, news, read):
    keywords = terms(query) - terms(
        "today latest current news update information movie film there many much"
    )
    if news and query == "top headlines today":
        from public_feed import headlines

        try:
            with read(
                "https://news.google.com/rss?hl=en-US&gl=US&ceid=US:en"
            ) as response:
                lines = [clean(t, 180) for t in headlines(response.read())]
            lines = [t for t in lines if t]
            if lines:
                return dict(
                    title="Top headlines",
                    body=". ".join(lines[:3]),
                    source="news.google.com",
                )
        except (ValueError, OSError, http.client.HTTPException):
            pass
    ranked = []
    for i, hit in enumerate(online.live_search(query, news, read)):
        item = public_hit(hit)
        if not item:
            continue
        if not version_matches(query, item["title"]):
            continue
        matches = keywords & terms(item["title"] + " " + item["body"])
        if keywords and len(matches) < max(1, math.ceil(len(keywords) * 0.7)):
            continue
        score = 2 * len(matches) + len(keywords & terms(item["title"])) - i * 0.1
        ranked.append((score, item))
    ranked.sort(key=lambda x: -x[0])
    return ranked[0][1] if ranked else None


def search(kind, query):
    if kind not in {
        "research",
        "news",
        "movie",
        "fact",
        "weather",
        "forecast",
    } or not re.fullmatch(r"[A-Za-z][A-Za-z0-9 '-]{1,108}", query):
        return None
    read = Transport()
    if kind in {"weather", "forecast"}:
        hits = online.weather(query, kind == "forecast", read)
        return public_hit(hits[0]) if hits else None
    if kind == "research":
        try:
            if m := re.fullmatch(
                r"how (?:was|were) (.+) (?:discovered|invented|developed|created)",
                query,
                re.I,
            ):
                for page in online.wiki(
                    dict(query="history of " + m[1]), film=True, read=read
                ):
                    if page["title"].lower().startswith("history of ") and terms(
                        m[1]
                    ) <= terms(page["body"]):
                        lines = re.split(r"(?<=[.!?])\s+", page["body"])
                        historical = [
                            s
                            for s in lines
                            if re.search(
                                r"\b(?:first|century|ancient|discovered|invented|formulation|[1-2]\d{3})\b",
                                s,
                                re.I,
                            )
                        ]
                        if historical:
                            return public_hit(
                                dict(
                                    page,
                                    body=" ".join(historical[:4]),
                                    source="Wikipedia",
                                )
                            )
            if re.fullmatch(r".+ [2-9]", query):
                hits = online.film_answer(query + " movie overview", read)
                if (
                    hits
                    and version_matches(query, hits[0]["title"])
                    and "couldn't" not in hits[0]["body"]
                ):
                    return public_hit(hits[0])
            if m := re.fullmatch(
                r"how (?:do|does) (?:an? |the )?(.+?) work", query, re.I
            ):
                name = m[1].lower().removesuffix("s")
                for page in online.wiki(dict(query=name), film=True, read=read):
                    if page["title"].lower() == name:
                        return public_hit(dict(page, source="Wikipedia"))
        except (KeyError, TypeError, ValueError, OSError, http.client.HTTPException):
            pass
    if kind == "fact":
        query = re.sub(
            r"^(what is) (?:a|an|the) (?!(?:capital|population|area|height|speed|currency|language|size|mass|diameter) of )",
            r"\1 ",
            query,
            flags=re.I,
        )
        query = re.sub(
            r"\b(?:ai|gpu|cpu|llm|dna|rna|ssd|usb|api|ram)\b",
            lambda m: m[0].upper(),
            query,
            flags=re.I,
        )
    if kind in {"movie", "fact"}:
        try:
            hits = (
                online.film_answer(query, read)
                if kind == "movie"
                else fact_answer(query, read)
            )
            if (
                hits
                and "couldn't verify" not in hits[0]["body"]
                and (item := public_hit(hits[0]))
            ):
                return item
        except (KeyError, TypeError, ValueError, OSError, http.client.HTTPException):
            pass
    try:
        if hit := snippets(query, kind == "news", read):
            return hit
    except (ValueError, OSError, http.client.HTTPException, online.ET.ParseError):
        pass
    if kind == "news" or kind == "movie":
        return None
    # Fall back to plain encyclopedia extracts. Never visit a result URL.
    for page in online.wiki(dict(query=query), film=True, read=read):
        words = terms(query)
        if (
            not version_matches(query, page["title"])
            or not words
            or len(terms(page["title"] + " " + page["body"][:600]) & words)
            < max(1, len(words) * 0.6)
        ):
            continue
        if hit := public_hit(dict(page, source="Wikipedia")):
            return hit


def image_tag(kind, query, hit):
    if hit and kind in ("weather", "forecast") and hit["source"] == "Open-Meteo":
        return {"kind": "illustration", "query": hit["title"].split(",")[0]}
    if (
        hit
        and kind == "news"
        and query != "top headlines today"
        and re.fullmatch(r"[A-Za-z ]{2,60}", query)
    ):
        if name := re.search(
            r"\b" + re.escape(query) + r"\b", hit["title"] + " " + hit["body"], re.I
        ):
            return {"kind": "illustration", "query": name[0]}
    if not hit or hit["source"] not in ("Wikidata", "Wikipedia"):
        return None
    title = hit["title"]
    if re.search(r"\b(?:director|directed)\b", query, re.I):
        match = re.search(
            r"\bdirected by ([A-Z][\w'-]+(?: [A-Z][\w'-]+){1,4})(?=[,.]| from | who | and written |$)",
            hit["body"],
        )
        if not match:
            return None
        return {"kind": "portrait", "query": match[1]}
    if kind in ("fact", "movie", "research") and re.fullmatch(r"[\w :'-]{2,80}", title):
        return {"kind": "illustration", "query": title}
    return None


def illustration(kind, name, read):
    if not re.fullmatch(r"[\w :'-]{2,80}", name):
        return None
    params = dict(
        action="query",
        format="json",
        formatversion=2,
        prop="pageimages|extracts",
        titles=name,
        exintro=1,
        explaintext=1,
        exchars=500,
        pilicense="free",
        pithumbsize=320,
    )
    with read(
        "https://en.wikipedia.org/w/api.php?" + urllib.parse.urlencode(params)
    ) as response:
        pages = json.load(response)["query"]["pages"]
    if len(pages) != 1 or pages[0]["title"].casefold() != name.casefold():
        return None
    page = pages[0]
    if not page.get("thumbnail") or not page.get("pageimage"):
        return None
    url = page["thumbnail"]["source"].partition("?")[0]
    filename = urllib.parse.unquote(url.split("/")[-2])
    if filename != page["pageimage"] or re.search(
        r"logo|symbol|signature|favicon|poster|icon|seal|emblem|flag|coat.of.arms",
        filename,
        re.I,
    ):
        return None

    def tokens(value):
        return set(re.findall(r"[^\W_]+", value.casefold()))

    # A free lead photo on an exact article can have a Latin species filename.
    # Keep the stricter filename rule for implicit illustrations and portraits.
    if kind == "artwork":
        if not page.get("extract") or "may refer to" in page["extract"].lower():
            return None
    elif not tokens(name) <= tokens(filename):
        return None
    if kind == "portrait" and not re.search(
        r"\b(?:filmmaker|film director|movie director)\b",
        page.get("extract", "")[:380],
        re.I,
    ):
        return None
    from PIL import Image, ImageOps

    with read(url) as stream, Image.open(stream, formats=("JPEG",)) as im:
        if not (80 <= im.width <= 640 and 80 <= im.height <= 640):
            return None
        image = ImageOps.fit(im.convert("RGB"), (180, 180), centering=(0.5, 0.32))
        return image.tobytes().hex()


if __name__ == "__main__":
    try:
        data = json.loads(sys.stdin.buffer.read(512))
        if set(data) != {"kind", "query"}:
            raise ValueError
        kind, query = data["kind"], data["query"]
        if kind == "bbc-feed" and query == "":
            from public_feed import read

            result = read(Transport())
        elif kind in ("portrait", "illustration", "artwork"):
            transport = Transport()
            result = illustration(kind, query, transport)
            if not result and kind == "artwork" and query.title() != query:
                result = illustration(kind, query.title(), transport)
        else:
            result = search(kind, query)
            if tag := image_tag(kind, query, result):
                result["tag"] = tag
        print(json.dumps(result, allow_nan=False))
    except Exception:
        print("null")
