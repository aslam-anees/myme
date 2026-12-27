"""Render MyMe's front-facing titanium enclosure. Dimensions are egui points."""

import numpy as np
from PIL import Image

# Keep the canvas and control centers aligned with src/shell.rs.
WIDTH, HEIGHT = 384, 388
CENTER = (192, 188)
SCALE = 3
y, x = np.mgrid[: HEIGHT * SCALE, : WIDTH * SCALE].astype("f") / SCALE
x += 0.5 / SCALE - CENTER[0]
y += 0.5 / SCALE - CENTER[1]
rgb = np.zeros((*x.shape, 3), "f")
alpha = np.zeros_like(x)
grain = np.random.default_rng(194).normal(0, 1, x.shape).astype("f")


def clip(value):
    return np.clip(value, 0, 1)


def paint(color, coverage):
    coverage = clip(coverage)
    if isinstance(color, tuple):
        color = np.stack(np.broadcast_arrays(*color), -1)
    elif isinstance(color, np.ndarray):
        color = color[..., None] * np.array([0.975, 0.99, 1.025], "f")
    rgb[:] = rgb * (1 - coverage[..., None]) + color * coverage[..., None]
    alpha[:] = alpha * (1 - coverage) + coverage


def box(u, v, w, h, radius):
    a = np.abs(u) - w + radius
    b = np.abs(v) - h + radius
    return (
        np.minimum(np.maximum(a, b), 0)
        + np.hypot(np.maximum(0, a), np.maximum(0, b))
        - radius
    )


def bell(value, width):
    return np.exp(-((value / width) ** 2))


def edge(distance):
    return clip(0.5 - distance * SCALE)


def save(path, left=0, top=0, width=WIDTH, height=HEIGHT):
    rows = slice(top * SCALE, (top + height) * SCALE)
    cols = slice(left * SCALE, (left + width) * SCALE)
    opacity = alpha[rows, cols]
    colors = rgb[rows, cols] / np.maximum(opacity[..., None], 0.001)
    out = np.dstack([colors, opacity * 255])
    Image.fromarray(np.clip(out, 0, 255).astype("uint8")).resize(
        (width * 2, height * 2), Image.Resampling.LANCZOS
    ).save(path, optimize=True)


# The two broad corners share the display's center and meet the straight edges tangentially.
half_body = 172
corner = np.where(x * y > 0, half_body, 38)
case = box(x, y, half_body, half_body, corner)
dy, dx = np.gradient(case)
light = clip(0.5 - (0.70 * dx + 1.20 * dy))
depth = -case

# A recessed, evenly knurled wheel follows the upper-left corner.
arc = np.arctan2(x - y, -x - y)
phase = arc * 138
tooth = np.cos(phase)
wheel_edge = np.maximum(case - 3.9 - 1.15 * tooth, (np.abs(arc) - 0.32) * half_body)
wheel = 99 + 30 * np.sin(phase) + 27 * tooth + 39 * light
wheel += 37 * bell(case - 2.6, 1.15) - 32 * bell(wheel_edge, 0.52) + grain
paint(wheel, edge(wheel_edge) * edge(-case - 6))
save("assets/titanium-roller.png", left=11, top=7, width=111, height=111)
rgb.fill(0)
alpha.fill(0)

# Soft contact shadow, followed by the broad satin bevel and polished lip.
fade = clip((181 - np.abs(x)) / 46)
shadow = bell(x + 6, 141) * bell(y - 173, 8) * fade**2 * (3 - 2 * fade)
paint((19, 24, 35), 0.25 * shadow)
metal = 73 + 59 * light + 1.15 * grain
metal += (63 + 34 * light) * bell(depth - 8.2, 5.3)
metal += (8 + 34 * light) * bell(depth - 1.25, 0.8)
metal -= (29 - 22 * light) * bell(depth - 3.3, 2.3)
metal += 38 * bell(depth - 14.9, 1.1)
paint(metal, edge(case))

face = 17 + 12 * bell(x + 131, 234) * bell(y + 159, 201) + grain * 0.47
paint(113 + light * 91, edge(case + 16))
paint(8, edge(case + 16.75))
paint(face, edge(case + 17.45))

# Concentric bezel and smoked glass, with a restrained highlight in the upper left.
r = np.hypot(x, y)
glass_light = clip(0.46 - (0.62 * x + y) / 201)
paint(6, edge(r - 143))
paint(57 + 80 * glass_light, edge(r - 142))
paint(10, edge(r - 140.9))
reflection = bell(x + 78, 112) * bell(y + 110, 54)
paint((3 + 15 * reflection, 6 + 17 * reflection, 11 + 21 * reflection), edge(r - 139.8))

# Lens, microphone indicator recess and three aligned speaker slots.
u, v = x - 130, y + 130
r = np.hypot(u, v)
lens_light = clip(0.5 - (u + v) / 42)
paint(5, edge(r - 16.5))
paint(48 + 63 * lens_light, edge(r - 15.4))
paint(6 + 18 * bell(r - 11.5, 1.3), edge(r - 14.25))
glint = bell(u + 4.2, 4.1) * bell(v + 5.4, 3.4)
coat = bell(r - 7.0, 2.8) * lens_light
paint((4 + 50 * glint, 8 + 104 * glint + 19 * coat, 15 + 143 * glint + 75 * coat), edge(r - 10.5))
paint((170, 218, 255), 0.78 * edge(np.hypot(u + 4.3, v + 5.2) - 0.85))
r = np.hypot(x - 100, y + 130)
paint(42, edge(r - 3.8))
paint(10, edge(r - 2.95))

for row in (-106, -99, -92):
    slot = box(x - 130, y - row, 7.5, 1.9, 1.9)
    paint(6, edge(slot))
    paint(37 + 75 * clip((y - row + 1) * 0.6), edge(slot + 0.6))

# Recessed red Home key and the lower-left machined action cap.
u, v = x - 167, y + 76
socket = box(u, v, 7.8, 29.5, 7.8)
paint(118 + 53 * light, edge(socket) * edge(case))
paint(13, edge(socket + 0.85) * edge(case))
key = box(u + 0.2, v, 5.0, 25, 5.0)
shine = bell(u + 2, 3.4) * bell(v + 7, 26)
roundover = bell(key, 1.3)
paint(
    (164 + 78 * shine - 52 * roundover, 21 + 37 * shine, 30 + 39 * shine),
    edge(key) * edge(case),
)

u, v = x + 127, y - 127
r = np.hypot(u, v)
paint(6, edge(r - 22))
paint(132 + 87 * clip(0.56 - (u + v) / 39), edge(r - 20.7))
paint(17, edge(r - 19.6))
cap = 126 + 68 * clip((v + 15) / 31) + 15 * bell(u + 8, 15) + grain * 0.7
cap += 17 * bell(r - 18.3, 0.9)
paint(cap, edge(r - 18.75))
save("assets/titanium.png")
