"""All rivers on one sheet, at the same scale and with the same height colours: python sheet.py [portrait].
Writes output/sheet.jpg, 16:9, or output/sheet-portrait.jpg, 4:5 for phones."""
import os
import sys

import numpy as np
import rasterio
from PIL import Image, ImageDraw, ImageFont
from rasterio.enums import Resampling
from rasterio.windows import from_bounds

from render import HERE, LIGHT, PALETTES, SANS, SERIF, WATER, colour, height_position, ramp
from rivers import RIVERS

# south-west corner of each tile, in metres east and north of that of the map, and how much further north the lower tile
# of the portrait starts. In both layouts the two Danubes stand in the last column
TILES = {
    "loire-digoin": (8200, 0, 2000), "garonne-castelsarrasin": (3200, 2700, 3000),
    "rhine-speyer": (9800, 700, 1200), "danube-straubing": (4300, 1600, 1500),
    "severn-welshpool": (3600, 0, 2300), "wye-glasbury": (3600, 0, 1600),
    "trent-newark": (8200, 500, 1000), "danube-vienna": (14400, 6200, 500),
}
PLACES = {"danube-vienna": "The Lobau, Vienna"}  # where the tile shows less than the map
ACROSS = 10800  # metres, the same in every tile
TOP = 10
DARK, SOFT = "#121417", "#aeb0ac"
# in % of the width of the page; text sizes in the order title, line below it, river, place, legend, author, sources
LANDSCAPE = dict(size=(3840, 2160), columns=4, margin=3, gap=1.2, tall=16.95, first=10.6, pitch=20.55, text=(3.4, 1.15, 1.7, 0.95, 1.05, 0.9, 0.68),
                 title=(6, 8.6), legend=(2, 4.4, 0.36), credits=53.2, label=2.1)
PORTRAIT = dict(size=(3200, 4000), columns=2, margin=4, gap=2, tall=17.1, first=14.2, pitch=22.1, text=(6.6, 2.3, 3.4, 2, 2.1, 1.9, 1.3),
                title=(8.2, 11.8), legend=(0, 107, 0.36), credits=115.6, label=3.4)


def tile(name, width, height, lift):
    river = RIVERS[name]
    x0, y0, x1, y1 = river["bounds"]
    east, north, further = TILES[name]
    west, south = x0 + east, y0 + north + lift * further
    area = (west, south, west + ACROSS, south + ACROSS * height / width)
    assert area[2] <= x1 and area[3] <= y1 + 1, f"{name}: the tile is outside the map"

    def read(path):
        with rasterio.open(os.path.join(HERE, *path)) as f:
            return f.read(1, window=from_bounds(*area, f.transform), out_shape=(height, width), resampling=Resampling.average)

    return Image.fromarray(colour(read(("output", name, "rem.tif")), read(("data", name, "dem.tif")), ACROSS / width, WATER, TOP, PALETTES[river["palette"]]))


def main(portrait=False):
    page_is = PORTRAIT if portrait else LANDSCAPE
    size, columns, margin, gap, tall = (page_is[k] for k in ("size", "columns", "margin", "gap", "tall"))
    big, below, name_size, place_size, legend_size, author_size, source_size = page_is["text"]
    u = size[0] / 100
    wide = (100 - 2 * margin - (columns - 1) * gap) / columns
    column = [margin + k * (wide + gap) for k in range(columns)]
    page = Image.new("RGB", size, DARK)
    draw = ImageDraw.Draw(page)

    def text(x, y, words, size, font=SANS, fill=LIGHT, anchor="ls"):
        font = ImageFont.truetype(font, round(size * u))
        draw.text((x * u, y * u), words, font=font, fill=fill, anchor=anchor)
        return font.getlength(words) / u

    text(margin, page_is["title"][0], "Where rivers used to run", big, SERIF)
    text(margin + 0.1, page_is["title"][1], "Lidar maps of the ground. Pale curves are mostly old river channels.", below, SANS, SOFT)

    for k, name in enumerate(TILES):
        x, y = column[k % columns], page_is["first"] + k // columns * page_is["pitch"]
        page.paste(tile(name, round(wide * u), round(tall * u), portrait), (round(x * u), round(y * u)))
        y += tall + page_is["label"]
        length = text(x, y, RIVERS[name]["title"], name_size, SERIF)
        text(x + length + place_size * 0.8, y, PLACES.get(name, RIVERS[name]["subtitle"]), place_size, SANS, SOFT)

    # one legend for all: a strip of every palette over one row of metres
    at, y, strip = page_is["legend"]
    x = column[at]
    palettes = list(dict.fromkeys(RIVERS[name]["palette"] for name in TILES))
    text(x, y - 0.8, "Height above the river (m)", legend_size)
    for k, palette in enumerate(palettes):
        bar = (ramp(np.linspace(0, 1, round(wide * u)), PALETTES[palette])[None] * 255).astype("uint8").repeat(round((strip - 0.08) * u), 0)
        page.paste(Image.fromarray(bar), (round(x * u), round(y * u) + k * round(strip * u)))
    y += strip * len(palettes)
    for metres in (0, 1, 2, 3, 5, 7, 10):
        text(x + wide * height_position(metres, WATER, TOP), y + 0.5 + 0.95 * place_size, f"{metres}{'+' if metres == TOP else ''}", place_size, SANS, SOFT, "ms")

    # scale bar and north arrow, larger where the text is
    x, hair, k = column[at + 1], max(1, round(0.07 * u)), place_size / 0.95
    end = x + 2000 / ACROSS * wide
    draw.line((x * u, y * u, end * u, y * u), fill=LIGHT, width=hair)
    for tick, high in ((x, 0.6), ((x + end) / 2, 0.3), (end, 0.6)):
        draw.line((tick * u, y * u, tick * u, (y - high * k) * u), fill=LIGHT, width=hair)
    text(end + 0.6 * k, y, "2 km, all maps", place_size, SANS, LIGHT, "lm")
    half, high = 0.55 * k ** 0.5, 2.6 * k ** 0.5
    x = 100 - margin - half
    draw.polygon([(x * u, (y - high) * u), ((x + half) * u, y * u), (x * u, (y - half) * u), ((x - half) * u, y * u)], fill=LIGHT)
    text(x, y - high - 0.4, "N", 1.15 * place_size, SANS, LIGHT, "mb")

    # credits, in lines as wide as the tiles
    y = page_is["credits"]
    text(margin, y, "Map by Joseph Davies, using Dan Coe's REM method", author_size)
    sources = "; ".join(dict.fromkeys(RIVERS[name]["source"]["credit"].removeprefix("Elevation: ") for name in TILES))
    font, line, y = ImageFont.truetype(SANS, round(source_size * u)), "", y + 1.1 * author_size + 0.2
    for word in f"Elevation: {sources}. River lines: © OpenStreetMap contributors.".split() + [None]:
        if word is None or font.getlength(f"{line} {word}") > (100 - 2 * margin) * u:
            text(margin, y, line, source_size, SANS, SOFT)
            y, line = y + 1.4 * source_size, word
        else:
            line = f"{line} {word}".strip()
    assert (y - source_size) * u < size[1], "the credits run off the page"
    if portrait:
        page = page.resize((1600, 2000), Image.LANCZOS)
    page.save(os.path.join(HERE, "output", "sheet-portrait.jpg" if portrait else "sheet.jpg"), quality=92)


if __name__ == "__main__":
    main(sys.argv[1:] == ["portrait"])
