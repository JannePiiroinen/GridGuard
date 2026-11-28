"""Fetching the grid's open sources: OSM ways (ODbL) and MML topographic database sheets (CC BY 4.0).

Endpoints come from environment variables only (GG_OVERPASS_URL, GG_MTK_BASE_URL). Downloads go
under data/raw/ (ignored by git), are cached, written to a .part file first and resumed if cut.
"""

from __future__ import annotations

import io
import json
import os
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

from pyproj import Transformer

import shapefile

USER_AGENT = "GridGuard-hackathon-engine"
TIMEOUT_S = 120

# MML topographic database classes, checked on sheet N4134L on 27.11.2026: 22311 high-voltage line;
# 22392 and 22394 point symbols lie exactly on it (its poles); 22395 and 22100 lie on distribution lines.
HV_POLE_CLASSES = (22392, 22394)

_to_3067 = Transformer.from_crs("EPSG:4326", "EPSG:3067", always_xy=True)


def env(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise SystemExit(f"{name} is not set; see .env.example")
    return value


def fetch_osm_ways(way_ids: list[int], cache: Path) -> dict:
    """The ways with their geometry and tags, and their nodes with tags (cached as raw JSON)."""
    if cache.exists():
        return json.loads(cache.read_text())
    ids = ",".join(str(w) for w in way_ids)
    query = f"[out:json][timeout:60];way(id:{ids});out body geom;node(w);out;"
    body = urllib.parse.urlencode({"data": query}).encode()
    req = urllib.request.Request(env("GG_OVERPASS_URL"), data=body, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
        data = json.load(resp)
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(data))
    return data


def osm_way(data: dict, way_id: int) -> tuple[list[tuple[float, float]], list[int], dict]:
    """A way's vertices in EPSG:3067, its node ids and its tags."""
    for el in data["elements"]:
        if el["type"] == "way" and el["id"] == way_id:
            coords = [_to_3067.transform(p["lon"], p["lat"]) for p in el["geometry"]]
            return coords, el["nodes"], el.get("tags", {})
    raise ValueError(f"OSM way {way_id} not in the response")


def osm_towers(data: dict, node_ids: list[int]) -> list[tuple[float, float, str | None]]:
    """The way's nodes tagged power=tower, in EPSG:3067, with their plate number when OSM has one."""
    nodes = {el["id"]: el for el in data["elements"] if el["type"] == "node"}
    out = []
    for nid in node_ids:
        el = nodes.get(nid)
        if el and el.get("tags", {}).get("power") == "tower":
            x, y = _to_3067.transform(el["lon"], el["lat"])
            out.append((x, y, el["tags"].get("ref")))
    return out


def mtk_sheet(sheet: str, dest: Path) -> Path:
    """Downloads one sheet half (for example N4134L) unless it is already complete."""
    target = dest / f"{sheet}.shp.zip"
    if target.exists() and zipfile.is_zipfile(target):
        return target
    url = f"{env('GG_MTK_BASE_URL').rstrip('/')}/{sheet[:2]}/{sheet[:3]}/{sheet}.shp.zip"
    part = target.with_suffix(".zip.part")
    dest.mkdir(parents=True, exist_ok=True)
    headers = {"User-Agent": USER_AGENT}
    done = part.stat().st_size if part.exists() else 0
    if done:
        headers["Range"] = f"bytes={done}-"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
        mode = "ab" if done and resp.status == 206 else "wb"
        with open(part, mode) as fh:
            while chunk := resp.read(1 << 20):
                fh.write(chunk)
    if not zipfile.is_zipfile(part):
        raise SystemExit(f"{sheet}: the download is not a complete zip; run again to resume")
    part.rename(target)
    return target


def mtk_hv_poles(zip_path: Path) -> list[tuple[float, float]]:
    """High-voltage pole points (EPSG:3067) from one sheet's point layer j_<sheet>_s."""
    with zipfile.ZipFile(zip_path) as zf:
        names = {Path(n).name: n for n in zf.namelist()}
        stem = f"j_{zip_path.name.split('.')[0]}_s"
        if f"{stem}.shp" not in names:
            return []
        parts = {ext: io.BytesIO(zf.read(names[f"{stem}.{ext}"])) for ext in ("shp", "shx", "dbf")}
    reader = shapefile.Reader(shp=parts["shp"], shx=parts["shx"], dbf=parts["dbf"], encoding="utf-8")
    poles = []
    for rec in reader.iterShapeRecords():
        if rec.record["LUOKKA"] in HV_POLE_CLASSES and rec.shape.points:
            x, y = rec.shape.points[0][:2]
            poles.append((float(x), float(y)))
    return poles


def mtk_features(zip_path: Path, theme: str, kind: str, classes: tuple[int, ...],
                 bounds: tuple[float, float, float, float] | None = None) -> list:
    """Geometries (EPSG:3067) of the given feature classes from one sheet's layer `<theme>_<sheet>_<kind>`:
    theme `m` terrain or `l` traffic, kind `p` polygons or `v` lines. `bounds` keeps only features whose box
    touches (minx, miny, maxx, maxy)."""
    from shapely import make_valid
    from shapely.geometry import shape

    with zipfile.ZipFile(zip_path) as zf:
        names = {Path(n).name: n for n in zf.namelist()}
        stem = f"{theme}_{zip_path.name.split('.')[0]}_{kind}"
        if f"{stem}.shp" not in names:
            return []
        parts = {ext: io.BytesIO(zf.read(names[f"{stem}.{ext}"])) for ext in ("shp", "shx", "dbf")}
    reader = shapefile.Reader(shp=parts["shp"], shx=parts["shx"], dbf=parts["dbf"], encoding="utf-8")
    out = []
    for rec in reader.iterShapeRecords():
        if rec.record["LUOKKA"] not in classes or not rec.shape.points:
            continue
        if bounds is not None:
            x0, y0, x1, y1 = rec.shape.bbox
            if x1 < bounds[0] or x0 > bounds[2] or y1 < bounds[1] or y0 > bounds[3]:
                continue
        geom = shape(rec.shape.__geo_interface__)
        out.append(geom if geom.is_valid else make_valid(geom))
    return out


WFS_PAGE = 1000


def fetch_wfs(url: str, type_name: str, bbox_3067: tuple[float, float, float, float], sort_by: str,
              cache: Path) -> list[dict]:
    """Every feature of a WFS 2.0 layer inside the box, as GeoJSON features in EPSG:3067, cached at `cache`.

    The pages are asked in a fixed order (`sort_by`), so paging neither repeats nor skips a feature.
    """
    if cache.exists():
        return json.loads(cache.read_text())["features"]
    features: list[dict] = []
    start = 0
    while True:
        query = urllib.parse.urlencode({
            "service": "WFS", "version": "2.0.0", "request": "GetFeature", "typeNames": type_name,
            "srsName": "EPSG:3067", "bbox": ",".join(f"{v:.0f}" for v in bbox_3067) + ",EPSG:3067",
            "count": WFS_PAGE, "startIndex": start, "sortBy": sort_by, "outputFormat": "application/json",
        })
        req = urllib.request.Request(f"{url}?{query}", headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
            page = json.load(resp).get("features", [])
        features += page
        if len(page) < WFS_PAGE:
            break
        start += WFS_PAGE
        if start >= 200 * WFS_PAGE:
            raise SystemExit(f"{type_name}: more than {start} features in the box; narrow it")
    cache.parent.mkdir(parents=True, exist_ok=True)
    part = cache.with_suffix(cache.suffix + ".part")
    part.write_text(json.dumps({"type": "FeatureCollection", "features": features}))
    part.rename(cache)
    return features


def fetch_ogc_features(url: str, bbox_ll: tuple[float, float, float, float], cache: Path, limit: int = 1000) -> list[dict]:
    """Every feature of an OGC API Features collection inside a longitude/latitude box (its `next` links followed),
    as GeoJSON features with lon/lat geometry, cached at `cache`."""
    if cache.exists():
        return json.loads(cache.read_text())["features"]
    features: list[dict] = []
    nxt = f"{url}?" + urllib.parse.urlencode({"bbox": ",".join(f"{v:.5f}" for v in bbox_ll), "limit": limit, "f": "json"})
    pages = 0
    while nxt:
        req = urllib.request.Request(nxt, headers={"User-Agent": USER_AGENT, "Accept": "application/geo+json"})
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
            page = json.load(resp)
        features += page.get("features", [])
        nxt = next((ln["href"] for ln in page.get("links", []) if ln.get("rel") == "next"), None)
        pages += 1
        if pages > 200:
            raise SystemExit(f"{url}: more than {pages} pages in the box; narrow it")
    cache.parent.mkdir(parents=True, exist_ok=True)
    part = cache.with_suffix(cache.suffix + ".part")
    part.write_text(json.dumps({"type": "FeatureCollection", "features": features}))
    part.rename(cache)
    return features
