"""Turn screened Wikipedia thumbnails into offline, editable particle samples."""

import re
import numpy as np
from PIL import Image, ImageColor, ImageEnhance, ImageFilter, ImageOps
from visual_math import globe, plot


def approved_subject(subject, request):
    from public_query import known, private, mentions_saved_name

    if not re.fullmatch(r"[a-z]+(?: [a-z]+){0,5}", subject) or len(subject) > 60:
        return False
    if private(subject, request.get("archive")) or mentions_saved_name(
        subject, request.get("memories") or []
    ):
        return False
    # A few common animal nouns are also surnames in the pronunciation lexicon.
    return known(subject) or subject in {"fox", "wolf", "bear", "seal", "crane"}


def sample(hex_rgb):
    if (
        not isinstance(hex_rgb, str)
        or len(hex_rgb) != 180 * 180 * 6
        or not re.fullmatch("[0-9a-fA-F]+", hex_rgb)
    ):
        return None
    image = Image.frombytes("RGB", (180, 180), bytes.fromhex(hex_rgb))
    image = ImageOps.autocontrast(image, cutoff=1, preserve_tone=True)
    image = ImageEnhance.Color(image).enhance(1.35)
    image = image.resize((72, 72), Image.Resampling.LANCZOS).filter(
        ImageFilter.UnsharpMask(radius=1.2, percent=140)
    )
    # Preserve the subject at the center. Fade the square crop into the dial.
    y, x = np.mgrid[-36:36, -36:36] + 0.5
    fade = np.clip((36 - np.hypot(x, y)) / 4, 0, 1)
    mask = fade > 0
    xy = np.stack((x[mask], y[mask]), axis=1) * 2
    return (
        xy.round().astype(int),
        np.asarray(image, dtype=float)[mask] * fade[mask, None],
    )


def artwork(q, previous, lead, request, lookup):
    edit = re.fullmatch(
        r"(?:same but |make (?:it |that )?|a bit )?(darker|lighter|[a-z]+)", q
    )
    if (
        previous
        and edit
        and (
            edit[1] in ("darker", "lighter")
            or (q != edit[1] and edit[1] in ImageColor.colormap)
        )
    ):
        title, samples, tint, exposure = previous
        if edit[1] in ("darker", "lighter"):
            exposure = np.clip(
                exposure * (0.72 if edit[1] == "darker" else 1.38), 0.25, 2
            )
        else:
            tint = edit[1]
    else:
        match = re.fullmatch(
            r"(?:(?:draw|sketch|paint|illustrate) (?:me )?(?:(?:an? |the )?(?:picture|image|photo) of )?|(?:show|find|generate) (?:me )?(?:an? |the )?(?:picture|image|photo) of )(?:an? |the )?(.+)",
            q,
        )
        tint = None
        if match and not q.startswith(("draw conclusions", "draw a conclusion")):
            title = match[1]
        elif q.startswith("sunset ") and q[7:] in ImageColor.colormap:
            title, tint = "sunset", q[7:]
        else:
            return None
        if not request.get("visual_display", True):
            return "Illustrations need the desktop or round-touch display.", None
        if not request.get("public_search") or not lookup:
            return "Enable public search to find a reference image.", None
        if not approved_subject(title, request):
            return (
                "I couldn't verify that subject. Try saying just the public name again.",
                None,
            )
        # Preserve names such as red panda. Explicit recoloring stays local.
        raw = lookup(title)
        samples = sample(raw)
        if samples is None:
            return "I couldn't verify a free image for that subject.", None
        exposure = 1.0
    if lead is not None:
        lead.artwork = (title, samples, tint, exposure)
    xy, pixels = samples
    if tint:
        luminance = pixels @ np.array([0.2126, 0.7152, 0.0722])
        color = np.array(ImageColor.getrgb(tint), float)
        shade = luminance[:, None] / 160
        pixels = np.minimum(shade, 1) * color + np.maximum(shade - 1, 0) * (255 - color)
    points = (
        np.column_stack((xy, np.clip(pixels * exposure, 0, 255)))
        .round()
        .astype(int)
        .tolist()
    )
    caption = (
        "Wikipedia"
        if not tint
        else "#%02X%02X%02X"
        % tuple(np.clip(color * exposure, 0, 255).round().astype(int))
    )
    reply = (
        "Updated the colors."
        if previous and edit
        else "Here's the illustration, based on a Wikipedia image."
    )
    return reply, dict(title=title.title(), caption=caption, points=points)


def visual_turn(q, lead=None, request=None, lookup=None):
    previous = getattr(lead, "artwork", None)
    if lead is not None:
        lead.artwork = None
    if len(q) > 150:
        return None
    for pattern in (
        r"how far is (.+?) from (.+)",
        r"(?:(?:what is|what's) the )?distance (?:between (.+?) and (.+)|from (.+?) to (.+))",
    ):
        match = re.fullmatch(pattern, q)
        if match:
            return globe([n for n in match.groups() if n])
    if match := re.fullmatch(
        r"(?:show|find|locate) (?:me )?(.+) on (?:the |a )?globe", q
    ):
        return globe([match[1]])
    if match := re.fullmatch(r"(?:plot|graph) (?:the function )?(.+)", q):
        if not match[1].startswith(("of ", "summary ", "twist ")):
            return plot(match[1])
    return artwork(q, previous, lead, request or {}, lookup)
