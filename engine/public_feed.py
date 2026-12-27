"""BBC feed parser with no network transport of its own."""

import re

LIMIT = 262144


def headlines(raw):
    if len(raw) > LIMIT:
        raise ValueError
    text = raw.decode("utf-8", "strict")
    # Do not parse XML, load entities, follow links or interpret any markup.
    if (
        "<!DOCTYPE" in text.upper()
        or "<!ENTITY" in text.upper()
        or "<rss" not in text[:2048]
    ):
        raise ValueError
    items = []
    for item in text.split("<item>")[1:81]:
        match = re.search(
            r"<title>(?:<!\[CDATA\[)?([^<>]{1,184}?)(?:\]\]>)?</title>",
            item.split("</item>", 1)[0][:1024],
        )
        if not match:
            continue
        title = match[1].replace("&amp;", "and").replace("&apos;", "'")
        if (
            not all(c.isalnum() or c in " -.,'?!:’‘“”–—()" for c in title)
            or "://" in title
            or "www." in title.casefold()
        ):
            continue
        title = " ".join(title.split())
        if title and title not in items:
            items.append(title)
    return items[:24]


def read(transport):
    with transport("https://feeds.bbci.co.uk/news/world/rss.xml") as response:
        return headlines(response.read())
