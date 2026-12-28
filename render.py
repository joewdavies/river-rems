"""Colour a REM and lay out the map: python render.py loire-digoin [scale], where a scale of 4 makes a quick preview.
Writes output/<name>/map.png and map.jpg (at most 4096 px wide), or preview.jpg.
python render.py danube-vienna portrait makes portrait.jpg, 4:5 for phones: a strip of the same map with the layout from `portrait` in rivers.py.
python render.py loire-digoin story makes story.jpg, 9:16 for Instagram Stories: `portrait` with the changes from `story`."""
import json
import os
import sys

import numpy as np
import rasterio
from PIL import Image, ImageColor, ImageDraw, ImageFont
from pyproj import Transformer
from rasterio.enums import Resampling
from shapely.geometry import box, shape
from shapely.ops import transform

from rivers import RIVERS

Image.MAX_IMAGE_PIXELS = None
HERE = os.path.dirname(os.path.abspath(__file__))
# From the water to the top. All have the same steps of lightness and only get darker, so the maps can be compared,
# read in grey and for the colour blind, and only the hue tells the rivers apart. test_rem.py checks this.
STOPS = (0, 0.12, 0.25, 0.41, 0.57, 0.76, 1)
PALETTES = {
    "teal": ("#fdf9e9", "#dcefdc", "#98d1c7", "#4a9fae", "#27708f", "#1a4663", "#0f2235"),
    "ember": ("#fdf9ea", "#f8e7c4", "#f0b876", "#d57242", "#a5443b", "#672c36", "#301726"),
    "violet": ("#fff8ec", "#fce0ec", "#e5b1d8", "#b177c2", "#7750a9", "#423575", "#1d1c3a"),
    "forest": ("#fcf9ea", "#e7edc8", "#b1d08a", "#6aa25d", "#3a7649", "#204c34", "#0f261d"),
    "rose": ("#fff7ef", "#ffe1dc", "#fbaab3", "#df607e", "#af305a", "#6f203f", "#341423"),
    "cobalt": ("#fcf9ec", "#d5eef8", "#97cbf0", "#5795d8", "#3364b6", "#233e7c", "#141f3d"),
    "olive": ("#fcf9ea", "#ecedbe", "#c4cc6d", "#8f9a34", "#636e22", "#3f4717", "#1f230f"),
    "gold": ("#fcf9ea", "#f5e9bc", "#e7bf56", "#b98722", "#8a5c18", "#5b3915", "#2d1c0f"),
}
GAMMA = 0.7  # below 1: more of the colours go to the first metres, where the old channels are
WATER = 0.4  # metres, or water in rivers.py: everything lower gets the colour of the water, because lidar heights on water are only noise
LIGHT = "#f4f1e4"
PHONE = {"portrait": (1600, 2000), "story": (1080, 1920)}  # pixels. Stories hide about the top and bottom 13% behind buttons: no text there
SANS, SERIF, ITALIC = "segoeui.ttf", "georgia.ttf", "georgiai.ttf"  # fonts of Windows


def rgb(colour):
    return np.array(ImageColor.getrgb(colour), "float32") / 255


def ramp(t, palette):
    colours = np.array([rgb(c) for c in palette])
    return np.stack([np.interp(t, STOPS, colours[:, k]) for k in range(3)], -1).astype("float32")


def hillshade(z, cell, exaggeration=5):
    """Mean of four lights, mostly from the north-west, so that channels of every direction show. 0.5 is flat ground."""
    dy, dx = np.gradient(z * exaggeration, cell)
    dy = -dy  # rows run south
    length = np.sqrt(dx ** 2 + dy ** 2 + 1)
    total = np.zeros_like(z)
    for azimuth, weight in ((315, 0.4), (270, 0.2), (360, 0.25), (45, 0.15)):
        a, h = np.radians(azimuth), np.radians(45)
        total += weight * np.clip((np.sin(h) - np.cos(h) * (np.sin(a) * dx + np.cos(a) * dy)) / length, 0, 1)
    return np.clip(total / np.sin(np.radians(45)) / 2, 0, 1)


def soft_light(base, light):
    return np.where(light < 0.5, base - (1 - 2 * light) * base * (1 - base), base + (2 * light - 1) * (np.sqrt(base) - base))


def height_position(metres, water, top):
    """Where a height lies on the colour ramp, 0 to 1."""
    return np.clip((metres - water) / (top - water), 0, 1) ** GAMMA


def colour(rem, dem, cell, water, top, palette):
    t = height_position(rem, water, top)
    shade = hillshade(dem, cell)
    shade = 0.5 + (shade - 0.5) * (0.75 - 0.35 * t)  # quieter on the hills, which are only background
    shade = 0.5 + (shade - 0.5) * np.clip(rem / water - 0.5, 0, 1)  # none on the water
    image = np.empty((*rem.shape, 3), "uint8")
    for i in range(0, len(rem), 500):
        s = slice(i, i + 500)
        image[s] = np.clip(soft_light(ramp(t[s], palette), shade[s, :, None]) * 255 + 0.5, 0, 255)
    return image


def minimap(river, tall, palette):
    """The country without its overseas parts, the river, and the true extent of the map, from Natural Earth. `tall` is in pixels."""
    def features(name):
        with open(os.path.join(HERE, "data", "natural-earth", f"ne_10m_{name}.geojson"), encoding="utf8") as f:
            return json.load(f)["features"]

    country, stream = river["minimap"]
    dark = palette[-1]
    crs = river["source"]["crs"]
    project = Transformer.from_crs(4326, crs, always_xy=True).transform
    land = next(shape(f["geometry"]) for f in features("admin_0_countries") if f["properties"]["ADM0_A3"] == country)
    parts = getattr(land, "geoms", [land])
    near = box(*max(parts, key=lambda p: p.area).bounds).buffer(2)
    parts = [transform(project, p) for p in parts if near.contains(p.centroid)]
    lines = [transform(project, shape(f["geometry"]).intersection(land)) for n in ("rivers_lake_centerlines", "rivers_europe") for f in features(n) if f["properties"]["name"] in stream.split("/")]
    lines = [line for line in lines if not line.is_empty]  # rivers of the same name elsewhere
    west, south, east, north = (f(p.bounds[k] for p in parts) for k, f in enumerate((min, min, max, max)))
    big = 4 * tall  # drawn four times too large, for smooth edges
    m = big / (north - south)
    tile = Image.new("RGBA", (round((east - west) * m), big), palette[3] + "00")
    draw = ImageDraw.Draw(tile)

    def at(coords):
        return [((c[0] - west) * m, (north - c[1]) * m) for c in coords]

    for p in parts:
        draw.polygon(at(p.exterior.coords), fill=palette[4])
    for line in lines:
        for p in getattr(line, "geoms", [line]):
            draw.line(at(p.coords), fill=palette[1], width=round(big / 220), joint="curve")
    (x0, y1), (x1, y0) = at((river["bounds"][:2], river["bounds"][2:]))
    edge = big / 200  # drawn outside the extent
    draw.rectangle((x0 - edge, y0 - edge, x1 + edge, y1 + edge), fill=dark, outline="#ffffff", width=round(edge))
    return tile.resize((tile.width // 4, tall), Image.LANCZOS)


def phone_layout(river, phone):
    """The settings of a phone map and its extent."""
    layout = river["portrait"] | (river["story"] if phone == "story" else {})
    x0, y0, _, y1 = river["bounds"]
    x0, y1 = x0 + layout["left"], y1 - layout.get("above", 0)
    return layout, (x0, y0, x0 + (y1 - y0) * PHONE[phone][0] / PHONE[phone][1], y1)


def main(name, scale, phone=None, night=False):
    """`night` is for animate.py: the same phone map with all the ground dark, returned and not saved."""
    river = RIVERS[name]
    x0, y0, x1, y1 = river["bounds"]
    left = above = 0  # metres cut off on the left and at the top
    if phone:
        layout, (x0, y0, x1, y1) = phone_layout(river, phone)
        river = {k: v for k, v in river.items() if k != "minimap"} | layout
        left, above = river["left"], river.get("above", 0)
    cell = river["cell"] * scale
    palette = PALETTES[river["palette"]]
    water_top = river.get("water", WATER)
    dark = palette[-1]
    soft = tuple(int(v) for v in (0.7 * rgb(LIGHT) + 0.3 * rgb(dark)) * 255)

    def read(path):
        with rasterio.open(os.path.join(HERE, path, name, "rem.tif" if path == "output" else "dem.tif")) as f:
            z = f.read(1, out_shape=(f.height // scale, f.width // scale), resampling=Resampling.average)
            return z[round(above / cell):, round(left / cell):round((left + x1 - x0) / cell)]

    rem, dem = read("output"), read("data")

    def position(metres):
        return height_position(metres, water_top, river["top"])

    image = colour(rem, dem, cell, water_top, river["top"], palette)
    if night:
        image[:] = 0.75 * 255 * rgb(dark)
    page = Image.fromarray(image)
    draw = ImageDraw.Draw(page)
    w, h = page.size
    u = w / (45 if phone else 100)  # layout unit: 1% of the width of the landscape map. Phone maps are 45 wide, so their text is larger

    def text(x, y, words, size, font=SANS, fill=LIGHT, anchor="ls", halo=None):
        draw.text((x * u, y * u), words, font=ImageFont.truetype(font, round(size * u)), fill=fill, anchor=anchor,
                  stroke_width=round(0.12 * u) if halo else 0, stroke_fill=halo)

    x, y = river["title_at"]  # % of the width from the left and top, on dark ground
    text(x, y, river["title"], 6, SERIF)
    text(x + 0.2, y + 2.8, river["subtitle"], 1.5, SANS)
    lon, lat = Transformer.from_crs(river["source"]["crs"], 4326, always_xy=True).transform((x0 + x1) / 2, (y0 + y1) / 2)
    text(x + 0.2, y + 4.7, f"{abs(lat):.2f}° {'N' if lat > 0 else 'S'}, {abs(lon):.2f}° {'E' if lon > 0 else 'W'}", 1.1, SANS, soft)

    # legend: equal steps of colour, so the metres are unevenly spaced
    x, y = river["legend_at"]
    wide = 20
    text(x, y - 0.8, "Height above the river (m)", 1.1)
    bar = (ramp(np.linspace(0, 1, round(wide * u)), palette)[None] * 255).astype("uint8").repeat(round(1.1 * u), 0)
    page.paste(Image.fromarray(bar), (round(x * u), round(y * u)))
    draw.rectangle((x * u, y * u, (x + wide) * u, (y + 1.1) * u), outline=soft, width=max(1, round(0.05 * u)))
    for metres in [m for m in (0, 1, 2, 3, 5, 7, 10, 14) if m <= river["top"]]:
        text(x + wide * position(metres), y + 2.5, f"{metres}{'+' if metres == river['top'] else ''}", 1, SANS, soft, "ms")

    # scale bar: a hairline of 2 km
    y += 4.8
    km = 2
    end = x + km * 1000 / (cell * u)
    hair = max(1, round(0.07 * u))
    draw.line((x * u, y * u, end * u, y * u), fill=LIGHT, width=hair)
    for at, tall in ((x, 0.6), ((x + end) / 2, 0.3), (end, 0.6)):
        draw.line((at * u, y * u, at * u, (y - tall) * u), fill=LIGHT, width=hair)
    text(end + 0.6, y, f"{km} km", 0.95, SANS, LIGHT, "lm")

    # north arrow (grid north of the projection), in a corner of its own
    nx, ny = river.get("north_at", (96, 54.3))
    draw.polygon([(nx * u, (ny - 2.6) * u), ((nx + 0.55) * u, ny * u), (nx * u, (ny - 0.55) * u), ((nx - 0.55) * u, ny * u)], fill=LIGHT)
    text(nx, ny - 3.0, "N", 1.1, SANS, LIGHT, "mb")

    # credits: the author on one line, the sources in lines no wider than the dark ground next to the valley
    y += 2.4
    for words, size, fill, wide in (("Map by Joseph Davies, using Dan Coe's REM method", 0.95, LIGHT, river.get("author_width", 90)),
                              (f"{river['source']['credit']}. River line and names: © OpenStreetMap contributors. EPSG:{river['source']['crs']}", 0.8, soft, river.get("credit_width", 90))):
        font, line = ImageFont.truetype(SANS, round(size * u)), ""
        for word in words.split() + [None]:
            if word is None or line and font.getlength(f"{line} {word}") > wide * u:
                text(x, y, line, size, SANS, fill)
                y, line = y + 1.4 * size, word
            else:
                line = f"{line} {word}".strip()

    # names: metres east and north of the south-west corner. Water in italics along its course, places beside a dot
    for kind, words, east, north, size, turn in river["labels"]:
        px, py = (east - left) / cell, h - north / cell
        if kind == "place":  # turn: the side of the dot, "e", "w" or "s"
            r, side = 0.22 * u, 1 if turn == "e" else -1
            draw.ellipse((px - r, py - r, px + r, py + r), fill="#ffffff", outline=dark, width=max(1, round(0.07 * u)))
            if turn == "s":  # below the dot, where both sides are taken
                text(px / u + 0.6, py / u + 0.7, words, size, SANS, "#ffffff", "mt", dark)
                continue
            text(px / u + side * 0.55, py / u, words, size, SANS, "#ffffff", "lm" if side > 0 else "rm", dark)
            continue
        font = ImageFont.truetype(SANS if words in "←→" else ITALIC, round(size * u))  # Georgia has no arrows
        length, tall = round(font.getlength(words) + size * u), round(2 * size * u)
        tile = Image.new("RGBA", (length, tall), dark + "00")
        ImageDraw.Draw(tile).text((length / 2, tall / 2), words, font=font, fill=palette[1], anchor="mm", stroke_width=round(0.12 * u), stroke_fill=dark)
        tile = tile.rotate(turn, Image.BICUBIC, expand=True)
        page.paste(tile, (round(px - tile.width / 2), round(py - tile.height / 2)), tile)

    if "minimap" in river:
        tile = minimap(river, round(river["minimap_at"][2] * u), palette)
        page.paste(tile, tuple(round(v * u) for v in river["minimap_at"][:2]), tile)

    folder = os.path.join(HERE, "output", name)
    if phone:
        if not night:
            page.resize(PHONE[phone], Image.LANCZOS).save(os.path.join(folder, f"{phone}.jpg"), quality=90)
        return page
    if scale > 1:
        return page.save(os.path.join(folder, "preview.jpg"), quality=90)
    page.save(os.path.join(folder, "map.png"))
    page.thumbnail((4096, 4096), Image.LANCZOS)
    page.save(os.path.join(folder, "map.jpg"), quality=92)


if __name__ == "__main__":
    if sys.argv[2:3] and sys.argv[2] in PHONE:
        main(sys.argv[1], int(sys.argv[3]) if len(sys.argv) > 3 else 2, sys.argv[2])
    else:
        main(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 1)
