"""Relative elevation model (REM) of a river: python rem.py loire-digoin
Follows Dan Coe's IDW method (see README.md). Downloads are kept in data/<name>, results go to output/<name>."""
import json
import os
import sys
import time
import zipfile
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor

import numpy as np
import rasterio
import requests
from pyproj import Transformer
from rasterio.enums import Resampling
from rasterio.features import rasterize
from rasterio.fill import fillnodata
from rasterio.transform import from_bounds as transform_from_bounds, from_origin
from rasterio.warp import reproject
from rasterio.windows import from_bounds
from scipy.ndimage import map_coordinates, median_filter
from shapely.geometry import LineString, MultiLineString, Point, Polygon, box
from shapely.ops import linemerge, polygonize, unary_union

from rivers import RIVERS

HERE = os.path.dirname(os.path.abspath(__file__))
PAD = 3000  # metres of river used beyond the map, so the water surface does not bend at the edges
AGENT = {"User-Agent": "river-rem-script/1.0"}


def save(path, z, bounds, cell, crs):
    with rasterio.open(path + ".part", "w", driver="GTiff", height=z.shape[0], width=z.shape[1], count=1, dtype="float32", crs=crs,
                       transform=from_origin(bounds[0], bounds[3], cell, cell), compress="deflate", predictor=3, tiled=True) as f:
        f.write(z.astype("float32"), 1)
    os.replace(path + ".part", path)


def get(url, **options):
    """The answer of a server, asked again when it is busy."""
    for attempt in range(5):
        r = requests.get(url, timeout=120, headers=AGENT, **options)
        if r.status_code < 500 and r.status_code != 429:
            break
        time.sleep(2 ** attempt)
    return r


def download(urls):
    """The first of these files that exists, kept in data/tiles, or None."""
    folder = os.path.join(HERE, "data", "tiles")
    os.makedirs(folder, exist_ok=True)
    paths = [os.path.join(folder, url.split("/")[2] + "_" + url.split("/")[-1]) for url in urls]
    for path in paths:
        if os.path.exists(path):
            return path
    for url, path in zip(urls, paths):
        r = get(url)
        if r.status_code == 404:
            continue
        r.raise_for_status()
        with open(path + ".part", "wb") as f:
            f.write(r.content)
        os.replace(path + ".part", path)
        return path


def read_km(at):
    """Heights of one square kilometre at 1 m, from a GeoTIFF or from a zip of x y z lines."""
    path, east, north = at
    if path.endswith(".tif"):
        with rasterio.open(path) as f:
            z = f.read(1).astype("float32")
    else:
        z = np.full((1000, 1000), np.nan, "float32")
        with zipfile.ZipFile(path) as files:
            for member in files.namelist():
                if f"_{east}_{north}_" in member.split("/")[-1] and member.endswith(".xyz"):
                    x, y, height = np.fromstring(files.read(member), sep=" ").reshape(-1, 3).T
                    z[((north + 1) * 1000 - y).astype(int), (x - east * 1000).astype(int)] = height
    z[z < -100] = np.nan
    return z


def fetch_tiles(source, bounds, cell, near):
    """Heights from files of 1 km, or 2 km, of one or more states. With near, only the tiles that touch it."""
    x0, y0, x1, y1 = bounds
    squares = [(e, n) for e in range(x0 // 1000, -(-x1 // 1000)) for n in range(y0 // 1000, -(-y1 // 1000))
               if near is None or near.intersects(box(e * 1000, n * 1000, e * 1000 + 1000, n * 1000 + 1000))]
    # e2, n2: the corner of tiles of 2 km, which start at odd eastings and even northings
    wanted = {(square, i): tuple(url.format(e=square[0], n=square[1], e2=square[0] - 1 + square[0] % 2, n2=square[1] - square[1] % 2) for url in urls)
              for square in squares for i, urls in enumerate(source["tiles"])}
    unique = list(set(wanted.values()))
    with ThreadPoolExecutor(8) as pool:
        files = dict(zip(unique, pool.map(download, unique)))
    fine = cell if 1000 % cell == 0 else 1
    z = np.full((round((y1 - y0) / fine), round((x1 - x0) / fine)), np.nan, "float32")
    steps = []

    present = [(square, files[wanted[square, i]]) for square in squares for i in range(len(source["tiles"])) if files[wanted[square, i]]]
    grouped = {}
    with ProcessPoolExecutor(8) as pool:  # processes, because reading text keeps Python busy
        for (square, _), km in zip(present, pool.map(read_km, [(path, *square) for square, path in present])):
            grouped.setdefault(square, []).append(km)
    for (east, north), parts in grouped.items():
        km = parts[0]
        for other in parts[1:]:
            both = np.isfinite(km) & np.isfinite(other)
            if both.sum() > 10000:
                steps.append(float(np.median((other - km)[both])))
            km = np.where(np.isfinite(km), km, other)
        n = 1000 // fine
        km = km.reshape(n, fine, n, fine).mean((1, 3))
        row, col = round((y1 - north * 1000 - 1000) / fine), round((east * 1000 - x0) / fine)
        top, left = max(0, -row), max(0, -col)
        target = z[max(0, row):max(0, row + n), max(0, col):max(0, col + n)]
        target[:] = km[top:top + target.shape[0], left:left + target.shape[1]]

    if steps:
        print(f"CHECK where two states overlap ({len(steps)} km²), the second is {np.median(steps):+.2f} m higher, at most {max(steps, key=abs):+.2f} m")
    k = cell // fine
    return z if k == 1 else z.reshape(z.shape[0] // k, k, z.shape[1] // k, k).mean((1, 3))


def read_cogs(source, bbox, cell, size):
    """One tile out of several large files in another CRS, read at about the cell size from their smaller versions."""
    out = np.full(size, np.nan, "float32")
    with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", GDAL_HTTP_MAX_RETRY="4", GDAL_HTTP_RETRY_DELAY="3"):
        for url in source["cogs"]:
            with rasterio.open("/vsicurl/" + url) as f:
                x0, y0, x1, y1 = Transformer.from_crs(source["crs"], f.crs, always_xy=True).transform_bounds(*bbox)
                x0, x1 = (np.clip((x0 - 20, x1 + 20), f.bounds.left, f.bounds.right) // 10 * 10)
                y0, y1 = (np.clip((y0 - 20, y1 + 20), f.bounds.bottom, f.bounds.top) // 10 * 10)
                if x1 - x0 < cell or y1 - y0 < cell:
                    continue
                shape = round((y1 - y0) / cell), round((x1 - x0) / cell)
                a = f.read(1, window=from_bounds(x0, y0, x1, y1, f.transform), out_shape=shape, resampling=Resampling.average, masked=True)
                part = np.full(size, np.nan, "float32")
                reproject(a.astype("float32").filled(np.nan), part, src_crs=f.crs, src_nodata=np.nan, dst_nodata=np.nan, resampling=Resampling.bilinear,
                          src_transform=transform_from_bounds(x0, y0, x1, y1, shape[1], shape[0]),
                          dst_crs=f"EPSG:{source['crs']}", dst_transform=from_origin(bbox[0], bbox[3], cell, cell))
            out = np.where(np.isnan(out), part, out)
    return out


def fetch_dem(source, bounds, cell, path, near=None):
    """Terrain heights. A WMS is asked for half the cell size and averaged, because the server does not average."""
    if not os.path.exists(path):
        x0, y0, x1, y1 = bounds
        z = np.empty((round((y1 - y0) / cell), round((x1 - x0) / cell)), "float32")
        # cells per tile: the WMS servers fail on much larger ones. The WCS of England refuses parallel requests: few, large, one by one
        n, workers = (1000, source.get("workers", 1)) if "wcs" in source else (500, 8)

        def tile(at):
            i, j = at
            h, w = min(n, z.shape[0] - i), min(n, z.shape[1] - j)
            bbox = (x0 + j * cell, y1 - (i + h) * cell, x0 + (j + w) * cell, y1 - i * cell)
            if "cogs" in source:
                z[i:i + h, j:j + w] = read_cogs(source, bbox, cell, (h, w))
                return
            if "cog" in source:
                with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR"), rasterio.open("/vsicurl/" + source["cog"]) as f:
                    a = f.read(1, window=from_bounds(*bbox, f.transform), out_shape=(h, w), resampling=Resampling.average, masked=True)
                z[i:i + h, j:j + w] = a.astype("float32").filled(np.nan)
                return
            if "wcs" in source:
                r = get(source["wcs"], params=[
                    ("service", "WCS"), ("version", "2.0.1"), ("request", "GetCoverage"), ("format", "image/tiff"), ("CoverageId", source["layer"]),
                    ("subset", f"E({bbox[0]},{bbox[2]})"), ("subset", f"N({bbox[1]},{bbox[3]})"), ("scalefactor", source["native"] / cell if "native" in source else 2 / cell)])  # Navarre answers with at most 1000 x 1000
            else:
                r = get(source["wms"], params=dict(
                    SERVICE="WMS", VERSION="1.3.0", REQUEST="GetMap", STYLES="", CRS=f"EPSG:{source['crs']}", FORMAT="image/geotiff",
                    LAYERS=source["layer"], BBOX=",".join(map(str, bbox)), WIDTH=2 * w, HEIGHT=2 * h))
            r.raise_for_status()
            with rasterio.MemoryFile(r.content) as m, m.open() as f:
                a = f.read(1)
            k = a.shape[0] // h  # 1 where the server is asked for the cells of the map
            z[i:i + h, j:j + w] = a.reshape(h, k, w, k).mean((1, 3))

        if "tiles" in source:
            z = fetch_tiles(source, bounds, cell, near)
        else:
            with ThreadPoolExecutor(workers) as pool:
                list(pool.map(tile, [(i, j) for i in range(0, z.shape[0], n) for j in range(0, z.shape[1], n)]))
        missing = ~np.isfinite(z) | (z < -100)
        z[missing] = np.nan
        if near is None and missing.any():
            print(f"CHECK missing lidar: {missing.mean():.3%} of the map")
            if missing.mean() > 0.005:
                sys.exit("the lidar does not cover all of these bounds")
            z = fillnodata(np.where(missing, 0, z), ~missing, max_search_distance=500)
        save(path, z, bounds, cell, source["crs"])
    with rasterio.open(path) as f:
        return f.read(1)


def fetch_centreline(name, crs, bounds, path, pieces=(0,)):
    """The river line of OpenStreetMap, which is drawn downstream along the middle of the main channel."""
    if not os.path.exists(path):
        w, s, e, n = Transformer.from_crs(crs, 4326, always_xy=True).transform_bounds(*bounds)
        query = f'[out:json][timeout:60];way[waterway=river][name="{name}"]({s},{w},{n},{e});out geom;'
        r = requests.post("https://overpass-api.de/api/interpreter", data={"data": query}, timeout=90, headers=AGENT)
        r.raise_for_status()
        with open(path, "w", encoding="utf8") as f:
            json.dump(r.json(), f)
    with open(path, encoding="utf8") as f:
        ways = json.load(f)["elements"]
    project = Transformer.from_crs(4326, crs, always_xy=True).transform
    lines = [LineString([project(p["lon"], p["lat"]) for p in way["geometry"]]) for way in ways]
    lines = linemerge(lines, directed=True) if len(lines) > 1 else lines[0]
    parts = lines.intersection(box(*bounds))
    parts = sorted(getattr(parts, "geoms", [parts]), key=lambda g: -g.length)
    lengths = [round(p.length / 1000, 1) for p in parts]
    print(f"CHECK centreline: {[lengths[k] for k in pieces]} km used, left out: {[n for k, n in enumerate(lengths) if k not in pieces][:8]} km")
    return MultiLineString([parts[k] for k in pieces])


def downstream(levels):
    """The same levels, never rising downstream: halfway between the falling curves just above and just below them."""
    return (np.minimum.accumulate(levels) + np.maximum.accumulate(levels[::-1])[::-1]) / 2


def water_levels(line, wide, bounds, cell, width):
    """Points along the river, one river width apart, with the height of the water."""
    points = np.array([part.interpolate(d).coords[0][:2] for part in getattr(line, "geoms", [line]) for d in np.arange(0, part.length, width)])
    inside = (points[:, 0] > bounds[0]) & (points[:, 0] < bounds[2]) & (points[:, 1] > bounds[1]) & (points[:, 1] < bounds[3])
    points = points[inside]
    r = max(1, round(width / 2 / cell))
    rows, cols = ((bounds[3] - points[:, 1]) // cell).astype(int), ((points[:, 0] - bounds[0]) // cell).astype(int)
    # a low percentile around the point: the line can cross a gravel bar or a bridge
    raw = np.array([np.nanpercentile(wide[max(0, i - r):i + r + 1, max(0, j - r):j + r + 1], 20) for i, j in zip(rows, cols)])
    points, raw = points[np.isfinite(raw)], raw[np.isfinite(raw)]
    # downstream order: each piece of the line from high to low, and the highest piece first
    piece = np.r_[0, np.cumsum(np.hypot(*np.diff(points, axis=0).T) > 3 * width)]
    runs = [np.flatnonzero(piece == k) for k in range(piece[-1] + 1)]
    runs = sorted((r if raw[r[0]] >= raw[r[-1]] else r[::-1] for r in runs), key=lambda r: -np.median(raw[r]))
    order = np.concatenate(runs)
    points, raw = points[order], raw[order]
    levels = downstream(median_filter(raw, 5, mode="nearest"))
    print(f"CHECK water level: {levels[0]:.1f} m down to {levels[-1]:.1f} m, moved by {np.abs(levels - raw).mean():.2f} m on average, "
          f"{np.abs(levels - raw).max():.2f} m at most")
    return points, levels


def natural_levels(line, piece, slope, points, levels, width):
    """Above a dam the river stands too high to measure from: go on upstream from the highest level with the slope of the free river."""
    upper = line.geoms[piece]
    if Point(upper.coords[0]).distance(Point(points[0])) < Point(upper.coords[-1]).distance(Point(points[0])):
        upper = upper.reverse()
    d = np.arange(width, upper.length, width)
    print(f"CHECK above the dam: {upper.length / 1000:.1f} km from {levels[0]:.1f} m up to {levels[0] + slope * upper.length:.1f} m, gap to the free river {upper.distance(Point(points[0])):.0f} m")
    more = np.array([upper.interpolate(upper.length - v).coords[0][:2] for v in d])
    return np.r_[more[::-1], points], np.r_[(levels[0] + slope * d)[::-1], levels]


def water_mask(names, crs, bounds, cell, shape, path):
    """Where OpenStreetMap has waters of these names, or relations with these numbers."""
    if not os.path.exists(path):
        w, s, e, n = Transformer.from_crs(crs, 4326, always_xy=True).transform_bounds(*bounds)
        query = f'[out:json][timeout:90];(nwr[natural=water][name~"^({"|".join(n for n in names if isinstance(n, str))})$"]({s},{w},{n},{e});' \
                + "".join(f"relation({n});" for n in names if isinstance(n, int)) + ");out geom;"
        r = requests.post("https://overpass-api.de/api/interpreter", data={"data": query}, timeout=120, headers=AGENT)
        r.raise_for_status()
        with open(path, "w", encoding="utf8") as f:
            json.dump(r.json(), f)
    with open(path, encoding="utf8") as f:
        found = json.load(f)["elements"]
    project = Transformer.from_crs(4326, crs, always_xy=True).transform
    areas = []
    for x in found:
        ways = {"outer": [], "inner": []}
        for part in x.get("members", [dict(x, role="outer")]):
            if part.get("geometry") and part["role"] in ways:
                ways[part["role"]].append(LineString([project(p["lon"], p["lat"]) for p in part["geometry"]]))
        outer, inner = (unary_union(list(polygonize(unary_union(ways[k])))) if ways[k] else Polygon() for k in ("outer", "inner"))
        areas.append(outer.difference(inner))
        print(f"CHECK water: {x['tags'].get('name', x['id'])} {areas[-1].intersection(box(*bounds)).area / 1e6:.2f} km2")
    return rasterize([a for a in areas if not a.is_empty], shape, transform=from_origin(bounds[0], bounds[3], cell, cell)).astype(bool)


def idw(points, levels, bounds, cell, shape, power=3):
    """Inverse distance weighting from all points on a grid 10 times coarser, then bilinear, as in the tutorial.
    Power 3, not the usual 2: it halves the error 1.5 km from the river (0.57 to 0.29 m on a made-up valley)."""
    coarse = 10 * cell
    x = np.arange(bounds[0] - coarse / 2, bounds[2] + coarse, coarse)
    y = np.arange(bounds[3] + coarse / 2, bounds[1] - coarse, -coarse)
    surface = np.empty((len(y), len(x)))
    for i, north in enumerate(y):
        weight = ((x[:, None] - points[:, 0]) ** 2 + (north - points[:, 1]) ** 2 + 1) ** (-power / 2)
        surface[i] = weight @ levels / weight.sum(1)
    rows, cols = (np.arange(shape[0]) + 0.5) / 10 + 0.5, (np.arange(shape[1]) + 0.5) / 10 + 0.5
    fine = np.empty(shape, "float32")
    for i in range(0, shape[0], 500):
        fine[i:i + 500] = map_coordinates(surface, np.meshgrid(rows[i:i + 500], cols, indexing="ij"), order=1)
    return fine


def main(name):
    river = RIVERS[name]
    source, bounds, cell = river["source"], river["bounds"], river["cell"]
    data, output = os.path.join(HERE, "data", name), os.path.join(HERE, "output", name)
    os.makedirs(data, exist_ok=True)
    os.makedirs(output, exist_ok=True)
    around = (bounds[0] - PAD, bounds[1] - PAD, bounds[2] + PAD, bounds[3] + PAD)
    line = fetch_centreline(river["osm_name"], source["crs"], around, os.path.join(data, "river.json"), river.get("pieces", (0,)))
    if "dam" in river:
        everything = fetch_centreline(river["osm_name"], source["crs"], around, os.path.join(data, "river.json"), (0, 1))
    dem = fetch_dem(source, bounds, cell, os.path.join(data, "dem.tif"))
    wide = fetch_dem(source, around, 5, os.path.join(data, "wide.tif"), line.buffer(river["width"]))
    points, levels = water_levels(line, wide, around, 5, river["width"])
    if "dam" in river:
        points, levels = natural_levels(everything, *river["dam"], points, levels, river["width"])
    rem = dem - idw(points, levels, bounds, cell, dem.shape)
    rows, cols = ((bounds[3] - points[:, 1]) / cell).astype(int), ((points[:, 0] - bounds[0]) / cell).astype(int)
    ok = (rows >= 0) & (rows < dem.shape[0]) & (cols >= 0) & (cols < dem.shape[1])
    on_river = rem[rows[ok], cols[ok]]
    print(f"CHECK height above the river on its own centreline, should be near 0: median {np.median(on_river):.2f} m, "
          f"10% to 90% {np.percentile(on_river, 10):.2f} to {np.percentile(on_river, 90):.2f} m")
    if "waters" in river:
        rem[water_mask(river["waters"], source["crs"], bounds, cell, dem.shape, os.path.join(data, "waters.json"))] = 0
    save(os.path.join(output, "rem.tif"), rem, bounds, cell, source["crs"])
    np.savetxt(os.path.join(output, "water_levels.csv"), np.c_[points, levels], "%.2f", ",", header="x,y,level", comments="")


if __name__ == "__main__":
    main(sys.argv[1])
