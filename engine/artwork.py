"""Display-only image lookup. The private worker receives a short observation."""

import io
import json
import os
import re
import sys
import urllib.parse
import urllib.request

os.environ.update(CACTUS_TELEMETRY="0", HF_HUB_OFFLINE="1")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def fetch(url, limit):
    raise PermissionError("External images disabled")


def thumbnail(topic):
    # Prefer an article's free lead image to an unrelated keyword match.
    params = dict(
        action="query",
        generator="search",
        gsrsearch=topic[:120],
        gsrlimit=4,
        prop="pageimages",
        pilicense="free",
        pithumbsize=500,
        format="json",
        formatversion=2,
    )
    url = "https://en.wikipedia.org/w/api.php?" + urllib.parse.urlencode(params)
    pages = json.loads(fetch(url, 128000)).get("query", {}).get("pages", [])
    keywords = set(re.findall(r"[^\W_]{3,}", topic.casefold())) - {
        "the",
        "what",
        "when",
        "where",
        "how",
        "who",
        "was",
        "and",
        "are",
        "for",
        "movie",
        "film",
        "about",
        "which",
        "does",
        "with",
        "that",
    }
    for page in sorted(pages, key=lambda p: p.get("index", 99)):
        title = page.get("title", "")
        if not title or (
            keywords and not keywords.intersection(re.findall(r"\w+", title.casefold()))
        ):
            continue
        src = page.get("thumbnail", {}).get("source", "")
        if src.startswith(
            (
                "https://upload.wikimedia.org/wikipedia/commons/",
                "https://thumb.wikimedia.org/wikipedia/commons/",
            )
        ):
            try:
                return fetch(src, 3000000), page["title"], src
            except (OSError, ValueError):
                # A stale or inaccessible lead image should not block later
                # article results from supplying their own lead image.
                continue
    return None


def describe(image):
    # The isolated artwork process runs with -I, without the engine on sys.path.
    if sys.platform == "darwin":
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        try:
            from paths import cactus_cache
            cactus_cache()
        finally:
            sys.path.pop(0)
    import cactus

    result = cactus.Mirage().describe(
        image, sections=["scene", "objects"], max_objects=3, max_tokens=128
    )
    return observation(result)


def observation(result):
    """Keep meaningful scene attributes and names, excluding masks and coordinates."""
    scene = result.get("scene")
    fields = []
    if isinstance(scene, dict):
        fields = [
            f"{key}: {value}" for key, value in scene.items() if isinstance(value, str)
        ]
    elif isinstance(scene, str):
        fields.append(scene)
    names = [
        o["name"]
        for o in (result.get("objects") or [])[:3]
        if isinstance(o, dict) and isinstance(o.get("name"), str)
    ]
    return "; ".join(names + fields)[:180]


def lookup(topic):
    from PIL import Image, ImageOps, ImageFilter, ImageEnhance

    hit = thumbnail(topic)
    if not hit:
        return []
    data, title, url = hit
    with Image.open(io.BytesIO(data), formats=["JPEG", "PNG", "WEBP"]) as src:
        if src.width * src.height > 4000000:
            return []
        photo = ImageOps.fit(src.convert("RGB"), (320, 320), Image.Resampling.LANCZOS)
    try:
        scene = describe(photo)
    except Exception:
        scene = ""
    # Preserve silhouettes while flattening detail into luminous colour planes.
    paint = ImageOps.posterize(photo.filter(ImageFilter.ModeFilter(5)), 5)
    paint = ImageEnhance.Color(paint).enhance(1.32)
    bloom = paint.filter(ImageFilter.GaussianBlur(8))
    output = io.BytesIO()
    Image.blend(paint, bloom, 0.35).save(output, "PNG", compress_level=1)
    return [
        dict(page=0, title=title, url=url, detail=scene, body=output.getvalue().hex())
    ]


if __name__ == "__main__":
    print(json.dumps(lookup(json.load(sys.stdin)["query"])))
