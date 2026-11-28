"""The inputs of the per-overpass radar (decision T40): which Sentinel-1 passes exist, their images, their weather.

Every free overpass is compared as it arrives, so the engine needs, for each pass over the line: the time and
the relative orbit (the free CDSE catalogue), the image of that pass at 10 m (the Process API, one request per
tile, orbit and year carrying all of that year's passes as bands), and the ground state at the time (frozen,
wet snow or thawed, from the open ERA5-Land weather history). Everything is cached under data/raw, so a rerun
fetches only what is new. The analysis is in overpass.py; this module only fetches and parses.
"""

from __future__ import annotations

import io
import json
import tarfile
import urllib.parse
import urllib.request
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import numpy as np

from .sentinel import CRS_URL, Box, Cdse
from .sources import USER_AGENT, env

TIMEOUT_S = 180
PASS_GRID_M = 10.0
PRODUCT_TYPE = "IW_GRDH_1S"

# Per pass (UTC day): VV and VH gamma0 in dB, terrain-flattened, encoded as UINT16 v = (dB + 50) * 1000 with 0 for
# no data. UINT16 output costs half the processing units of FLOAT32. Only the listed days are kept, so one request
# holds one relative orbit: ORBIT mosaicking gives one sample per UTC day and merges a pass's slices.
EVAL_S1_PASSES = """//VERSION=3
function setup() {
  return {input: [{bands: ["VV", "VH", "dataMask"]}],
          output: {id: "default", bands: __NB__, sampleType: "UINT16"}, mosaicking: "ORBIT"};
}
var DAYS = __DAYS__;
function preProcessScenes(collections) {
  collections.scenes.orbits = collections.scenes.orbits.filter(function (o) {
    return DAYS.indexOf(o.dateFrom.substr(0, 10)) >= 0;
  });
  return collections;
}
function updateOutputMetadata(scenes, inputMetadata, outputMetadata) {
  outputMetadata.userData = {days: scenes.map(function (s) { return s.date.toISOString(); })};
}
function enc(x) {
  if (!(x > 0)) return 0;
  var v = Math.round((10 * Math.log10(x) + 50) * 1000);
  return v < 1 ? 1 : (v > 65535 ? 65535 : v);
}
function evaluatePixel(samples) {
  var out = new Array(__NB__).fill(0);
  for (var i = 0; i < samples.length && i < __NS__; i++) {
    var s = samples[i];
    if (s.dataMask === 1) { out[2 * i] = enc(s.VV); out[2 * i + 1] = enc(s.VH); }
  }
  return out;
}
"""


@dataclass(frozen=True)
class Pass:
    """One Sentinel-1 IW acquisition over the line."""

    start: datetime  # UTC
    orbit: int  # relative orbit
    direction: str  # ASCENDING or DESCENDING
    platform: str  # A, B, C or D

    @property
    def day(self) -> str:
        return self.start.date().isoformat()


def parse_catalogue(products: list[dict]) -> list[Pass]:
    """Passes from CDSE OData products (expanded attributes); a pass's slices collapse to one, the earliest."""
    seen: dict[tuple[int, str], Pass] = {}
    for p in products:
        at = {a["Name"]: a.get("Value") for a in p.get("Attributes", [])}
        orbit, direction = at.get("relativeOrbitNumber"), at.get("orbitDirection")
        if orbit is None or direction is None:
            continue
        start = datetime.fromisoformat(p["ContentDate"]["Start"].replace("Z", "+00:00")).astimezone(timezone.utc)
        ps = Pass(start, int(orbit), str(direction).upper(), str(at.get("platformSerialIdentifier") or ""))
        key = (ps.orbit, ps.day)
        if key not in seen or ps.start < seen[key].start:
            seen[key] = ps
    return sorted(seen.values(), key=lambda q: q.start)


def unambiguous(passes: list[Pass]) -> tuple[list[Pass], list[Pass]]:
    """Splits passes into those one request per orbit can hold and those it cannot: a UTC day on which two
    relative orbits of the same direction pass is dropped, because ORBIT mosaicking would merge them."""
    per_day = defaultdict(set)
    for q in passes:
        per_day[(q.day, q.direction)].add(q.orbit)
    keep = [q for q in passes if len(per_day[(q.day, q.direction)]) == 1]
    drop = [q for q in passes if len(per_day[(q.day, q.direction)]) > 1]
    return keep, drop


def fetch_catalogue(polygon_wkt_ll: str, t0: date, t1: date, cache: Path) -> list[dict]:
    """CDSE OData products of type IW_GRDH_1S intersecting the polygon with a start in [t0, t1), cached as JSON."""
    if cache.exists():
        return json.loads(cache.read_text())
    flt = (f"Collection/Name eq 'SENTINEL-1' and OData.CSC.Intersects(area=geography'SRID=4326;{polygon_wkt_ll}') "
           f"and ContentDate/Start ge {t0.isoformat()}T00:00:00.000Z and ContentDate/Start lt {t1.isoformat()}T00:00:00.000Z "
           "and Attributes/OData.CSC.StringAttribute/any(a:a/Name eq 'productType' "
           f"and a/OData.CSC.StringAttribute/Value eq '{PRODUCT_TYPE}')")
    url = env("GG_CDSE_ODATA_URL") + "?" + urllib.parse.urlencode(
        {"$filter": flt, "$expand": "Attributes", "$top": "1000", "$orderby": "ContentDate/Start asc"})
    out: list[dict] = []
    while url:
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
            page = json.load(resp)
        out += page.get("value", [])
        url = page.get("@odata.nextLink")
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(out))
    return out


S2_PRODUCT_TYPE = "S2MSI2A"
S2_MAX_CLOUD = 80.0  # a scene clouded over more than this share carries almost nothing over a narrow corridor

# Per clear day: NDMI ((B8A - B11) / (B8A + B11)) encoded as UINT16 v = (NDMI + 1) * 30000 + 1, 0 where the pixel
# is not clear ground (scene classes 4 vegetation and 5 not vegetated only). Only the listed days are kept.
EVAL_S2_SCENES = """//VERSION=3
function setup() {
  return {input: [{bands: ["B8A", "B11", "SCL", "dataMask"]}],
          output: {id: "default", bands: __NS__, sampleType: "UINT16"}, mosaicking: "ORBIT"};
}
var DAYS = __DAYS__;
function preProcessScenes(collections) {
  collections.scenes.orbits = collections.scenes.orbits.filter(function (o) {
    return DAYS.indexOf(o.dateFrom.substr(0, 10)) >= 0;
  });
  return collections;
}
function updateOutputMetadata(scenes, inputMetadata, outputMetadata) {
  outputMetadata.userData = {days: scenes.map(function (s) { return s.date.toISOString(); })};
}
function evaluatePixel(samples) {
  var out = new Array(__NS__).fill(0);
  for (var i = 0; i < samples.length && i < __NS__; i++) {
    var s = samples[i];
    if (s.dataMask !== 1 || (s.SCL !== 4 && s.SCL !== 5) || !(s.B8A + s.B11 > 0)) continue;
    var v = (s.B8A - s.B11) / (s.B8A + s.B11);
    out[i] = Math.max(1, Math.min(65535, Math.round((v + 1) * 30000) + 1));
  }
  return out;
}
"""


def parse_s2_catalogue(products: list[dict], max_cloud: float = S2_MAX_CLOUD) -> list[str]:
    """The UTC days with a Sentinel-2 L2A product over the area clouded at most max_cloud percent."""
    days = set()
    for p in products:
        at = {a["Name"]: a.get("Value") for a in p.get("Attributes", [])}
        cloud = at.get("cloudCover")
        if cloud is not None and float(cloud) > max_cloud:
            continue
        days.add(p["ContentDate"]["Start"][:10])
    return sorted(days)


def fetch_s2_catalogue(polygon_wkt_ll: str, t0: date, t1: date, cache: Path) -> list[dict]:
    """CDSE OData products of type S2MSI2A intersecting the polygon with a start in [t0, t1), cached as JSON."""
    if cache.exists():
        return json.loads(cache.read_text())
    flt = (f"Collection/Name eq 'SENTINEL-2' and OData.CSC.Intersects(area=geography'SRID=4326;{polygon_wkt_ll}') "
           f"and ContentDate/Start ge {t0.isoformat()}T00:00:00.000Z and ContentDate/Start lt {t1.isoformat()}T00:00:00.000Z "
           "and Attributes/OData.CSC.StringAttribute/any(a:a/Name eq 'productType' "
           f"and a/OData.CSC.StringAttribute/Value eq '{S2_PRODUCT_TYPE}')")
    url = env("GG_CDSE_ODATA_URL") + "?" + urllib.parse.urlencode(
        {"$filter": flt, "$expand": "Attributes", "$top": "1000", "$orderby": "ContentDate/Start asc"})
    out: list[dict] = []
    while url:
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
            page = json.load(resp)
        out += page.get("value", [])
        url = page.get("@odata.nextLink")
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(out))
    return out


def decode_ndmi(stack: np.ndarray) -> np.ndarray:
    """UINT16 (NDMI + 1) * 30000 + 1 to float NDMI, NaN where 0 (not clear ground)."""
    out = (stack.astype(np.float32) - 1.0) / 30000.0 - 1.0
    out[stack == 0] = np.nan
    return out


def scenes_request(box: Box, days: list[str]) -> dict:
    t0 = min(days)
    t1 = (date.fromisoformat(max(days)) + timedelta(days=1)).isoformat()
    evalscript = EVAL_S2_SCENES.replace("__NS__", str(len(days))).replace("__DAYS__", json.dumps(sorted(days)))
    return {
        "input": {
            "bounds": {"bbox": [box.minx, box.miny, box.maxx, box.maxy], "properties": {"crs": CRS_URL}},
            "data": [{"type": "sentinel-2-l2a",
                      "dataFilter": {"timeRange": {"from": f"{t0}T00:00:00Z", "to": f"{t1}T00:00:00Z"},
                                     "maxCloudCoverage": S2_MAX_CLOUD}}],
        },
        "output": {
            "width": int(round((box.maxx - box.minx) / 20.0)),
            "height": int(round((box.maxy - box.miny) / 20.0)),
            "responses": [{"identifier": "default", "format": {"type": "image/tiff"}},
                          {"identifier": "userdata", "format": {"type": "application/json"}}],
        },
        "evalscript": evalscript,
    }


def fetch_scenes(client: Cdse, box: Box, days: list[str], folder: Path, tag: str) -> tuple[Path, list[str]]:
    """One tile's clear-ground NDMI per Sentinel-2 day, cached as `<tag>.tif` with the band order in `<tag>.json`."""
    tif, meta = folder / f"{tag}.tif", folder / f"{tag}.json"
    if tif.exists() and meta.exists():
        return tif, json.loads(meta.read_text())["days"]
    tiff, got = read_tar(client.process(scenes_request(box, days), accept="application/tar"))
    folder.mkdir(parents=True, exist_ok=True)
    part = tif.with_suffix(".tif.part")
    part.write_bytes(tiff)
    part.rename(tif)
    meta.write_text(json.dumps({"days": got, "asked": sorted(days)}))
    return tif, got


def decode_db(stack: np.ndarray) -> np.ndarray:
    """UINT16 (dB + 50) * 1000 to float dB, NaN where 0."""
    out = stack.astype(np.float32) / 1000.0 - 50.0
    out[stack == 0] = np.nan
    return out


def passes_request(box: Box, direction: str, days: list[str]) -> dict:
    t0 = min(days)
    t1 = (date.fromisoformat(max(days)) + timedelta(days=1)).isoformat()
    ns = len(days)
    evalscript = (EVAL_S1_PASSES.replace("__NB__", str(2 * ns)).replace("__NS__", str(ns))
                  .replace("__DAYS__", json.dumps(sorted(days))))
    return {
        "input": {
            "bounds": {"bbox": [box.minx, box.miny, box.maxx, box.maxy], "properties": {"crs": CRS_URL}},
            "data": [{
                "type": "sentinel-1-grd",
                "dataFilter": {"timeRange": {"from": f"{t0}T00:00:00Z", "to": f"{t1}T00:00:00Z"},
                               "acquisitionMode": "IW", "polarization": "DV", "resolution": "HIGH",
                               "orbitDirection": direction},
                "processing": {"backCoeff": "GAMMA0_TERRAIN", "orthorectify": True, "demInstance": "COPERNICUS_30"},
            }],
        },
        "output": {
            "width": int(round((box.maxx - box.minx) / PASS_GRID_M)),
            "height": int(round((box.maxy - box.miny) / PASS_GRID_M)),
            "responses": [{"identifier": "default", "format": {"type": "image/tiff"}},
                          {"identifier": "userdata", "format": {"type": "application/json"}}],
        },
        "evalscript": evalscript,
    }


def read_tar(content: bytes) -> tuple[bytes, list[str]]:
    """The GeoTIFF and the list of UTC days (in band order) from a Process API tar response."""
    tiff, days = None, None
    with tarfile.open(fileobj=io.BytesIO(content)) as tf:
        for m in tf.getmembers():
            f = tf.extractfile(m)
            if f is None:
                continue
            if m.name.endswith(".tif"):
                tiff = f.read()
            elif m.name.endswith(".json"):
                days = [str(d)[:10] for d in json.load(f).get("days", [])]
    if tiff is None or days is None:
        raise SystemExit("the Process API response lacks the image or the list of days")
    return tiff, days


def fetch_passes(client: Cdse, box: Box, direction: str, days: list[str], folder: Path, tag: str) -> tuple[Path, list[str]]:
    """One tile's passes of one relative orbit, cached as `<tag>.tif` with the band order in `<tag>.json`."""
    tif, meta = folder / f"{tag}.tif", folder / f"{tag}.json"
    if tif.exists() and meta.exists():
        return tif, json.loads(meta.read_text())["days"]
    content = client.process(passes_request(box, direction, days), accept="application/tar")
    tiff, got = read_tar(content)
    folder.mkdir(parents=True, exist_ok=True)
    part = tif.with_suffix(".tif.part")
    part.write_bytes(tiff)
    part.rename(tif)
    meta.write_text(json.dumps({"days": got, "asked": sorted(days), "direction": direction}))
    return tif, got


def fetch_weather(lat: float, lon: float, t0: date, t1: date, cache: Path) -> dict[str, tuple[float, float]]:
    """Per UTC day: (the maximum air temperature in degrees C, the maximum snow depth in metres), from ERA5-Land
    history through Open-Meteo, the last weeks from its recent days; cached as JSON."""
    if cache.exists():
        return {d: tuple(v) for d, v in json.loads(cache.read_text()).items()}
    hourly: dict[str, tuple[list, list]] = {}

    def read(url: str, params: dict) -> None:
        q = urllib.request.Request(url + "?" + urllib.parse.urlencode(params), headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(q, timeout=TIMEOUT_S) as resp:
            h = json.load(resp)["hourly"]
        for t, temp, snow in zip(h["time"], h["temperature_2m"], h["snow_depth"]):
            if temp is None or snow is None:
                continue
            temps, snows = hourly.setdefault(t[:10], ([], []))
            temps.append(temp)
            snows.append(snow)

    base = {"latitude": lat, "longitude": lon, "hourly": "temperature_2m,snow_depth", "timezone": "UTC"}
    # The history ends some days before today; the recent days come from the forecast service's past days.
    archive_end = min(t1, datetime.now(timezone.utc).date() - timedelta(days=7))
    read(env("GG_OPEN_METEO_ARCHIVE_URL"), {**base, "start_date": t0.isoformat(), "end_date": archive_end.isoformat()})
    read(env("GG_OPEN_METEO_FORECAST_URL"), {**base, "past_days": 92, "forecast_days": 1})
    days = {d: (max(t), max(s)) for d, (t, s) in hourly.items() if len(t) >= 20}
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(days, sort_keys=True))
    return days
