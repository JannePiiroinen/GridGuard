"""How often a free Sentinel-1 pass covers each part of Fingrid's grid, from ESA's published plans (T40).

The proof that free radar watches the whole transmission grid, measured from the plans, not promised
(backlog P-13):

- The grid is Fingrid's power lines as OpenStreetMap tags them: `power=line` ways whose operator is
  Fingrid, by name or by its Wikidata item, at 110, 220 or 400 kV. A way that lists several voltages
  (`400000;110000`, one tower row carrying both) counts once, in its highest class. This is OSM's
  tagging, not Fingrid's register. A way tagged `disused=yes` is left out. OSM's 220 and 400 kV ways
  with no operator at all are summarised apart: most such lines in Finland are Fingrid's, but OSM does
  not say so.
- Each way is cut into pieces of about 1 km, and each piece is buffered by 31 m into its corridor.
- A piece is covered by an IW acquisition when the footprint, shrunk by 2 km, covers its whole
  corridor: the rule of `plans.passes_over`, here with a spatial index so the whole grid takes seconds.
- The window runs from `now` to the end of the published plans: the earliest stop among the current
  plan files, so every satellite's plan is known throughout the window. A piece's passes are the
  distinct start times of the acquisitions that cover it inside the window. Its gaps are the wait from
  `now` to the first pass and the time between consecutive passes. Its worst gap also counts the time
  from its last pass to the end of the window, a lower bound on the next real gap, so a piece the plans
  stop covering never reads as watched. A piece with no pass in the window is never covered, and its
  worst gap is the whole window.
- Over the grid every figure is weighted by length: a gap of a 1.2 km piece counts 1.2 km.
- The processing cost is arithmetic from the demo line's measured cost, and the output says so.
"""

from __future__ import annotations

import argparse
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Sequence

import numpy as np
import shapely
from pyproj import Transformer
from shapely import STRtree
from shapely.geometry import LineString, box
from shapely.geometry.base import BaseGeometry
from shapely.ops import substring

from . import plans
from .plans import MARGIN_M, Acquisition
from .sources import USER_AGENT, env

ROOT = Path(__file__).resolve().parents[3]  # the repository root
RAW = ROOT / "data" / "raw"

PIECE_M = 1000.0  # a line is cut into pieces of about this length
CORRIDOR_M = 31.0  # the corridor's half width (grid.CORRIDOR_400_M)
CLASSES_KV = (110, 220, 400)
FINGRID_WIKIDATA = "Q1417185"
GAP_LIMITS_H = (72, 120)

OVERPASS_TIMEOUT_S = 360
OVERPASS_QUERY = """[out:json][timeout:300];
area["ISO3166-1"="FI"]["admin_level"="2"]->.fi;
(
  way["power"="line"]["operator"~"fingrid",i](area.fi);
  way["power"="line"]["operator:wikidata"~"Q1417185"](area.fi);
  way["power"="line"][!"operator"]["voltage"~"(^|;)(220000|400000)($|;)"](area.fi);
);
out tags geom;"""

# The demo line's processing cost, measured in exploration before the event (backlog P-2): 10 m GRD
# per pass for two relative orbits on the 44.16 km line.
DEMO_PU_YEAR = 106.0
DEMO_KM = 44.16
DEMO_ORBITS = 2
FREE_TIER_PU_MONTH = 10_000

CACHED_PLAN = re.compile(r"^(s1[a-d])_mp_user_(\d{8}t\d{6})_(\d{8}t\d{6})\.kml$")

_TO_3067 = Transformer.from_crs("EPSG:4326", "EPSG:3067", always_xy=True)


@dataclass(frozen=True)
class Way:
    way_id: int
    voltage_kv: int  # the class: the highest of CLASSES_KV the way lists
    voltages_kv: tuple[int, ...]  # every voltage the way lists, in kV
    fingrid: bool  # False: a 220 or 400 kV way with no operator tag
    ref: str | None  # Fingrid's line number when OSM has it
    line: LineString  # EPSG:3067


@dataclass(frozen=True)
class Piece:
    piece_id: str
    way_id: int
    voltage_kv: int
    fingrid: bool
    ref: str | None
    length_m: float
    corridor: BaseGeometry  # EPSG:3067


@dataclass(frozen=True)
class PieceCoverage:
    passes: tuple[datetime, ...]  # distinct start times inside the window, in order
    orbits: frozenset[int]  # the relative orbits of those passes
    gaps_h: tuple[float, ...]  # from now to the first pass, then between consecutive passes
    closing_h: float  # from the last pass (or now) to the end of the window

    @property
    def covered(self) -> bool:
        return bool(self.passes)

    @property
    def worst_gap_h(self) -> float:
        return max(self.gaps_h + (self.closing_h,))


# The grid from OSM


def parse_voltages(text: str | None) -> tuple[int, ...]:
    """The voltages an OSM `voltage` tag lists, in kV, in the tag's order; `400000;110000` gives (400, 110).

    A part that is not a number is left out; a part under 1000 is taken as kV already.
    """
    out: list[int] = []
    for part in (text or "").split(";"):
        part = part.strip().lower().removesuffix("kv").strip()
        try:
            value = float(part)
        except ValueError:
            continue
        kv = round(value / 1000) if value >= 1000 else round(value)
        if kv not in out:
            out.append(kv)
    return tuple(out)


def voltage_class(voltages_kv: Sequence[int]) -> int | None:
    """The highest of 110, 220 and 400 kV the way lists, or None when it lists none of them."""
    found = [kv for kv in CLASSES_KV if kv in voltages_kv]
    return max(found) if found else None


def is_fingrid(tags: dict) -> bool:
    """Fingrid is the operator by name (any of the `;` values) or by its Wikidata item."""
    names = [v.strip().lower() for v in tags.get("operator", "").split(";")]
    items = [v.strip() for v in tags.get("operator:wikidata", "").split(";")]
    return any("fingrid" in n for n in names) or FINGRID_WIKIDATA in items


def grid_ways(data: dict) -> tuple[list[Way], dict[str, int]]:
    """The ways of the Overpass response that are in the grid, and the count of ways left out by reason."""
    out = []
    left_out = {"disused": 0, "not 110, 220 or 400 kV": 0, "neither Fingrid nor untagged 220 or 400 kV": 0,
                "no geometry": 0}
    for el in data.get("elements", []):
        if el.get("type") != "way":
            continue
        tags = el.get("tags", {})
        if tags.get("disused") == "yes":
            left_out["disused"] += 1
            continue
        voltages = parse_voltages(tags.get("voltage"))
        kv = voltage_class(voltages)
        if kv is None:
            left_out["not 110, 220 or 400 kV"] += 1
            continue
        fingrid = is_fingrid(tags)
        if not fingrid and ("operator" in tags or not {220, 400} & set(voltages)):
            left_out["neither Fingrid nor untagged 220 or 400 kV"] += 1
            continue
        points = [p for p in el.get("geometry") or [] if p]
        line = None
        if len(points) >= 2:
            x, y = _TO_3067.transform([p["lon"] for p in points], [p["lat"] for p in points])
            line = LineString(np.column_stack([x, y]))
        if line is None or line.length == 0:
            left_out["no geometry"] += 1
            continue
        out.append(Way(el["id"], kv, voltages, fingrid, tags.get("ref"), line))
    return sorted(out, key=lambda w: w.way_id), left_out


def cut(line: LineString, piece_m: float = PIECE_M) -> list[LineString]:
    """The line in pieces of equal length, as close to `piece_m` as a whole number of pieces allows."""
    n = max(1, round(line.length / piece_m))
    step = line.length / n
    return [substring(line, i * step, (i + 1) * step) for i in range(n)]


def pieces_of(ways: Sequence[Way], piece_m: float = PIECE_M, corridor_m: float = CORRIDOR_M) -> list[Piece]:
    out = []
    for w in ways:
        for i, seg in enumerate(cut(w.line, piece_m)):
            out.append(Piece(f"{w.way_id}:{i:03d}", w.way_id, w.voltage_kv, w.fingrid, w.ref,
                             seg.length, seg.buffer(corridor_m)))
    return out


# Coverage


def inner_footprint(a: Acquisition, margin_m: float = MARGIN_M) -> BaseGeometry:
    """The acquisition's footprint in EPSG:3067, shrunk by the margin (the rule of plans.passes_over)."""
    return plans._reproject(shapely.segmentize(a.footprint, plans.SEGMENT_DEG), plans._TO_3067).buffer(-margin_m)


def passes_over_tree(
    corridors: dict[str, BaseGeometry],
    acquisitions: list[Acquisition],
    now: datetime,
    margin_m: float = MARGIN_M,
) -> list[tuple[Acquisition, set[str]]]:
    """`plans.passes_over` with a spatial index: the same rule and the same result, fast for the whole grid."""
    if not corridors:
        return []
    ids = list(corridors)
    geoms = [corridors[i] for i in ids]
    tree = STRtree(geoms)
    area_ll = box(*plans._reproject(box(*shapely.total_bounds(geoms)), plans._TO_LL).bounds)
    out = []
    for a in sorted((a for a in acquisitions if a.mode == "IW" and a.start > now), key=lambda a: a.start):
        if not a.footprint.intersects(area_ll):
            continue
        hits = tree.query(inner_footprint(a, margin_m), predicate="covers")
        if len(hits):
            out.append((a, {ids[i] for i in hits}))
    return out


def _hours(d: timedelta) -> float:
    return d.total_seconds() / 3600


def piece_coverage(acquisitions: Sequence[Acquisition], now: datetime, end: datetime) -> PieceCoverage:
    """One piece's passes and gaps from the acquisitions that cover it; those outside (now, end) are left out."""
    inside = [a for a in acquisitions if now < a.start < end]
    starts = tuple(sorted({a.start for a in inside}))
    orbits = frozenset(a.orbit_relative for a in inside if a.orbit_relative is not None)
    points = (now,) + starts
    gaps = tuple(_hours(b - a) for a, b in zip(points, points[1:]))
    return PieceCoverage(starts, orbits, gaps, _hours(end - points[-1]))


def coverage(
    piece_ids: Sequence[str],
    passes: list[tuple[Acquisition, set[str]]],
    now: datetime,
    end: datetime,
) -> dict[str, PieceCoverage]:
    """Each piece's coverage in the window from the passes (as `passes_over_tree` gives them)."""
    by_piece: dict[str, list[Acquisition]] = {pid: [] for pid in piece_ids}
    for a, covered in passes:
        for pid in covered:
            if pid in by_piece:
                by_piece[pid].append(a)
    return {pid: piece_coverage(acqs, now, end) for pid, acqs in by_piece.items()}


# Summaries


def weighted_quantile(values: Sequence[float], weights: Sequence[float], q: float) -> float:
    """The smallest value with at least the share q of the weight at or below it."""
    order = sorted(zip(values, weights))
    total = sum(weights)
    acc = 0.0
    for value, weight in order:
        acc += weight
        if acc >= q * total * (1 - 1e-12):
            return value
    return order[-1][0]


def _stats(values: Sequence[float], weights: Sequence[float], keys: Sequence[str]) -> dict:
    if not values:
        return {k: None for k in keys}
    fns = {
        "median": lambda: weighted_quantile(values, weights, 0.5),
        "mean": lambda: sum(v * w for v, w in zip(values, weights)) / sum(weights),
        "p95": lambda: weighted_quantile(values, weights, 0.95),
        "min": lambda: min(values),
        "max": lambda: max(values),
    }
    return {k: round(fns[k](), 1) for k in keys}


def summarise(pieces: Sequence[Piece], cov: dict[str, PieceCoverage]) -> dict:
    """The coverage of a set of pieces, every figure weighted by the pieces' length."""
    km = [p.length_m / 1000 for p in pieces]
    covs = [cov[p.piece_id] for p in pieces]
    total = sum(km)
    gaps = [(g, k) for c, k in zip(covs, km) for g in c.gaps_h]
    out = {
        "km": round(total, 1),
        "pieces": len(pieces),
        "passes_per_piece": _stats([len(c.passes) for c in covs], km, ("median", "mean", "min", "max")),
        "relative_orbits_per_piece": _stats([len(c.orbits) for c in covs], km, ("median", "min", "max")),
        "gap_h": _stats([g for g, _ in gaps], [k for _, k in gaps], ("median", "mean", "p95", "max")),
        "worst_gap_h_per_piece": _stats([c.worst_gap_h for c in covs], km, ("median", "p95", "max")),
    }
    for limit in GAP_LIMITS_H:
        ok = sum(k for c, k in zip(covs, km) if c.covered and c.worst_gap_h <= limit)
        out[f"share_of_km_worst_gap_at_most_{limit}_h"] = round(ok / total, 3) if total else None
    out["km_never_covered"] = round(sum(k for c, k in zip(covs, km) if not c.covered), 1)
    return out


def km_by_voltage(ways: Sequence[Way]) -> dict[str, float]:
    return {str(kv): round(sum(w.line.length for w in ways if w.voltage_kv == kv) / 1000, 1) for kv in CLASSES_KV}


def by_line(pieces: Sequence[Piece], cov: dict[str, PieceCoverage]) -> list[dict]:
    """Per line (Fingrid's line number from OSM's `ref`, else the way): km, the median and the worst gap."""
    groups: dict[str, list[Piece]] = {}
    for p in pieces:
        groups.setdefault(p.ref or f"way {p.way_id}", []).append(p)
    out = []
    for key in sorted(groups):
        ps = groups[key]
        s = summarise(ps, cov)
        out.append({
            "line": key,
            "voltage_kv": max(p.voltage_kv for p in ps),
            "km": s["km"],
            "passes_per_piece_median": s["passes_per_piece"]["median"],
            "gap_h_median": s["gap_h"]["median"],
            "worst_gap_h": s["worst_gap_h_per_piece"]["max"],
            "km_never_covered": s["km_never_covered"],
        })
    return out


def processing_cost(km: float, orbits_per_piece: float) -> dict:
    """The demo line's measured processing cost scaled to the grid: arithmetic, not a measurement."""
    pu_year = DEMO_PU_YEAR * (km / DEMO_KM) * (orbits_per_piece / DEMO_ORBITS)
    return {
        "kind": "arithmetic from the demo line's measured cost, not measured on the grid",
        "rule": "demo PU a year x (grid km / demo km) x (relative orbits per piece, median / demo orbits)",
        "demo_pu_year": DEMO_PU_YEAR,
        "demo_km": DEMO_KM,
        "demo_orbits": DEMO_ORBITS,
        "grid_km": round(km, 1),
        "relative_orbits_per_piece": orbits_per_piece,
        "pu_year": round(pu_year),
        "pu_month": round(pu_year / 12),
        "free_tier_pu_month": FREE_TIER_PU_MONTH,
        "share_of_free_tier": round(pu_year / 12 / FREE_TIER_PU_MONTH, 3),
        "assumes": "the cost grows with the corridor's length and with the number of relative orbits processed",
    }


# Inputs: the cached plans and one Overpass query


def cached_plans(folder: Path, now: datetime) -> list[tuple[plans.PlanFile, Path]]:
    """Per satellite the newest cached plan file issued by `now` that still runs after it."""
    found = []
    for path in sorted(folder.glob("*.kml")):
        m = CACHED_PLAN.match(path.name)
        if m:
            sat, start, stop = m.groups()
            fmt = "%Y%m%dt%H%M%S"
            found.append(plans.PlanFile(sat.upper(), plans._utc(start, fmt), plans._utc(stop, fmt), path.stem))
    by_name = {path.stem: path for path in folder.glob("*.kml")}
    return [(f, by_name[f.name]) for f in plans.current_files(found, now)]


def fetch_grid(cache: Path) -> dict:
    """Fingrid's lines from OSM with their geometry: one Overpass query, cached as raw JSON."""
    if cache.exists():
        return json.loads(cache.read_text())
    body = urllib.parse.urlencode({"data": OVERPASS_QUERY}).encode()
    req = urllib.request.Request(env("GG_OVERPASS_URL"), data=body, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=OVERPASS_TIMEOUT_S) as resp:
            raw = resp.read()
    except urllib.error.HTTPError as e:
        raise SystemExit(f"Overpass refused the query: HTTP {e.code} {e.reason}") from None
    except (urllib.error.URLError, TimeoutError) as e:
        raise SystemExit(f"Overpass gave no answer within {OVERPASS_TIMEOUT_S} s: {e}") from None
    data = json.loads(raw)
    remark = data.get("remark", "")
    if "error" in remark.lower():
        raise SystemExit(f"Overpass stopped the query, the answer is partial and not cached: {remark}")
    if not any(el.get("type") == "way" for el in data.get("elements", [])):
        raise SystemExit("Overpass returned no power line ways; nothing cached")
    cache.parent.mkdir(parents=True, exist_ok=True)
    part = cache.with_suffix(".json.part")
    part.write_bytes(raw)
    part.rename(cache)
    return data


def _utc_arg(text: str | None) -> datetime:
    if not text:
        return datetime.now(timezone.utc).replace(second=0, microsecond=0)
    t = datetime.fromisoformat(text)
    return t.replace(tzinfo=timezone.utc) if t.tzinfo is None else t.astimezone(timezone.utc)


def main() -> None:
    """gg-coverage: how often a free Sentinel-1 pass covers each part of Fingrid's grid, as JSON."""
    parser = argparse.ArgumentParser(prog="gg-coverage", description=__doc__.split("\n")[0])
    parser.add_argument("--now", help="the window's start, ISO 8601 in UTC (default: now)")
    parser.add_argument("--out", type=Path, help="the JSON file to write (default: data/raw/coverage/)")
    parser.add_argument("--plans", type=Path, default=RAW / "s1_plans", help="the folder of cached plan KML files")
    parser.add_argument("--osm-cache", type=Path, default=RAW / "coverage" / "fingrid_lines_osm.json",
                        help="the Overpass response, queried once and cached")
    args = parser.parse_args()
    now = _utc_arg(args.now)
    out_path = args.out or RAW / "coverage" / f"coverage_{now:%Y%m%dT%H%MZ}.json"

    files = cached_plans(args.plans, now)
    if not files:
        raise SystemExit(f"no cached plan in {args.plans} runs at {now:%Y-%m-%dT%H:%MZ}; "
                         "gg-layers s1-plans downloads the current ones")
    acquisitions: list[Acquisition] = []
    for _, path in files:
        acquisitions += plans.parse_plan(path.read_bytes())
    end = min(f.stop for f, _ in files)

    ways, left_out = grid_ways(fetch_grid(args.osm_cache))
    pieces = pieces_of(ways)
    passes = passes_over_tree({p.piece_id: p.corridor for p in pieces}, acquisitions, now)
    cov = coverage([p.piece_id for p in pieces], passes, now, end)

    fingrid_ways = [w for w in ways if w.fingrid]
    fingrid = [p for p in pieces if p.fingrid]
    untagged = [p for p in pieces if not p.fingrid]
    grid = summarise(fingrid, cov)
    orbits_median = grid["relative_orbits_per_piece"]["median"] or 0
    demo_way = json.loads((ROOT / "data" / "demo_area.json").read_text())["osm_line_way"]
    demo = [p for p in pieces if p.way_id == demo_way]

    summary = {
        "what": "How often a free Sentinel-1 IW pass covers each part of Fingrid's grid, from ESA's "
                "published acquisition plans (decision T40), measured from the plans.",
        "now": now.isoformat(timespec="minutes"),
        "window_end": end.isoformat(timespec="minutes"),
        "window_days": round(_hours(end - now) / 24, 2),
        "plan_files": [f.name for f, _ in files],
        "iw_acquisitions_in_window": sum(a.mode == "IW" and now < a.start < end for a in acquisitions),
        "iw_acquisitions_over_the_grid": sum(now < a.start < end for a, _ in passes),
        "rule": {
            "piece_km": PIECE_M / 1000,
            "corridor_half_width_m": CORRIDOR_M,
            "footprint_margin_m": MARGIN_M,
            "mode": "IW",
            "gaps": "from now to the first pass and between consecutive passes (distinct start times); "
                    "the worst gap also counts the last pass to the window's end; weighted by km",
        },
        "grid_source": {
            "source": "OpenStreetMap (ODbL), one Overpass query: power=line ways in Finland whose operator "
                      f"is Fingrid or whose operator:wikidata is {FINGRID_WIKIDATA}, at 110, 220 or 400 kV",
            "note": "OSM's tagging, not Fingrid's register; Fingrid reports about 14,000-15,000 km of lines. "
                    "A way listing several voltages counts once, in its highest class.",
            "ways": len(fingrid_ways),
            "km": round(sum(w.line.length for w in fingrid_ways) / 1000, 1),
            "km_by_voltage": km_by_voltage(fingrid_ways),
            "km_listing_several_classes": round(sum(
                w.line.length for w in fingrid_ways if sum(kv in CLASSES_KV for kv in w.voltages_kv) > 1
            ) / 1000, 1),
            "ways_left_out": left_out,
        },
        "grid": grid,
        "by_voltage": {str(kv): summarise([p for p in fingrid if p.voltage_kv == kv], cov) for kv in CLASSES_KV},
        "demo_line": {"osm_way": demo_way, **summarise(demo, cov)} if demo else {
            "osm_way": demo_way, "note": "not among the ways of the query"},
        "untagged_220_400_kv": {
            "note": "OSM's 220 and 400 kV power=line ways in Finland with no operator tag: most such lines "
                    "are Fingrid's, but OSM does not say so; not counted in the grid figures",
            "ways": sum(not w.fingrid for w in ways),
            "km_by_voltage": km_by_voltage([w for w in ways if not w.fingrid]),
            **summarise(untagged, cov),
        },
        "processing_cost": processing_cost(grid["km"], orbits_median),
        "attribution": "Map data from OpenStreetMap (ODbL); acquisition plans published by ESA",
    }
    lines = by_line(fingrid, cov)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps({**summary, "lines": lines}, indent=2))
    print(json.dumps({**summary, "lines_in_file": len(lines), "written_to": str(out_path)}, indent=2))


if __name__ == "__main__":
    main()
