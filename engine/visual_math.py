"""Local great-circle and function samples. No expression execution or network."""

import ast
import math
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

import numpy as np


def key(name):
    return "".join(
        c
        for c in unicodedata.normalize("NFD", name.casefold())
        if not unicodedata.combining(c)
    )


@lru_cache(maxsize=1)
def cities():
    from geonamescache import GeonamesCache

    index = {}
    for city in GeonamesCache().get_cities().values():
        name = key(city["name"])
        for alias in {name, name.removesuffix(" city")}:
            if city["population"] > index.get(alias, (0,))[0]:
                index[alias] = (
                    city["population"],
                    city["name"],
                    city["countrycode"],
                    city["latitude"],
                    city["longitude"],
                )
    return index


def sphere(lat, lon):
    return np.stack(
        [np.cos(lat) * np.cos(lon), np.cos(lat) * np.sin(lon), np.sin(lat)], axis=-1
    )


@lru_cache(maxsize=1)
def land():
    mask = np.unpackbits(
        np.frombuffer(Path(__file__).with_name("land.bin").read_bytes(), "u1")
    )
    mask = mask.reshape(180, 360)
    # Equal-area sampling keeps polar regions from dominating the display.
    i = np.arange(13500)
    lat = np.arcsin(1 - (2 * i + 1) / len(i))
    lon = (i * 2.39996323) % math.tau - math.pi
    keep = (
        mask[(90 - np.degrees(lat)).astype(int), (180 + np.degrees(lon)).astype(int)]
        > 0
    )
    return sphere(lat[keep], lon[keep])


def globe(names):
    places = [cities().get(key(n)) for n in names]
    if not all(places):
        return "I couldn't find that city offline. Try the city name alone.", None
    vectors = [sphere(*np.radians(p[-2:])) for p in places]
    a, b = vectors[0], vectors[-1]
    angle = math.acos(np.clip(a @ b, -1, 1))
    front = a + b
    if np.linalg.norm(front) < 1e-7:
        front = np.cross(a, [0, 0, 1])
    front /= np.linalg.norm(front)
    midpoint = front
    # Offset the viewpoint across the route so its great-circle arc is visible.
    normal = np.cross(a, b)
    if 0.15 < angle < 2.9:
        normal /= np.linalg.norm(normal)
        if normal[2] < 0:
            normal = -normal
        tilt = min(0.55, (math.pi - angle) * 0.4)
        front = front * math.cos(tilt) + normal * math.sin(tilt)
    east = np.cross([0, 0, 1], front)
    east = (
        east / np.linalg.norm(east)
        if np.linalg.norm(east) > 1e-7
        else np.array([0, 1, 0])
    )
    project = np.stack([east, np.cross(east, front)], axis=1) * 65
    try:
        earth = land()
    except (OSError, ValueError):
        return (
            "The globe data is missing or damaged. Reinstall the app to restore it.",
            None,
        )
    visible = earth[earth @ front > 0]
    xy = visible @ project
    points = [
        [round(x), round(y), 55, int(125 + 80 * z), 255]
        for (x, y), z in zip(xy, visible @ front)
    ]
    if len(places) == 2:
        # Spherical interpolation through the midpoint, including antipodal pairs.
        tangent = (b - a) / max(np.linalg.norm(b - a), 1e-9)
        u = np.linspace(-angle / 2, angle / 2, 100)[:, None]
        path = (np.cos(u) * midpoint + np.sin(u) * tangent) @ project
        points.extend([[round(x), round(y), 255, 126, 63] for x, y in path])
        km = round(angle * 6371.0088)
        title = f"{km:,} km"
        caption = " – ".join(p[1] for p in places)
        reply = f"{places[0][1]} and {places[1][1]} are about {km} kilometers apart as the crow flies."
    else:
        title, caption = places[0][1:3]
        reply = f"Here's {title} on the globe."
    pins = np.rint(np.array(vectors) @ project).astype(int).tolist()
    return reply, dict(title=title, caption=caption, points=points, pins=pins)


FUNCTIONS = {
    "sin": np.sin,
    "cos": np.cos,
    "tan": np.tan,
    "sqrt": np.sqrt,
    "abs": np.abs,
    "exp": np.exp,
    "log": np.log,
}


def expression(text):
    for pattern, replacement in [
        (r"\b(?:sine|sign)\b", "sin"),
        (r"\b(?:cosine|co sign)\b", "cos"),
        (r"\btangent\b", "tan"),
        (r"\bsquare root\b", "sqrt"),
        (r"\b(?:times|multiplied by)\b|×", "*"),
        (r"\bdivided by\b|÷", "/"),
        (r"\bplus\b", "+"),
        (r"\bminus\b", "-"),
        (r"\bsquared\b|²", "**2"),
        (r"\bcubed\b|³", "**3"),
        (r"\^", "**"),
        (r"\bof\b", ""),
        (r"\b(" + "|".join(FUNCTIONS) + r")\s*([xy])\b", r"\1(\2)"),
        (r"(\d)\s*(?=[xy])", r"\1*"),
    ]:
        text = re.sub(pattern, replacement, text)
    text = text.replace(" ", "")
    if not re.fullmatch(r"[a-z0-9.+*/()-]{1,80}", text):
        raise ValueError
    root = ast.parse(text, mode="eval").body
    if sum(1 for _ in ast.walk(root)) > 45:
        raise ValueError
    return text, root


def values(node, env):
    if isinstance(node, ast.Name) and node.id in env:
        return env[node.id]
    if (
        isinstance(node, ast.Constant)
        and type(node.value) in (float, int)
        and abs(node.value) <= 1000
    ):
        return np.float64(node.value)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        return -values(node.operand, env)
    if isinstance(node, ast.BinOp):
        op = {
            ast.Add: np.add,
            ast.Sub: np.subtract,
            ast.Mult: np.multiply,
            ast.Div: np.divide,
            ast.Pow: np.power,
        }.get(type(node.op))
        if op:
            return op(values(node.left, env), values(node.right, env))
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id in FUNCTIONS
        and len(node.args) == 1
        and not node.keywords
    ):
        return FUNCTIONS[node.func.id](values(node.args[0], env))
    raise ValueError


def plot(text):
    try:
        formula, root = expression(text)
        surface = any(isinstance(n, ast.Name) and n.id == "y" for n in ast.walk(root))
        if surface:
            x, y = np.meshgrid(
                np.linspace(-math.tau, math.tau, 78),
                np.linspace(-math.tau, math.tau, 39),
            )
        else:
            x, y = np.linspace(-math.tau, math.tau, 360), 0
        with np.errstate(all="ignore"):
            z = np.broadcast_to(values(root, dict(x=x, y=y, pi=math.pi)), x.shape)
        valid = np.isfinite(z) & (np.abs(z) < 1e12)
        if not valid.any():
            raise ValueError
        limit = max(np.percentile(np.abs(z[valid]), 98), 1e-12)
        valid &= np.abs(z) <= limit * 1.15
        height = np.clip(z[valid] / limit, -1, 1)
        if surface:
            u = (x[valid] - y[valid]) * 6.7
            v = (x[valid] + y[valid]) * 2.6 - height * 34
        else:
            u, v = x[valid] * 14, -height * 56
        points = [
            [
                round(a),
                round(b),
                int(70 + 175 * max(h, 0)),
                int(220 - 100 * abs(h)),
                int(240 - 150 * max(h, 0)),
            ]
            for a, b, h in zip(u, v, height)
        ]
        title = formula.replace("**", "^").replace("*", "×")
        return ("Here's the surface." if surface else "Here's the curve."), dict(
            points=points,
            title=title,
            caption="−2π to 2π · auto scale",
            axes=not surface,
        )
    except (ValueError, SyntaxError, OverflowError):
        return "Try a function like sine of x times cosine of y.", None
