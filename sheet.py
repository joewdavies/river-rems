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

# middle of each tile, in metres east and north of the south-west corner of that map
MIDDLES = {
    "loire-digoin": (14200, 4600), "garonne-castelsarrasin": (8400, 6750), "ebro-milagro": (8600, 3700),
    "rhine-speyer": (15000, 4900), "danube-straubing": (10300, 5500), "danube-vienna": (19800, 10100),
    "severn-welshpool": (9900, 4600), "wye-glasbury": (9500, 4400), "trent-newark": (13600, 4650),
}
PLACES = {"danube-vienna": "The Lobau, Vienna"}  # where the tile shows less than the map
ACROSS = 9000  # metres, the same in every tile
TOP = 10
DARK, SOFT = "#121417", "#aeb0ac"
# in % of the width of the page; text sizes in the order title, line below it, river, place, legend, author, sources
# legend: x, y, width. scale: x, y. north: y, at the right margin. The landscape has them in the place of a tenth tile
LANDSCAPE = dict(size=(3840, 2160), columns=5, margin=3, gap=1.2, tall=16, first=9.4, pitch=20.8, text=(3.4, 1.15, 1.7, 0.95, 1.05, 0.9, 0.68),
                 title=(5.2, 7.6), legend=(79.16, 32, 17.84), scale=(79.16, 40.5), north=46.2, credits=52.6, label=(2, 3.5),
                 order=("loire-digoin", "garonne-castelsarrasin", "ebro-milagro", "danube-straubing", "rhine-speyer",
                        "severn-welshpool", "wye-glasbury", "trent-newark", "danube-vienna"))
PORTRAIT = dict(size=(3200, 4000), columns=3, margin=4, gap=1.6, tall=22.6, first=14.2, pitch=29.9, text=(6.6, 2.3, 3.2, 1.95, 2.1, 1.9, 1.3),
                title=(8.2, 11.8), legend=(4, 107, 45), scale=(53, 109.9), north=109.9, credits=115.6, label=(3.1, 5.7), order=tuple(MIDDLES))


def tile(name, width, height):
    river = RIVERS[name]
    x0, y0, x1, y1 = river["bounds"]
    high = ACROSS * height / width
    west = min(x0 + MIDDLES[name][0] - ACROSS / 2, x1 - ACROSS)
    south = np.clip(y0 + MIDDLES[name][1] - high / 2, y0, y1 - high)
    area = (west, south, west + ACROSS, south + high)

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

    for k, name in enumerate(page_is["order"]):
        x, y = column[k % columns], page_is["first"] + k // columns * page_is["pitch"]
        page.paste(tile(name, round(wide * u), round(tall * u)), (round(x * u), round(y * u)))
        text(x, y + tall + page_is["label"][0], RIVERS[name]["title"], name_size, SERIF)
        text(x, y + tall + page_is["label"][1], PLACES.get(name, RIVERS[name]["subtitle"]), place_size, SANS, SOFT)

    # one legend for all: a strip of every palette over one row of metres
    (x, y, bar_wide), strip = page_is["legend"], 0.36
    palettes = list(dict.fromkeys(RIVERS[name]["palette"] for name in page_is["order"]))
    text(x, y - 0.8, "Height above the river (m)", legend_size)
    for k, palette in enumerate(palettes):
        bar = (ramp(np.linspace(0, 1, round(bar_wide * u)), PALETTES[palette])[None] * 255).astype("uint8").repeat(round((strip - 0.08) * u), 0)
        page.paste(Image.fromarray(bar), (round(x * u), round(y * u) + k * round(strip * u)))
    y += strip * len(palettes)
    for metres in (0, 1, 2, 3, 5, 7, 10):
        text(x + bar_wide * height_position(metres, WATER, TOP), y + 0.5 + 0.95 * place_size, f"{metres}{'+' if metres == TOP else ''}", place_size, SANS, SOFT, "ms")

    # scale bar and north arrow, larger where the text is
    (x, y), hair, k = page_is["scale"], max(1, round(0.07 * u)), place_size / 0.95
    end = x + 2000 / ACROSS * wide
    draw.line((x * u, y * u, end * u, y * u), fill=LIGHT, width=hair)
    for tick, high in ((x, 0.6), ((x + end) / 2, 0.3), (end, 0.6)):
        draw.line((tick * u, y * u, tick * u, (y - high * k) * u), fill=LIGHT, width=hair)
    text(end + 0.6 * k, y, "2 km, all maps", place_size, SANS, LIGHT, "lm")
    y = page_is["north"]
    half, high = 0.55 * k ** 0.5, 2.6 * k ** 0.5
    x = 100 - margin - half
    draw.polygon([(x * u, (y - high) * u), ((x + half) * u, y * u), (x * u, (y - half) * u), ((x - half) * u, y * u)], fill=LIGHT)
    text(x, y - high - 0.4, "N", 1.15 * place_size, SANS, LIGHT, "mb")

    # credits, in lines as wide as the tiles
    y = page_is["credits"]
    text(margin, y, "Map by Joseph Davies, using Dan Coe's REM method", author_size)
    sources = "; ".join(dict.fromkeys(RIVERS[name]["source"]["credit"].removeprefix("Elevation: ") for name in page_is["order"]))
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
