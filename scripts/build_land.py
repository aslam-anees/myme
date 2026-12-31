"""Convert Natural Earth's ne_110m_land.geojson to a packed one-degree mask."""

import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw

mask = Image.new("1", (360, 180))
draw = ImageDraw.Draw(mask)
for feature in json.loads(Path(sys.argv[1]).read_text())["features"]:
    shape = feature["geometry"]
    assert shape["type"] == "Polygon"
    for i, ring in enumerate(shape["coordinates"]):
        draw.polygon([(lon + 180, 90 - lat) for lon, lat in ring], fill=int(i == 0))
(Path(__file__).resolve().parents[1] / "engine" / "land.bin").write_bytes(
    mask.tobytes()
)
