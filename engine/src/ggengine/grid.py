"""Lines, towers and spans: pure geometry in EPSG:3067, no network and no database.

Towers are taken from the MML topographic database where an MML high-voltage pole lies close to an
OSM tower of the demo line, otherwise from OSM. They are ordered by chainage along the line and get
deterministic ids, so a rerun gives the same ids and field reports stay attached to their spans.
"""

from __future__ import annotations

from dataclasses import dataclass

from shapely import STRtree, set_precision
from shapely.geometry import LineString, MultiPolygon, Point, Polygon
from shapely.geometry.base import BaseGeometry

# An MML pole within this distance of an OSM tower of the line is the same tower. The parallel
# 110 kV line runs 27-32 m west of the 400 kV line on the demo section, so its poles stay out.
MATCH_MAX_M = 12.0

# Corridor and reference strip, in metres from the centre lines (Fingrid's typical openings:
# 400 kV 36-42 m and 110 kV 26-30 m wide, plus a 10 m border zone on each side).
CORRIDOR_400_M = 31.0
CORRIDOR_PARALLEL_M = 25.0
REFERENCE_INNER_M = 60.0
REFERENCE_OUTER_M = 150.0


@dataclass(frozen=True)
class Tower:
    tower_id: str
    ordinal: int
    number: str
    x: float
    y: float
    chainage_m: float
    source: str  # "mtk" or "osm"


@dataclass(frozen=True)
class Span:
    span_id: str
    tower_a: str
    tower_b: str
    geom: LineString
    corridor: MultiPolygon
    reference: MultiPolygon


def tower_id(ordinal: int) -> str:
    return f"T-{ordinal:03d}"


def span_id(ordinal: int) -> str:
    """A span is named after the tower it starts from, counted along the chainage."""
    return f"S-{ordinal:03d}"


def orient(line: LineString, chainage_from: str) -> LineString:
    """Chainage 0 at the south (or north) end of the line."""
    first, last = line.coords[0], line.coords[-1]
    south_first = first[1] <= last[1]
    if (chainage_from == "south") != south_first:
        return LineString(list(line.coords)[::-1])
    return line


def match_towers(
    line: LineString,
    osm_towers: list[tuple[float, float, str | None]],
    mtk_poles: list[tuple[float, float]],
    max_dist: float = MATCH_MAX_M,
) -> list[Tower]:
    """Each OSM tower takes the nearest unused MML pole within max_dist, else keeps its OSM position.

    osm_towers: (x, y, plate number or None). The towers come back ordered by chainage along `line`,
    numbered from 1; the plate number is used when OSM has one, otherwise the ordinal.
    """
    tree = STRtree([Point(x, y) for x, y in mtk_poles]) if mtk_poles else None
    used: set[int] = set()
    placed: list[tuple[float, float, float, str | None, str]] = []
    for ox, oy, ref in osm_towers:
        x, y, source = ox, oy, "osm"
        if tree is not None:
            candidates = tree.query(Point(ox, oy).buffer(max_dist))
            best = None
            for idx in candidates:
                idx = int(idx)
                if idx in used:
                    continue
                px, py = mtk_poles[idx]
                d = ((px - ox) ** 2 + (py - oy) ** 2) ** 0.5
                if d <= max_dist and (best is None or d < best[0]):
                    best = (d, idx)
            if best is not None:
                used.add(best[1])
                x, y = mtk_poles[best[1]]
                source = "mtk"
        placed.append((line.project(Point(x, y)), x, y, ref, source))
    placed.sort(key=lambda t: t[0])
    towers = []
    for i, (chainage, x, y, ref, source) in enumerate(placed, start=1):
        number = ref.strip() if ref and ref.strip() else str(i)
        towers.append(Tower(tower_id(i), i, number, x, y, chainage, source))
    return towers


def _multi(geom: BaseGeometry) -> MultiPolygon:
    if geom.is_empty:
        return MultiPolygon()
    if isinstance(geom, Polygon):
        return MultiPolygon([geom])
    if isinstance(geom, MultiPolygon):
        return geom
    polys = [g for g in getattr(geom, "geoms", []) if isinstance(g, Polygon)]
    return MultiPolygon(polys)


def build_spans(towers: list[Tower], parallel: LineString | None = None) -> list[Span]:
    """Straight spans between consecutive towers, each with its corridor and reference strip.

    The corridor is the 400 kV opening with its border zones, plus the parallel line's opening
    where it runs beside the span. The reference strip lies beyond both corridors and their guard
    band, up to REFERENCE_OUTER_M; it carries the wide change (weather, season) that cancels out.
    """
    spans = []
    for a, b in zip(towers, towers[1:]):
        geom = LineString([(a.x, a.y), (b.x, b.y)])
        slab = _snap(geom.buffer(REFERENCE_OUTER_M, cap_style="flat"))
        corridor = _snap(geom.buffer(CORRIDOR_400_M, cap_style="flat"))
        inner = _snap(geom.buffer(REFERENCE_INNER_M, cap_style="flat"))
        if parallel is not None:
            corridor = _snap(corridor.union(_snap(parallel.buffer(CORRIDOR_PARALLEL_M)).intersection(slab)))
            inner = _snap(inner.union(_snap(parallel.buffer(REFERENCE_INNER_M)).intersection(slab)))
        reference = _snap(slab.difference(inner))
        corridor, reference = _multi(corridor), _multi(reference)
        overlap = corridor.intersection(reference).area
        if overlap > 1.0:
            raise ValueError(f"{span_id(a.ordinal)}: corridor and reference strip overlap by {overlap:.1f} m2")
        spans.append(Span(span_id(a.ordinal), a.tower_id, b.tower_id, geom, corridor, reference))
    return spans


# Overlay on a 1 cm grid. Without it, floating-point overlay in GEOS returned the whole corridor as
# the intersection of the corridor and the reference strip on three real spans (27.11.2026).
GRID_SIZE_M = 0.01


def _snap(geom: BaseGeometry) -> BaseGeometry:
    return set_precision(geom, GRID_SIZE_M)
