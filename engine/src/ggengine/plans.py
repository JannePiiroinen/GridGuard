"""The next free look per span from ESA's published Sentinel-1 acquisition plans (decision P5).

ESA publishes each satellite's plan ahead as KML, one file per issue covering about three weeks; a
newer file replaces the older ones from its start time. The page that lists the files comes from
GG_S1_PLANS_PAGE. Only IW acquisitions count (the mode of the monthly mosaics and the 10 m layer), and
an acquisition counts for a span only when its footprint, shrunk by a margin, covers the span's whole
corridor: the KML gives a long datatake as a few corner points, so its edges are approximate. A span
near an edge waits for the next pass rather than being promised one that may miss it.
"""

from __future__ import annotations

import re
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import shapely
from pyproj import Transformer
from shapely.geometry import Polygon, box
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

from .sources import USER_AGENT, env

TIMEOUT_S = 120
MARGIN_M = 2000.0  # how far inside the footprint's approximate edge a span must lie
SEGMENT_DEG = 0.05  # the footprint's edges are densified before reprojection

KML = "{http://www.opengis.net/kml/2.2}"
PLAN_LINK = re.compile(r"/documents/d/sentinel/(s1[a-d])_mp_user_(\d{8}t\d{6})_(\d{8}t\d{6})")

_TO_3067 = Transformer.from_crs("EPSG:4326", "EPSG:3067", always_xy=True)
_TO_LL = Transformer.from_crs("EPSG:3067", "EPSG:4326", always_xy=True)


def _reproject(geom: BaseGeometry, transformer: Transformer) -> BaseGeometry:
    def fn(xy: np.ndarray) -> np.ndarray:
        x, y = transformer.transform(xy[:, 0], xy[:, 1])
        return np.column_stack([x, y])

    return shapely.transform(geom, fn)


def _utc(text: str, fmt: str) -> datetime:
    return datetime.strptime(text, fmt).replace(tzinfo=timezone.utc)


@dataclass(frozen=True)
class PlanFile:
    satellite: str  # for example "S1C"
    start: datetime
    stop: datetime
    path: str  # the link as the page gives it

    @property
    def name(self) -> str:
        return self.path.rsplit("/", 1)[-1]


@dataclass(frozen=True)
class Acquisition:
    satellite: str
    datatake: str
    mode: str
    polarisation: str
    start: datetime
    stop: datetime
    orbit_relative: int | None
    footprint: Polygon  # longitude and latitude, as the KML gives it


def plan_files(html: str) -> list[PlanFile]:
    """The plan files linked from the page, once each, by satellite and start time."""
    found = {}
    for m in PLAN_LINK.finditer(html):
        sat, start, stop = m.groups()
        found[m.group(0)] = PlanFile(
            sat.upper(), _utc(start, "%Y%m%dt%H%M%S"), _utc(stop, "%Y%m%dt%H%M%S"), m.group(0)
        )
    return sorted(found.values(), key=lambda f: (f.satellite, f.start))


def current_files(files: list[PlanFile], now: datetime) -> list[PlanFile]:
    """Per satellite, the newest file issued by `now` that still runs after it."""
    best: dict[str, PlanFile] = {}
    for f in files:
        if f.start <= now < f.stop and (f.satellite not in best or f.start > best[f.satellite].start):
            best[f.satellite] = f
    return [best[s] for s in sorted(best)]


def parse_plan(data: bytes) -> list[Acquisition]:
    """The acquisitions of one KML plan. Footprints that cross the antimeridian are left out."""
    root = ET.fromstring(data)
    out = []
    for pm in root.iter(f"{KML}Placemark"):
        fields = {
            d.get("name"): (d.findtext(f"{KML}value") or "").strip() for d in pm.iter(f"{KML}Data")
        }
        coords = pm.findtext(f".//{KML}coordinates")
        if not coords or "ObservationTimeStart" not in fields:
            continue
        points = [tuple(float(v) for v in c.split(",")[:2]) for c in coords.split()]
        lons = [p[0] for p in points]
        if len(points) < 4 or max(lons) - min(lons) > 180:
            continue
        footprint = Polygon(points)
        if not footprint.is_valid:
            footprint = shapely.make_valid(footprint)
        orbit = fields.get("OrbitRelative", "")
        out.append(Acquisition(
            satellite=fields.get("SatelliteId", ""),
            datatake=fields.get("DatatakeId", ""),
            mode=fields.get("Mode", ""),
            polarisation=fields.get("Polarisation", ""),
            start=_utc(fields["ObservationTimeStart"], "%Y-%m-%dT%H:%M:%S"),
            stop=_utc(fields["ObservationTimeStop"], "%Y-%m-%dT%H:%M:%S"),
            orbit_relative=int(orbit) if orbit.isdigit() else None,
            footprint=footprint,
        ))
    return out


def passes_over(
    corridors: dict[str, BaseGeometry],
    acquisitions: list[Acquisition],
    now: datetime,
    margin_m: float = MARGIN_M,
) -> list[tuple[Acquisition, set[str]]]:
    """The future IW acquisitions that cover at least one span, in time order, with the spans each covers.

    `corridors` are the spans' corridors in EPSG:3067.
    """
    if not corridors:
        return []
    area_ll = box(*_reproject(unary_union(list(corridors.values())).envelope, _TO_LL).bounds)
    out = []
    for a in sorted((a for a in acquisitions if a.mode == "IW" and a.start > now), key=lambda a: a.start):
        if not a.footprint.intersects(area_ll):
            continue
        inner = _reproject(shapely.segmentize(a.footprint, SEGMENT_DEG), _TO_3067).buffer(-margin_m)
        covered = {sid for sid, g in corridors.items() if inner.covers(g)}
        if covered:
            out.append((a, covered))
    return out


def next_pass(passes: list[tuple[Acquisition, set[str]]], span_ids: list[str]) -> dict[str, Acquisition | None]:
    """Each span's first covering pass, or None when the published plans hold none."""
    out: dict[str, Acquisition | None] = {sid: None for sid in span_ids}
    for a, covered in passes:
        for sid in covered:
            if out.get(sid) is None and sid in out:
                out[sid] = a
    return out


def fetch_page() -> str:
    req = urllib.request.Request(env("GG_S1_PLANS_PAGE"), headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
        return resp.read().decode("utf-8", errors="replace")


def fetch_plan(f: PlanFile, dest: Path) -> Path:
    """Downloads one plan file unless it is already cached; a file's name fixes its content."""
    target = dest / f"{f.name}.kml"
    if target.exists():
        return target
    url = urllib.parse.urljoin(env("GG_S1_PLANS_PAGE"), f.path)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
        content = resp.read()
    if b"<kml" not in content[:500]:
        raise SystemExit(f"{f.name}: the response is not a KML plan: {content[:200]!r}")
    dest.mkdir(parents=True, exist_ok=True)
    part = target.with_suffix(".kml.part")
    part.write_bytes(content)
    part.rename(target)
    return target
