"""python test_rem.py: a made-up valley, 1 m per km steep, with a winding river and a terrace 3 m above it."""
import numpy as np
from shapely.geometry import LineString

from rem import downstream, idw, water_levels
from render import PALETTES, rgb

assert (np.diff(downstream(np.array([9, 8, 8.4, 7, 7.2, 5]))) <= 0).all()

bounds, cell = (0, 0, 10000, 6000), 10
x, y = np.meshgrid(np.arange(5, 10000, 10), np.arange(5995, 0, -10))
river = 3000 + 800 * np.sin(x / 1200)
dem = 100 - x / 1000 + np.where(abs(y - river) < 80, 0, 3)
line = LineString([(e, 3000 + 800 * np.sin(e / 1200)) for e in range(0, 10001, 50)])
points, levels = water_levels(line, dem, bounds, cell, 100)
rem = dem - idw(points, levels, bounds, cell, dem.shape)
inner = (x > 2000) & (x < 8000)
assert abs(rem[(abs(y - river) < 30) & inner]).max() < 0.15
assert abs(rem[(abs(y - river) > 120) & (abs(y - river) < 600) & inner] - 3).max() < 0.5


def lightness(colour):  # CIE L*, 0 to 100
    c = rgb(colour)
    y = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4) @ (0.2126, 0.7152, 0.0722)
    return 116 * np.cbrt(y) - 16


steps = np.array([[lightness(c) for c in palette] for palette in PALETTES.values()])
assert (np.diff(steps) < -4).all(), "a palette does not get darker at every step"
assert np.ptp(steps, axis=0).max() < 6, "the palettes differ in lightness"
print("ok, lightness of the palettes:", steps.round().astype(int).tolist())
