"""Terrain per span (decision P2) from MML's open topographic database: what the satellite cannot check and
what a visit costs.

- *Water.* The share of the span's corridor that is lake or river. A corridor that is mostly water cannot
  show the change the layers look for, so its span is `unchecked` (events.py), never a pass.
- *Wet ground.* Whether at least a quarter of the corridor is bog or paludified ground: slower to walk,
  and a flag for the crew.
- *The walk.* From the nearest car road to the span along a straight path that does not cross water, with
  a detour factor for real terrain and a slower pace on wet ground. No dry path within the search
  distance means the span lies across water: the walk is unknown, and the visit is priced at the longest
  walk the search covers.
- *The visit cost.* The level's dedicated visit plus the crew's time for the walk there and back.

The speeds, the crew and the rate are estimates in data/cost_params.json until the operator gives its own.
Radar shadow and layover from the elevation model are not here yet: `span.radar_visible` stays unknown.
Geometry in, numbers out: deterministic and tested; the map sheets are read in sources.py.
"""

from __future__ import annotations

from dataclasses import dataclass

from shapely import STRtree
from shapely.geometry import LineString
from shapely.geometry.base import BaseGeometry
from shapely.ops import nearest_points, unary_union

# Feature classes of MML's topographic database (kohdeluokka), checked on the demo line's sheets.
CAR_ROAD_CLASSES = (12111, 12112, 12121, 12122, 12131, 12132, 12141)  # roads Ia to IIIb and driveable roads
WATER_CLASSES = (36200, 36211, 36313)  # lake, sea, river as an area
WET_CLASSES = (35300, 35411, 35412, 35421, 35422)  # paludified ground and the four kinds of bog

WET_GROUND_SHARE = 0.25  # the corridor counts as wet ground from this share of bog or paludified ground


@dataclass(frozen=True)
class WalkParams:
    """How a crew walks and what its time costs: the `visit` block of data/cost_params.json."""

    dry_km_h: float
    wet_km_h: float
    detour_factor: float  # a real path against the straight line
    search_m: float  # how far from the span a car road is looked for
    crew: int
    eur_per_person_hour: float

    @classmethod
    def from_json(cls, data: dict) -> "WalkParams":
        return cls(float(data["walk_dry_km_h"]), float(data["walk_wet_km_h"]), float(data["detour_factor"]),
                   float(data["search_m"]), int(data["crew"]), float(data["eur_per_person_hour"]))


@dataclass(frozen=True)
class Walk:
    metres: float | None  # the straight path's length; None when no dry path was found
    minutes: float | None
    wet_metres: float  # the part of the path on bog or paludified ground
    across_water: bool  # every path from a car road within the search distance crosses water


@dataclass(frozen=True)
class SpanTerrain:
    span_id: str
    water_share: float
    wet_share: float
    wet_ground: bool
    walk: Walk
    visit_cost_eur: float


def share_of(corridor: BaseGeometry, features: BaseGeometry) -> float:
    """The share of the corridor's area inside `features`, 0 to 1."""
    if corridor.is_empty or corridor.area <= 0 or features.is_empty:
        return 0.0
    return min(1.0, corridor.intersection(features).area / corridor.area)


def walk_from_road(span: LineString, roads: list[LineString], road_index: STRtree, water: BaseGeometry,
                   wet: BaseGeometry, params: WalkParams) -> Walk:
    """The shortest straight path from a car road to the span that crosses no water."""
    near = sorted((span.distance(roads[i]), i) for i in road_index.query(span.buffer(params.search_m)))
    blocked = False
    for distance, i in near:
        if distance > params.search_m:
            break
        on_span, on_road = nearest_points(span, roads[i])
        path = LineString([on_road, on_span])
        if distance > 0 and not water.is_empty and path.intersects(water):
            blocked = True
            continue
        wet_m = path.intersection(wet).length if distance > 0 and not wet.is_empty else 0.0
        minutes = params.detour_factor * ((distance - wet_m) / (params.dry_km_h * 1000 / 60)
                                         + wet_m / (params.wet_km_h * 1000 / 60))
        return Walk(round(distance, 1), round(minutes, 1), round(wet_m, 1), False)
    return Walk(None, None, 0.0, blocked)


def longest_walk_minutes(params: WalkParams) -> float:
    """The walk the search distance covers at the wet pace: what an unknown walk is priced at."""
    return params.detour_factor * params.search_m / (params.wet_km_h * 1000 / 60)


def visit_cost(base_eur: float, walk: Walk, params: WalkParams) -> float:
    """The dedicated visit plus the crew's time for the walk there and back."""
    minutes = walk.minutes if walk.minutes is not None else longest_walk_minutes(params)
    return round(base_eur + 2 * minutes * params.crew * params.eur_per_person_hour / 60, 2)


def span_terrain(spans: list[tuple[str, LineString, BaseGeometry]], water: list[BaseGeometry],
                 wet: list[BaseGeometry], roads: list[LineString], base_eur: float,
                 params: WalkParams) -> list[SpanTerrain]:
    """The terrain of each span: (span_id, the span's line, its corridor) in EPSG:3067, in metres."""
    water_all = unary_union(water) if water else LineString()
    wet_all = unary_union(wet) if wet else LineString()
    index = STRtree(roads)
    out = []
    for span_id, line, corridor in spans:
        wet_share = share_of(corridor, wet_all)
        walk = walk_from_road(line, roads, index, water_all, wet_all, params)
        out.append(SpanTerrain(span_id, round(share_of(corridor, water_all), 4), round(wet_share, 4),
                               wet_share >= WET_GROUND_SHARE, walk, visit_cost(base_eur, walk, params)))
    return out
