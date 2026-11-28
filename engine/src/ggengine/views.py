"""gg-views: the control room's views of every unexplained event (backlog P-15; decisions T36, T38, T40, T41).

A person decides in seconds between dismissing a finding, waiting for the next free look, a paid ICEYE image, a
drone and a visit. The summer true colour (gg-layers images) is the weakest view for that, so this command writes
the other kinds the contract allows, on the same footprint as the true colour (the span and 250 m around it):

- `change` (after): the Sentinel-2 moisture index (NDMI) drop between the summer medians. Grey where it fell by
  less than 0.04, pale yellow to dark red as the drop grows to 0.30; the pixels the engine's own rule calls
  changed (layers.changed_pixels, layers.drop_small_patches in the span's zone) ringed in black; the span's
  corridor outlined in blue; transparent where a summer had too few clear looks.
- `false_colour` (before, after): the shortwave-infrared false colour (B12, B8A, B04) summer median. Forest is
  green, felling and bare ground turn pink and brown; one fixed stretch, so before and after compare.
- `scene_true_colour` (before, after): the single Sentinel-2 scene with the most clear ground over the box, not a
  median that blurs. For a finding of the per-pass radar, "after" is the clearest snow-free scene after its first
  sighting when one has at least half the box clear, else the clearest of the summer after; `source` says which.
- `radar_vh` (before, after): Sentinel-1 VH in dB, the median of one relative orbit's passes in the 60 days
  before the first sighting and in the 60 days from it (without a sighting: the 60 days before 1 June of the
  summer after, and the last 60 days), from the per-pass images gg-layers s1-pass-fetch already cached (no
  processing units); the orbit with the most passes in the two windows; grey on a fixed dB stretch.
- `orthophoto` (before): MML's open orthophoto, only when MML_API_KEY is set.

Deterministic and testable: the colouring, stretching, outlining, the choice of orbit, passes and scene are pure
functions; no language model and no learned enhancement (decision T28): a larger display pixel is plain pixel
repetition. Every fetch is cached under data/raw/views (the summer index tiles of gg-layers are read where they
are), so a rerun spends nothing, and rows are replaced in place.
"""

from __future__ import annotations

import argparse
import base64
import io
import json
import os
import re
import struct
import tarfile
import urllib.error
import urllib.parse
import urllib.request
import warnings
import zlib
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import numpy as np
from scipy import ndimage

from . import layers, sentinel
from .cli import IMAGE_MARGIN_M, RAW, image_box
from .overpass_fetch import PASS_GRID_M, decode_db
from .sources import USER_AGENT
from .runlog import recorded

KINDS = ("change", "false_colour", "scene_true_colour", "radar_vh", "orthophoto")
MAX_PNG_BYTES = 2 * 1024 * 1024  # the contract's limit (db/migrations/003_event_image.sql)
GRID_M = sentinel.GRID_M  # the Sentinel-2 index grid and the image box's grid
COPERNICUS = "Contains modified Copernicus Sentinel data {}"
MML = "© Maanmittauslaitos"
SUMMER = ((6, 1), (9, 1))  # 1 June up to 1 September, as the summer medians elsewhere in the engine
VIEWS_RAW = "views"  # this command's own caches under data/raw

# The change view.
CHANGE_SOURCE = "sentinel-2-l2a:ndmi-drop-summer-median"
CHANGE_SCALE = 8  # display pixels per 20 m pixel (2.5 m each), so the rings and the corridor line can be drawn
DROP_SHOWN = 0.04  # an NDMI drop below this is grey: within the noise of a summer median
DROP_FULL = 0.30  # the drop at the ramp's darkest red
RAMP = np.array([(255, 255, 178), (254, 204, 92), (253, 141, 60), (240, 59, 32), (189, 0, 38)], dtype=float)
GREY = (150, 150, 150)
CHANGED_RGB = (0, 0, 0)
CORRIDOR_RGB = (0, 114, 178)
LINE_PX = 2

# The shortwave-infrared false colour: the median of clear observations (vegetation, bare, water, unclassified or
# snow; no cloud, shadow or missing data) of B12, B8A and B04, each scaled by one fixed gain so before and after
# compare: full brightness at reflectance 0.30 (B12), 0.45 (B8A) and 0.20 (B04). A pixel with no clear observation
# is transparent.
FALSE_COLOUR_SOURCE = "sentinel-2-l2a:swir-false-colour-summer-median"
EVAL_S2_FALSE_COLOUR = """//VERSION=3
function setup() {
  return {input: [{bands: ["B04", "B8A", "B12", "SCL", "dataMask"]}],
          output: {bands: 4, sampleType: "AUTO"}, mosaicking: "ORBIT"};
}
var CLEAR = {4: 1, 5: 1, 6: 1, 7: 1, 11: 1};
function median(v) {
  v.sort(function (a, b) { return a - b; });
  var m = Math.floor(v.length / 2);
  return v.length % 2 ? v[m] : (v[m - 1] + v[m]) / 2;
}
function evaluatePixel(samples) {
  var r = [], g = [], b = [];
  for (var i = 0; i < samples.length; i++) {
    var s = samples[i];
    if (s.dataMask !== 1 || !CLEAR[s.SCL]) continue;
    r.push(s.B12); g.push(s.B8A); b.push(s.B04);
  }
  if (r.length === 0) return [0, 0, 0, 0];
  return [median(r) / 0.30, median(g) / 0.45, median(b) / 0.20, 1];
}
"""

# The clearest scene. First, per scene (ORBIT mosaicking: one sample per UTC day) and pixel: 0 no data, 1 data but
# not clear ground, 2 clear ground, with the scenes' days as user data. Clear ground is vegetation, bare ground or
# water in the scene classification (cloud, shadow, cirrus, snow and unclassified are not) with blue reflectance
# under HAZE_B02: the classification calls thin cloud and haze bare or unclassified, and on the demo line a hazy
# day (event 7, 27.8.2026) had 7% of its "clear" pixels over 0.08 against 0.1% on clear days. The scene with the
# largest share of clear pixels over the whole box wins; among those within CLEAR_TIE of it, the latest, the
# freshest look at the ground.
SCENE_SOURCE = "sentinel-2-l2a:clearest-scene"
MAX_SCENES = 128
MIN_SCENE_CLEAR = 0.5  # a scene after the radar's first sighting counts only with at least this share clear
CLEAR_TIE = 0.02  # one cloudy pixel more is no reason to show an older scene
HAZE_B02 = 0.08
SNOW_FREE = ((5, 1), (10, 15))  # the snow-free season on the demo line, both days included
SCENE_MAX_CLOUD = 80  # the granules' own cloud cover, the same filter for the flags and for the image
EVAL_S2_CLEAR_FLAGS = """//VERSION=3
function setup() {
  return {input: [{bands: ["B02", "SCL", "dataMask"]}],
          output: {id: "default", bands: __N__, sampleType: "UINT8"}, mosaicking: "ORBIT"};
}
function updateOutputMetadata(scenes, inputMetadata, outputMetadata) {
  outputMetadata.userData = {dates: scenes.map(function (s) { return s.date.toISOString(); })};
}
var CLEAR = {4: 1, 5: 1, 6: 1};
function evaluatePixel(samples) {
  var out = new Array(__N__).fill(0);
  for (var i = 0; i < samples.length && i < __N__; i++) {
    var s = samples[i];
    if (s.dataMask === 1) out[i] = CLEAR[s.SCL] && s.B02 < __HAZE__ ? 2 : 1;
  }
  return out;
}
""".replace("__N__", str(MAX_SCENES)).replace("__HAZE__", str(HAZE_B02))
# Then that day's scene in true colour, with the same sqrt(3.5 x) stretch as the summer true colour, clouds as they
# were; transparent only where it has no data. The same day, filter and mosaicking as the flags, so it is the very
# mosaic the flags judged.
EVAL_S2_SCENE = """//VERSION=3
function setup() {
  return {input: [{bands: ["B02", "B03", "B04", "dataMask"]}], output: {bands: 4, sampleType: "AUTO"},
          mosaicking: "ORBIT"};
}
function evaluatePixel(samples) {
  if (samples.length === 0 || samples[0].dataMask !== 1) return [0, 0, 0, 0];
  var s = samples[0];
  return [Math.sqrt(3.5 * s.B04), Math.sqrt(3.5 * s.B03), Math.sqrt(3.5 * s.B02), 1];
}
"""

# The radar.
RADAR_SOURCE = "sentinel-1-grd:vh-gamma0-median"
RADAR_WINDOW_DAYS = 60
VH_DB_RANGE = (-25.0, -10.0)  # black to white: open water and fresh clearing are dark, standing forest is light
MIN_RADAR_COVER = 0.5  # of the box with a value, or the view is not written
PASS_TILE = re.compile(r"^(\d+)_(\d+)_(\d+)x(\d+)_o(\d+)_(\d{4})_(\d+)\.tif$")
S2_TILE = re.compile(r"^(\d+)_(\d+)_(\d+)x(\d+)\.tif$")

# MML's open orthophoto through its WMS (GG_MML_ORTHO_WMS_URL), the key as HTTP basic user name, never in a URL.
ORTHO_SOURCE = "mml:orthophoto"
ORTHO_LAYER = "ortokuva_vari"
ORTHO_RES_M = (1.0, 2.0, 4.0)  # tried in order until the PNG fits the contract's limit
ORTHO_MAX_AGE_YEARS = 6  # the service does not say the year of photography; MML renews them every few years
TIMEOUT_S = 120


class Skip(Exception):
    """A view that cannot be made for an event, with the reason for the summary."""


# Pure functions: images.

def encode_png(rgba: np.ndarray) -> bytes:
    """An [h, w, 4] (RGBA) or [h, w, 3] (RGB) uint8 array as a PNG, deterministic (no filter, zlib level 9)."""
    a = np.ascontiguousarray(rgba, dtype=np.uint8)
    if a.ndim != 3 or a.shape[2] not in (3, 4):
        raise ValueError("expects an [h, w, 3 or 4] array")
    h, w, c = a.shape
    rows = np.concatenate([np.zeros((h, 1), dtype=np.uint8), a.reshape(h, w * c)], axis=1)

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))

    header = struct.pack(">IIBBBBB", w, h, 8, 6 if c == 4 else 2, 0, 0, 0)
    return (sentinel.PNG_SIGNATURE + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(rows.tobytes(), 9))
            + chunk(b"IEND", b""))


def ring(mask: np.ndarray, width: int = LINE_PX, outside: bool = False) -> np.ndarray:
    """The band `width` pixels wide along the edge of `mask`: just inside it, or just outside it. The image's own
    border is not an edge."""
    st = np.ones((3, 3), dtype=bool)
    if not mask.any():
        return np.zeros_like(mask, dtype=bool)
    if outside:
        return ndimage.binary_dilation(mask, st, iterations=width) & ~mask
    return mask & ~ndimage.binary_erosion(mask, st, iterations=width, border_value=1)


def drop_colours(drop: np.ndarray) -> np.ndarray:
    """[h, w, 3] colours of an NDMI drop: grey below DROP_SHOWN (and where unknown), then the ramp from pale
    yellow to dark red at DROP_FULL and beyond."""
    with np.errstate(invalid="ignore"):
        shown = drop >= DROP_SHOWN
    t = np.nan_to_num(np.clip((drop - DROP_SHOWN) / (DROP_FULL - DROP_SHOWN), 0.0, 1.0)) * (len(RAMP) - 1)
    i = np.minimum(t.astype(int), len(RAMP) - 2)
    f = (t - i)[..., None]
    rgb = RAMP[i] * (1 - f) + RAMP[i + 1] * f
    rgb[~shown] = GREY
    return np.rint(rgb).astype(np.uint8)


def render_change(delta: np.ndarray, valid: np.ndarray, changed: np.ndarray, corridor_up: np.ndarray,
                  scale: int = CHANGE_SCALE) -> np.ndarray:
    """The change view as [h * scale, w * scale, 4] RGBA from the NDMI change (after - before), the pixels both
    summers could judge, the pixels the rule calls changed, and the corridor rasterised on the display grid."""
    rgb = drop_colours(-delta)
    alpha = np.where(valid, 255, 0).astype(np.uint8)
    img = np.concatenate([rgb, alpha[..., None]], axis=2).repeat(scale, axis=0).repeat(scale, axis=1)
    img[ring(corridor_up)] = (*CORRIDOR_RGB, 255)
    img[ring(changed.repeat(scale, axis=0).repeat(scale, axis=1), outside=True)] = (*CHANGED_RGB, 255)
    return img


def grey_db(db: np.ndarray, lo: float = VH_DB_RANGE[0], hi: float = VH_DB_RANGE[1]) -> np.ndarray:
    """[h, w, 4] RGBA grey of dB values on a fixed stretch: lo black, hi white, NaN transparent."""
    v = np.nan_to_num(np.clip((db - lo) / (hi - lo), 0.0, 1.0))
    g = np.rint(v * 255).astype(np.uint8)
    a = np.where(np.isfinite(db), 255, 0).astype(np.uint8)
    return np.stack([g, g, g, a], axis=2)


def paste(dst: np.ndarray, covered: np.ndarray, src: np.ndarray, row0: int, col0: int) -> None:
    """Copies `src` ([..., h, w]) into `dst` ([..., H, W]) with its top left pixel at (row0, col0) of dst, only
    where dst is not covered yet, and marks what it covered. What falls outside dst is dropped."""
    big_h, big_w = covered.shape
    h, w = src.shape[-2:]
    r0, r1 = max(0, row0), min(big_h, row0 + h)
    c0, c1 = max(0, col0), min(big_w, col0 + w)
    if r0 >= r1 or c0 >= c1:
        return
    free = ~covered[r0:r1, c0:c1]
    part = src[..., r0 - row0:r1 - row0, c0 - col0:c1 - col0]
    dst[..., r0:r1, c0:c1] = np.where(free, part, dst[..., r0:r1, c0:c1])
    covered[r0:r1, c0:c1] = True


def offset(box: sentinel.Box, tile_minx: float, tile_maxy: float, res_m: float) -> tuple[int, int]:
    """(row, column) of a tile's top left pixel on the box's grid of `res_m`."""
    return int(round((box.maxy - tile_maxy) / res_m)), int(round((tile_minx - box.minx) / res_m))


def overlaps(box: sentinel.Box, minx: float, miny: float, maxx: float, maxy: float) -> bool:
    return minx < box.maxx and maxx > box.minx and miny < box.maxy and maxy > box.miny


def box_name(box: sentinel.Box) -> str:
    return f"{int(box.minx)}_{int(box.miny)}_{box.width}x{box.height}"


def years_text(first: date, last: date) -> str:
    """The years of an attribution: '2026' or '2025-2026'."""
    return str(first.year) if first.year == last.year else f"{first.year}-{last.year}"


# Pure functions: what to show.

def summer(year: int) -> tuple[date, date]:
    """The summer window [1 June, 1 September)."""
    return date(year, *SUMMER[0]), date(year, *SUMMER[1])


def radar_windows(first_seen: date | None, newest: date, no_sighting_before: date,
                  days: int = RADAR_WINDOW_DAYS) -> tuple[tuple[date, date], tuple[date, date]]:
    """The radar's (before, after) windows [from, to): the `days` before the first sighting and the `days` from it;
    without a sighting, the `days` before `no_sighting_before` and the last `days` up to the newest pass."""
    span = timedelta(days=days)
    if first_seen is not None:
        return (first_seen - span, first_seen), (first_seen, first_seen + span)
    end = newest + timedelta(days=1)
    return (no_sighting_before - span, no_sighting_before), (end - span, end)


def in_window(days: list[str], window: tuple[date, date]) -> list[str]:
    """The ISO days inside [from, to), in order."""
    a, b = window[0].isoformat(), window[1].isoformat()
    return sorted(d for d in days if a <= d < b)


def choose_orbit(days_by_orbit: dict[int, list[str]], before: tuple[date, date],
                 after: tuple[date, date]) -> int | None:
    """The relative orbit with the most passes in the two windows together, among those with at least one pass in
    each; on a tie the lowest orbit number. None when no orbit has passes on both sides."""
    best = None
    for orbit in sorted(days_by_orbit):
        nb, na = len(in_window(days_by_orbit[orbit], before)), len(in_window(days_by_orbit[orbit], after))
        if nb and na and (best is None or nb + na > best[0]):
            best = (nb + na, orbit)
    return best[1] if best else None


def scene_after_window(first_seen: date, today: date) -> tuple[date, date] | None:
    """[from, to) of the snow-free season from the first sighting on, up to today; None when nothing is left."""
    start = max(first_seen, date(first_seen.year, *SNOW_FREE[0]))
    end = min(date(first_seen.year, *SNOW_FREE[1]) + timedelta(days=1), today + timedelta(days=1))
    return (start, end) if start < end else None


@dataclass(frozen=True)
class Scene:
    day: date  # UTC
    clear_share: float  # of the whole box: a scene that covers only part of it counts its gap as not clear


def best_scene(flags: np.ndarray, dates: list[str], tie: float = CLEAR_TIE) -> Scene | None:
    """The scene with the largest share of clear pixels over the box from per-scene flags ([n, h, w]: 0 no data,
    1 not clear, 2 clear, in the order of `dates`); among the scenes within `tie` of the largest share, the latest.
    None when there is no scene."""
    n = min(len(dates), flags.shape[0])
    if n == 0:
        return None
    shares = (flags[:n] == 2).reshape(n, -1).mean(axis=1)
    near = [i for i in range(n) if shares[i] >= shares.max() - tie - 1e-12]
    k = max(near, key=lambda i: (dates[i], shares[i]))
    return Scene(date.fromisoformat(dates[k][:10]), float(shares[k]))


def ortho_request(endpoint: str, bbox: tuple[float, float, float, float], res_m: float,
                  layer: str = ORTHO_LAYER) -> tuple[str, int, int]:
    """The WMS 1.3.0 GetMap URL of an EPSG:3067 box (easting first) as PNG, and its width and height. The key is
    not in it."""
    minx, miny, maxx, maxy = bbox
    w, h = int(round((maxx - minx) / res_m)), int(round((maxy - miny) / res_m))
    q = {"service": "WMS", "version": "1.3.0", "request": "GetMap", "layers": layer, "styles": "",
         "crs": "EPSG:3067", "bbox": f"{minx:.0f},{miny:.0f},{maxx:.0f},{maxy:.0f}", "width": str(w),
         "height": str(h), "format": "image/png"}
    return endpoint + ("&" if "?" in endpoint else "?") + urllib.parse.urlencode(q), w, h


def ortho_bbox(bounds_3067, step_m: float = max(ORTHO_RES_M)) -> tuple[float, float, float, float]:
    """The EPSG:3067 bounding box of a footprint, snapped outward to `step_m` so every resolution fits whole pixels."""
    minx, miny, maxx, maxy = bounds_3067.bounds
    return ((minx // step_m) * step_m, (miny // step_m) * step_m,
            -((-maxx) // step_m) * step_m, -((-maxy) // step_m) * step_m)


# Fetching and reading, cached under data/raw.

def _write(path: Path, content: bytes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(path.suffix + ".part")
    part.write_bytes(content)
    part.rename(path)
    return path


def _s2_data(t0: datetime, t1: datetime, max_cloud: int | None = 80) -> dict:
    f = {"timeRange": {"from": t0.strftime("%Y-%m-%dT%H:%M:%SZ"), "to": t1.strftime("%Y-%m-%dT%H:%M:%SZ")}}
    if max_cloud is not None:
        f["maxCloudCoverage"] = max_cloud
    return {"type": "sentinel-2-l2a", "dataFilter": f}


def _utc(d: date) -> datetime:
    return datetime(d.year, d.month, d.day, tzinfo=timezone.utc)


def fetch_png(client: sentinel.Cdse, box: sentinel.Box, data: dict, evalscript: str, res_m: float,
              path: Path) -> Path:
    """One Process API PNG of the box at `res_m`, cached at `path`."""
    if path.exists():
        return path
    request = sentinel._request(box, data, evalscript)
    request["output"]["width"] = int(round((box.maxx - box.minx) / res_m))
    request["output"]["height"] = int(round((box.maxy - box.miny) / res_m))
    request["output"]["responses"][0]["format"]["type"] = "image/png"
    content = client.process(request, accept="image/png")
    if not content.startswith(sentinel.PNG_SIGNATURE):
        raise SystemExit(f"{path.name}: the response is not a PNG: {content[:200]!r}")
    return _write(path, content)


def read_tar(content: bytes) -> tuple[bytes, dict]:
    """The GeoTIFF and the user data from a Process API tar response."""
    tiff, user = None, None
    with tarfile.open(fileobj=io.BytesIO(content)) as tf:
        for m in tf.getmembers():
            f = tf.extractfile(m)
            if f is None:
                continue
            if m.name.endswith(".tif"):
                tiff = f.read()
            elif m.name.endswith(".json"):
                user = json.load(f)
    if tiff is None or user is None:
        raise SystemExit("the Process API response lacks the image or its user data")
    return tiff, user


def fetch_scene_flags(client: sentinel.Cdse, box: sentinel.Box, window: tuple[date, date],
                      folder: Path) -> tuple[np.ndarray, list[str]]:
    """Per scene in [from, to) and pixel of the box (20 m): the clear flags, and the scenes' times; cached."""
    import rasterio
    from rasterio.io import MemoryFile

    sub = folder / f"{window[0]}_{window[1]}"
    tif, meta = sub / f"{box_name(box)}.tif", sub / f"{box_name(box)}.json"
    if not (tif.exists() and meta.exists()):
        request = sentinel._request(box, _s2_data(_utc(window[0]), _utc(window[1]), SCENE_MAX_CLOUD),
                                    EVAL_S2_CLEAR_FLAGS)
        request["output"]["responses"] = [{"identifier": "default", "format": {"type": "image/tiff"}},
                                          {"identifier": "userdata", "format": {"type": "application/json"}}]
        tiff, user = read_tar(client.process(request, accept="application/tar"))
        with MemoryFile(tiff) as mf, mf.open() as ds:
            ds.count  # a GeoTIFF that does not open fails here, before it is cached
        _write(tif, tiff)
        meta.write_text(json.dumps({"dates": user.get("dates", []), "window": [str(window[0]), str(window[1])]}))
    with rasterio.open(tif) as ds:
        flags = ds.read()
    return flags, json.loads(meta.read_text())["dates"]


def s2_summer(box: sentinel.Box, year: int, raw: Path, fetch) -> tuple[np.ndarray, str]:
    """(NDMI, NDVI, clear count) of the summer median on the box's 20 m grid: pasted from the cached six-span tiles
    when they cover the box, else `fetch(box, year, path)` for the box itself. Returns the array and where it
    came from."""
    import rasterio

    dst = np.full((3, box.height, box.width), np.nan, dtype=np.float32)
    covered = np.zeros((box.height, box.width), dtype=bool)
    own = raw / VIEWS_RAW / "s2_summer" / str(year)
    for folder in (raw / "s2" / str(year), own):
        for p in sorted(folder.glob("*.tif")):
            m = S2_TILE.match(p.name)
            if not m:
                continue
            minx, miny, w, h = map(int, m.groups())
            if not overlaps(box, minx, miny, minx + w * GRID_M, miny + h * GRID_M):
                continue
            with rasterio.open(p) as ds:
                a, t = ds.read().astype(np.float32), ds.transform
            paste(dst, covered, a, *offset(box, t.c, t.f, GRID_M))
            if covered.all():
                return dst, "cached tiles"
    path = fetch(box, year, own / f"{box_name(box)}.tif")
    with rasterio.open(path) as ds:
        return ds.read().astype(np.float32), "fetched for the box"


@dataclass(frozen=True)
class PassTile:
    path: Path
    minx: float
    miny: float
    maxx: float
    maxy: float
    orbit: int
    year: int


def parse_pass_tile(path: Path) -> PassTile | None:
    """A cached per-pass image from its name `<minx>_<miny>_<w>x<h>_o<orbit>_<year>_<n>.tif` (w, h on 20 m)."""
    m = PASS_TILE.match(path.name)
    if not m:
        return None
    minx, miny, w, h, orbit, year, _ = map(int, m.groups())
    return PassTile(path, minx, miny, minx + w * GRID_M, miny + h * GRID_M, orbit, year)


@dataclass(frozen=True)
class RadarView:
    db: np.ndarray  # [h, w] VH in dB on the box's 10 m grid, NaN where no pass had data
    orbit: int
    days: list[str]


def radar_views(box: sentinel.Box, img_dir: Path, first_seen: date | None,
                no_sighting_before: date) -> tuple[RadarView, RadarView]:
    """(before, after) VH medians of the box from the cached per-pass tiles; raises Skip when it cannot."""
    import rasterio

    tiles = [t for t in (parse_pass_tile(p) for p in sorted(img_dir.glob("*.tif")))
             if t and overlaps(box, t.minx, t.miny, t.maxx, t.maxy)]
    if not tiles:
        raise Skip("no cached per-pass radar tile covers the box")
    days_of = {t.path: json.loads(t.path.with_suffix(".json").read_text())["days"] for t in tiles}
    by_orbit: dict[int, set[str]] = defaultdict(set)
    for t in tiles:
        by_orbit[t.orbit].update(days_of[t.path])
    newest = date.fromisoformat(max(d for ds in by_orbit.values() for d in ds))
    before_w, after_w = radar_windows(first_seen, newest, no_sighting_before)
    orbit = choose_orbit({o: sorted(d) for o, d in by_orbit.items()}, before_w, after_w)
    if orbit is None:
        raise Skip(f"no relative orbit has a cached pass both in {before_w[0]}..{before_w[1]} and in "
                   f"{after_w[0]}..{after_w[1]}")
    h, w = int(round(box.height * GRID_M / PASS_GRID_M)), int(round(box.width * GRID_M / PASS_GRID_M))
    extents = sorted({(t.minx, t.miny, t.maxx, t.maxy) for t in tiles if t.orbit == orbit})
    out = []
    for window in (before_w, after_w):
        dst = np.full((h, w), np.nan, dtype=np.float32)
        covered = np.zeros((h, w), dtype=bool)
        used: set[str] = set()
        for ext in extents:
            vh, tf = [], None
            for t in (t for t in tiles if t.orbit == orbit and (t.minx, t.miny, t.maxx, t.maxy) == ext):
                days = days_of[t.path]
                wanted = set(in_window(days, window))
                keep = [i for i, d in enumerate(days) if d in wanted]
                if not keep:
                    continue
                with rasterio.open(t.path) as ds:
                    tf = ds.transform
                    a = decode_db(ds.read([2 * i + 2 for i in keep]))  # band 2i+1 (1-based 2i+2) is the VH of day i
                vh.append(a)
                used.update(days[i] for i in keep)
            if not vh:
                continue
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", RuntimeWarning)  # a pixel no pass saw stays NaN
                med = np.nanmedian(np.concatenate(vh, axis=0), axis=0)
            paste(dst, covered, med, *offset(box, tf.c, tf.f, PASS_GRID_M))
        if not used or np.isfinite(dst).mean() < MIN_RADAR_COVER:
            share = float(np.isfinite(dst).mean())
            raise Skip(f"the cached passes of orbit {orbit} cover {share:.0%} of the box in "
                       f"{window[0]}..{window[1]}, under {MIN_RADAR_COVER:.0%}")
        out.append(RadarView(dst, orbit, sorted(used)))
    return out[0], out[1]


def fetch_orthophoto(endpoint: str, key: str, bbox: tuple[float, float, float, float],
                     folder: Path) -> tuple[bytes, float]:
    """MML's orthophoto of an EPSG:3067 box as PNG at the finest resolution that fits the contract; cached."""
    auth = "Basic " + base64.b64encode(f"{key}:".encode()).decode()
    for res in ORTHO_RES_M:
        url, w, h = ortho_request(endpoint, bbox, res)
        path = folder / f"{bbox[0]:.0f}_{bbox[1]:.0f}_{w}x{h}.png"
        if not path.exists():
            req = urllib.request.Request(url, headers={"Authorization": auth, "User-Agent": USER_AGENT})
            try:
                with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
                    content = resp.read()
            except urllib.error.HTTPError as err:
                raise Skip(f"the orthophoto service answered {err.code}") from err
            if not content.startswith(sentinel.PNG_SIGNATURE):
                raise Skip(f"the orthophoto service did not answer with a PNG: {content[:120]!r}")
            _write(path, content)
        png = path.read_bytes()
        if len(png) <= MAX_PNG_BYTES:
            return png, res
    raise Skip("the orthophoto is over 2 MB even at the coarsest resolution")


# The command.

@dataclass(frozen=True)
class Event:
    event_id: int
    span_id: str
    box: sentinel.Box
    bounds_wkt: str  # the box's footprint in EPSG:3067
    first_seen_at: datetime | None
    per_pass: bool  # its observation comes from the per-pass radar
    zones: layers.SpanZones | None


@dataclass
class Context:
    client: sentinel.Cdse
    raw: Path
    before: int
    after: int
    today: date


def row(ev: Event, kind: str, role: str, source: str, taken_from: date, taken_to: date, png: bytes,
        attribution: str, bounds_wkt: str | None = None) -> dict:
    """One event_image row; raises Skip when the PNG is over the contract's limit."""
    if len(png) > MAX_PNG_BYTES:
        raise Skip(f"{role}: the PNG is {len(png)} bytes, over the contract's 2 MB")
    w, h = sentinel.png_size(png)
    return {"event_id": ev.event_id, "kind": kind, "role": role, "source": source,
            "taken_from": taken_from.isoformat(), "taken_to": taken_to.isoformat(),
            "bounds": bounds_wkt or ev.bounds_wkt, "width_px": w, "height_px": h, "png": png,
            "attribution": attribution}


def change_rows(ctx: Context, ev: Event) -> tuple[list[dict], dict]:
    from rasterio.features import geometry_mask
    from rasterio.transform import from_origin

    if ev.zones is None:
        raise Skip("the event's span has no zones in the database")
    box = ev.box

    def fetch(b, year, path):
        return sentinel.fetch_s2_summer(ctx.client, b, year, path)

    before, src_b = s2_summer(box, ctx.before, ctx.raw, fetch)
    after, src_a = s2_summer(box, ctx.after, ctx.raw, fetch)
    changed, valid, delta = layers.changed_pixels(before, after)
    if not valid.any():
        raise Skip("no pixel of the box has enough clear looks in both summers")
    shape = (box.height, box.width)
    tf = from_origin(box.minx, box.maxy, GRID_M, GRID_M)
    zone = (geometry_mask([ev.zones.zone], out_shape=shape, transform=tf, invert=True)
            if not ev.zones.zone.is_empty else np.zeros(shape, dtype=bool))
    kept = layers.drop_small_patches(changed, zone)
    up = (box.height * CHANGE_SCALE, box.width * CHANGE_SCALE)
    tf_up = from_origin(box.minx, box.maxy, GRID_M / CHANGE_SCALE, GRID_M / CHANGE_SCALE)
    corridor = (geometry_mask([ev.zones.corridor], out_shape=up, transform=tf_up, invert=True)
                if not ev.zones.corridor.is_empty else np.zeros(up, dtype=bool))
    corridor_20 = (geometry_mask([ev.zones.corridor], out_shape=shape, transform=tf, invert=True)
                   if not ev.zones.corridor.is_empty else np.zeros(shape, dtype=bool))
    png = encode_png(render_change(delta, valid, kept, corridor))
    source = (f"{CHANGE_SOURCE} {ctx.before} to {ctx.after}: grey under a {DROP_SHOWN} drop, yellow to red up to "
              f"{DROP_FULL}; black ring: the pixels the rule calls changed; blue: the corridor")
    b0, a1 = summer(ctx.before)[0], summer(ctx.after)[1] - timedelta(days=1)
    rows = [row(ev, "change", "after", source, b0, a1, png, COPERNICUS.format(years_text(b0, a1)))]
    return rows, {"changed_px": int(kept.sum()), "changed_px_in_corridor": int((kept & corridor_20).sum()),
                  "valid_share": round(float(valid.mean()), 2), "summers_from": [src_b, src_a]}


def false_colour_rows(ctx: Context, ev: Event) -> tuple[list[dict], dict]:
    rows = []
    for role, year in (("before", ctx.before), ("after", ctx.after)):
        t0, t1 = summer(year)
        path = fetch_png(ctx.client, ev.box, _s2_data(_utc(t0), _utc(t1)), EVAL_S2_FALSE_COLOUR, 10.0,
                         ctx.raw / VIEWS_RAW / "s2_swir" / str(year) / f"{box_name(ev.box)}.png")
        rows.append(row(ev, "false_colour", role, FALSE_COLOUR_SOURCE, t0, t1 - timedelta(days=1),
                        path.read_bytes(), COPERNICUS.format(year)))
    return rows, {}


def scene_rows(ctx: Context, ev: Event) -> tuple[list[dict], list[tuple[str, str]], dict]:
    folder = ctx.raw / VIEWS_RAW
    rows, skips, info = [], [], {}
    candidates = {"before": [(summer(ctx.before), 0.0, f"the clearest of summer {ctx.before}")]}
    after = [(summer(ctx.after), 0.0, f"the clearest of summer {ctx.after}")]
    if ev.per_pass and ev.first_seen_at is not None:
        seen = ev.first_seen_at.astimezone(timezone.utc).date()
        w = scene_after_window(seen, ctx.today)
        if w is None:
            after[0] = (after[0][0], 0.0, f"the clearest of summer {ctx.after}: no snow-free season was left "
                                          f"after the radar's first sighting on {seen}")
        else:
            fallback = (f"the clearest of summer {ctx.after}: no snow-free scene after the radar's first sighting "
                        f"on {seen} had {MIN_SCENE_CLEAR:.0%} of the box clear")
            after = [(w, MIN_SCENE_CLEAR, f"the clearest snow-free scene after the radar's first sighting on {seen}"),
                     (summer(ctx.after), 0.0, fallback)]
    candidates["after"] = after
    for role, options in candidates.items():
        chosen = None
        for window, min_share, why in options:
            flags, dates = fetch_scene_flags(ctx.client, ev.box, window, folder / "scene_clear")
            s = best_scene(flags, dates)
            if s is not None and s.clear_share > 0 and s.clear_share >= min_share:
                chosen = (s, why)
                break
        if chosen is None:
            skips.append((role, "no scene with clear ground over the box in " +
                          " or ".join(f"{w[0]}..{w[1]}" for w, _, _ in options)))
            continue
        s, why = chosen
        day = s.day
        path = fetch_png(ctx.client, ev.box,
                         _s2_data(_utc(day), _utc(day + timedelta(days=1)), SCENE_MAX_CLOUD), EVAL_S2_SCENE, 10.0,
                         folder / "scene_rgb" / day.isoformat() / f"{box_name(ev.box)}.png")
        source = f"{SCENE_SOURCE} {day}, {s.clear_share:.0%} of the box clear, {why}"
        try:
            rows.append(row(ev, "scene_true_colour", role, source, day, day, path.read_bytes(),
                            COPERNICUS.format(day.year)))
        except Skip as e:
            skips.append((role, str(e)))
        info[role] = {"day": day.isoformat(), "clear_share": round(s.clear_share, 3), "scenes_in_window": len(dates)}
    return rows, skips, info


def radar_rows(ctx: Context, ev: Event) -> tuple[list[dict], dict]:
    seen = ev.first_seen_at.astimezone(timezone.utc).date() if ev.first_seen_at else None
    before, after = radar_views(ev.box, ctx.raw / "s1_pass" / "img", seen, date(ctx.after, 6, 1))
    since = f"the radar's first sighting on {seen}" if seen else f"1 June {ctx.after}"
    rows = []
    for role, v, rel in (("before", before, f"in the {RADAR_WINDOW_DAYS} days before {since}"),
                         ("after", after, f"in the {RADAR_WINDOW_DAYS} days from {since}" if seen
                          else f"in the last {RADAR_WINDOW_DAYS} days")):
        d0, d1 = date.fromisoformat(v.days[0]), date.fromisoformat(v.days[-1])
        source = (f"{RADAR_SOURCE} relative orbit {v.orbit}, {len(v.days)} passes {rel}, grey "
                  f"{VH_DB_RANGE[0]:.0f} to {VH_DB_RANGE[1]:.0f} dB")
        rows.append(row(ev, "radar_vh", role, source, d0, d1, encode_png(grey_db(v.db)),
                        COPERNICUS.format(years_text(d0, d1))))
    cover = [round(float(np.isfinite(v.db).mean()), 2) for v in (before, after)]
    return rows, {"orbit": before.orbit, "passes": [len(before.days), len(after.days)], "cover": cover}


# MML's open orthophoto as WMTS tiles (GG_MML_WMTS_URL): MML's open WMS has no orthophoto layer (it answered 404 on
# 28.11.2026), the tiles do. The tile grid of ETRS-TM35FIN in MML's capabilities: this top left corner, 256 px tiles,
# 8192 m a pixel at level 0, halving each level (level 14 is 0.5 m). The key is the HTTP basic user name.
WMTS_TOP_LEFT = (-548576.0, 8388608.0)
WMTS_TILE_PX = 256
WMTS_LEVELS = {0.5: 14, 1.0: 13, 2.0: 12}


def wmts_tiles(bbox: tuple[float, float, float, float],
               res_m: float) -> tuple[int, list[tuple[int, int]], tuple[float, float]]:
    """The level, the (row, col) of the tiles that cover an EPSG:3067 box, and the map position of the first tile's
    top left corner."""
    level = WMTS_LEVELS[res_m]
    span = WMTS_TILE_PX * res_m
    minx, miny, maxx, maxy = bbox
    c0, c1 = int((minx - WMTS_TOP_LEFT[0]) // span), int((maxx - WMTS_TOP_LEFT[0]) // span)
    r0, r1 = int((WMTS_TOP_LEFT[1] - maxy) // span), int((WMTS_TOP_LEFT[1] - miny) // span)
    tiles = [(r, c) for r in range(r0, r1 + 1) for c in range(c0, c1 + 1)]
    return level, tiles, (WMTS_TOP_LEFT[0] + c0 * span, WMTS_TOP_LEFT[1] - r0 * span)


def fetch_orthophoto_wmts(base: str, key: str, bbox: tuple[float, float, float, float],
                          folder: Path) -> tuple[bytes, float]:
    """MML's orthophoto of an EPSG:3067 box stitched from WMTS tiles as PNG, at the finest resolution that fits the
    contract; tiles cached."""
    import io

    from PIL import Image

    auth = "Basic " + base64.b64encode(f"{key}:".encode()).decode()
    for res in sorted(WMTS_LEVELS):
        level, tiles, (ox, oy) = wmts_tiles(bbox, res)
        rows = sorted({r for r, _ in tiles})
        cols = sorted({c for _, c in tiles})
        canvas = Image.new("RGB", (len(cols) * WMTS_TILE_PX, len(rows) * WMTS_TILE_PX))
        for r, c in tiles:
            path = folder / f"{level}_{r}_{c}.jpg"
            if not path.exists():
                url = f"{base.rstrip('/')}/ortokuva/default/ETRS-TM35FIN/{level}/{r}/{c}.jpg"
                req = urllib.request.Request(url, headers={"Authorization": auth, "User-Agent": USER_AGENT})
                try:
                    with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
                        _write(path, resp.read())
                except urllib.error.HTTPError as err:
                    raise Skip(f"the orthophoto tiles answered {err.code}") from err
            canvas.paste(Image.open(path).convert("RGB"),
                         ((c - cols[0]) * WMTS_TILE_PX, (r - rows[0]) * WMTS_TILE_PX))
        left, top = (bbox[0] - ox) / res, (oy - bbox[3]) / res
        crop = canvas.crop((int(round(left)), int(round(top)), int(round(left + (bbox[2] - bbox[0]) / res)),
                            int(round(top + (bbox[3] - bbox[1]) / res))))
        buf = io.BytesIO()
        crop.save(buf, format="PNG", optimize=True)
        if buf.tell() <= MAX_PNG_BYTES:
            return buf.getvalue(), res
    raise Skip("the orthophoto is over 2 MB even at 2 m")


def ortho_rows(ctx: Context, ev: Event) -> tuple[list[dict], dict]:
    from shapely import wkt
    from shapely.geometry import box as shapely_box

    key = os.environ.get("MML_API_KEY")
    if not key:
        raise Skip("MML_API_KEY is not set")
    wmts = os.environ.get("GG_MML_WMTS_URL")
    endpoint = os.environ.get("GG_MML_ORTHO_WMS_URL")
    if not wmts and not endpoint:
        raise Skip("GG_MML_WMTS_URL is not set; see .env.example")
    bbox = ortho_bbox(wkt.loads(ev.bounds_wkt))
    if wmts:
        png, res = fetch_orthophoto_wmts(wmts, key, bbox, ctx.raw / VIEWS_RAW / "mml_wmts")
    else:
        png, res = fetch_orthophoto(endpoint, key, bbox, ctx.raw / VIEWS_RAW / "mml_ortho")
    oldest = date(ctx.today.year - ORTHO_MAX_AGE_YEARS, 1, 1)
    source = (f"{ORTHO_SOURCE} ortokuva at {res:g} m, fetched {ctx.today}; the service does not give the year "
              "of photography")
    return [row(ev, "orthophoto", "before", source, oldest, ctx.today, png, MML,
                bounds_wkt=shapely_box(*bbox).wkt)], {"res_m": res}


def read_event_meta(conn) -> dict[int, tuple[datetime | None, str | None]]:
    """{event_id: (first_seen_at, the observation's source)} of every unexplained event."""
    rows = conn.execute(
        """
        SELECT e.event_id, e.first_seen_at, o.source
        FROM event e LEFT JOIN observation o USING (obs_id)
        WHERE e.state = 'unexplained'
        """
    ).fetchall()
    return {event_id: (seen, source) for event_id, seen, source in rows}


@recorded("gg-views")
def main() -> None:
    """gg-views: the control room's views of every unexplained event, written to DATABASE_URL (P-15)."""
    import psycopg
    from shapely import wkt
    from shapely.geometry import box as shapely_box

    from . import grid
    from .db import read_span_zones, read_unexplained_events, write_event_images
    from .sources import env

    parser = argparse.ArgumentParser(prog="gg-views", description=__doc__.splitlines()[0])
    parser.add_argument("--before", type=int, default=2025, help="the summer before")
    parser.add_argument("--after", type=int, default=2026, help="the summer after")
    parser.add_argument("--kinds", default=",".join(KINDS), help="comma-separated, of: " + ", ".join(KINDS))
    parser.add_argument("--raw", type=Path, default=RAW, help="the data/raw folder of the caches")
    parser.add_argument("--today", help="the reference day, ISO (default: today in UTC)")
    parser.add_argument("--dry-run", action="store_true", help="make the views and print, write nothing")
    args = parser.parse_args()
    kinds = [k.strip() for k in args.kinds.split(",") if k.strip()]
    unknown = sorted(set(kinds) - set(KINDS))
    if unknown:
        raise SystemExit(f"unknown kinds: {', '.join(unknown)}")
    today = date.fromisoformat(args.today) if args.today else datetime.now(timezone.utc).date()

    url = env("DATABASE_URL")
    with psycopg.connect(url) as conn:
        found = read_unexplained_events(conn, IMAGE_MARGIN_M)
        meta = read_event_meta(conn)
        zones = {r[0]: layers.SpanZones.from_wkt_3067(*r) for r in read_span_zones(conn, grid.REFERENCE_OUTER_M)}
    ctx = Context(sentinel.Cdse(), args.raw, args.before, args.after, today)

    rows: list[dict] = []
    skipped: dict[str, dict[str, list]] = {k: defaultdict(list) for k in kinds}
    per_event = []
    for event_id, span_id, area in found:
        b = image_box(wkt.loads(area))
        bounds = layers._reproject(shapely_box(b.minx, b.miny, b.maxx, b.maxy), layers._TO_3067)
        seen, source = meta.get(event_id, (None, None))
        ev = Event(event_id, span_id, b, bounds.wkt, seen, bool(source and source.startswith("sentinel-1-grd:")),
                   zones.get(span_id))
        detail = {"event_id": event_id, "span_id": span_id, "box_20m_px": [b.width, b.height],
                  "per_pass": ev.per_pass, "first_seen": seen.date().isoformat() if seen else None}
        for kind in kinds:
            try:
                if kind == "scene_true_colour":
                    got, skips, info = scene_rows(ctx, ev)
                    for role, reason in skips:
                        skipped[kind][f"{role}: {reason}"].append(event_id)
                else:
                    got, info = {"change": change_rows, "false_colour": false_colour_rows,
                                 "radar_vh": radar_rows, "orthophoto": ortho_rows}[kind](ctx, ev)
            except Skip as e:
                skipped[kind][str(e)].append(event_id)
                continue
            rows += got
            if info:
                detail[kind] = info
        per_event.append(detail)

    if rows and not args.dry_run:
        with psycopg.connect(url) as conn:
            write_event_images(conn, rows)
    written = defaultdict(int)
    sizes = defaultdict(list)
    for r in rows:
        written[r["kind"]] += 1
        sizes[r["kind"]].append((len(r["png"]), r["width_px"], r["height_px"]))
    print(json.dumps({
        "unexplained_events": len(found),
        "rows_written" if not args.dry_run else "rows_made_not_written": {k: written.get(k, 0) for k in kinds},
        "skipped": {k: {reason: ids for reason, ids in v.items()} for k, v in skipped.items() if v},
        "png_bytes_min_max": {k: [min(s[0] for s in v), max(s[0] for s in v)] for k, v in sizes.items()},
        "px_min_max": {k: [[min(s[1] for s in v), min(s[2] for s in v)], [max(s[1] for s in v), max(s[2] for s in v)]]
                       for k, v in sizes.items()},
        "requests": ctx.client.requests,
        "processing_units_spent": round(ctx.client.pu_spent, 2),
        "events": per_event,
    }, indent=2, default=str))
