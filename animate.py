"""An animated GIF of the phone map: python animate.py rhine-speyer.
python animate.py rhine-speyer mp4 makes a video instead, larger and smoother, for Instagram.
python animate.py rhine-speyer story makes the video in 9:16, story.mp4.
From the river alone the light climbs from the lowest ground to the highest, then sinks back. Writes output/<name>/reveal.gif or reveal.mp4.
It shows height above the river, not a flood."""
import os
import sys

import numpy as np
import rasterio
from PIL import Image

import render
from render import HERE, LIGHT, PALETTES, PHONE, WATER, height_position, phone_layout, rgb
from rivers import RIVERS

SOFT = 0.06  # width of the edge of the light, as a part of the colour ramp


def smooth(v):
    v = np.clip(v, 0, 1)
    return v * v * (3 - 2 * v)


def main(name, kind="gif"):
    phone = "story" if kind == "story" else "portrait"
    size = {"gif": (640, 800), "mp4": (1080, 1350), "story": PHONE["story"]}[kind]
    river = RIVERS[name]
    layout, (x0, _, x1, _) = phone_layout(river, phone)
    cell, water = river["cell"] * 2, river.get("water", WATER)
    palette = PALETTES[river["palette"]]

    def read(path):
        with rasterio.open(os.path.join(HERE, path)) as f:
            z = f.read(1, out_shape=(f.height // 2, f.width // 2), resampling=rasterio.enums.Resampling.average)
        return z[round(layout.get("above", 0) / cell):, round(layout["left"] / cell):round((layout["left"] + x1 - x0) / cell)]

    rem = read(f"output/{name}/rem.tif")
    # the same page twice, on lit and on dark ground, so the text is there in every frame
    full, night = (np.asarray(render.main(name, 2, phone, n).resize(size, Image.LANCZOS), "float32").copy() for n in (False, True))
    t = np.asarray(Image.fromarray(height_position(rem, water, river["top"]).astype("float32")).resize(size, Image.BOX)).copy()
    # the bar of the legend lights up with the map
    u = size[0] / 45
    bx, by = (round(v * u) for v in layout["legend_at"])
    bar = np.s_[by - 3:by + round(1.1 * u) + 4, bx - 3:bx + round(20 * u) + 4]
    t[bar] = np.linspace(0, 1, t[bar].shape[1])
    dark = rgb(palette[-1]) * 255 * 0.75
    night[bar] = dark
    ground_only = (np.abs(night - dark).max(-1) < 3).astype("float32")  # the glow leaves the text alone

    def frame(front):
        lit = smooth((front - t) / SOFT + 1)
        glow = 0.35 * (1 - t) * np.clip(1 - ((t - front) / 0.05) ** 2, 0, 1) * (t > 0.02) * ground_only  # none on the hills, where it would be grey
        ground = night + (full - night) * lit[..., None]
        return ground + (rgb(LIGHT) * 255 - ground) * glow[..., None]

    if kind != "gif":
        import imageio_ffmpeg
        path = os.path.join(HERE, "output", name, "story.mp4" if kind == "story" else "reveal.mp4")
        writer = imageio_ffmpeg.write_frames(path, size, fps=30, codec="libx264", pix_fmt_out="yuv420p", macro_block_size=2, quality=None, bitrate=None,
                                             output_params=["-crf", "17", "-preset", "slow", "-movflags", "+faststart"])
        writer.send(None)
        # the same times as the GIF: 0.7 s river, 3.8 s up, 1 s map, 1.7 s down
        for front in np.interp(np.arange(0, 7.2, 1 / 30), (0, 0.7, 4.5, 5.5, 7.2), (0, 0, 1 + SOFT, 1 + SOFT, 0)):
            writer.send(np.clip((full if front >= 1 + SOFT else frame(front)) + 0.5, 0, 255).astype("uint8").tobytes())
        writer.close()
        print(path, round(os.path.getsize(path) / 1e6, 1), "MB")
        return

    up = [frame(f) for f in np.linspace(0, 1, 44)[1:-1]]
    shots = [(frame(0), 700)] + [(s, 90) for s in up] + [(full, 1000)] + [(s, 80) for s in up[::-2]]  # down at twice the speed
    images = [Image.fromarray(np.clip(s + 0.5, 0, 255).astype("uint8")) for s, _ in shots]
    some = [images[k] for k in (0, 10, 20, 30, 43, 50, 60)]
    sheet = Image.new("RGB", (size[0] * len(some), size[1]))
    for k, i in enumerate(some):
        sheet.paste(i, (k * size[0], 0))
    colours = sheet.quantize(128, Image.Quantize.MEDIANCUT)  # one palette for all frames, so nothing flickers
    images = [i.quantize(palette=colours, dither=Image.Dither.NONE) for i in images]
    path = os.path.join(HERE, "output", name, "reveal.gif")
    images[0].save(path, save_all=True, append_images=images[1:], duration=[d for _, d in shots], loop=0, optimize=False)
    print(path, len(images), "frames", sum(d for _, d in shots) / 1000, "s", round(os.path.getsize(path) / 1e6, 1), "MB")


if __name__ == "__main__":
    main(*sys.argv[1:3])
