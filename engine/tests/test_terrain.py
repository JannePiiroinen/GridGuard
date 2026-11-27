"""Tests for the terrain per span: water, wet ground, the walk from a car road and the visit cost."""

import pytest
from shapely import STRtree
from shapely.geometry import LineString, Polygon, box

from ggengine import terrain

PARAMS = terrain.WalkParams(dry_km_h=4.0, wet_km_h=2.5, detour_factor=1.3, search_m=2000, crew=2,
                            eur_per_person_hour=60)
SPAN = LineString([(1000, 0), (1000, 400)])  # a span running north
CORRIDOR = SPAN.buffer(30, cap_style="flat")  # 60 m by 400 m
NOTHING = LineString()


def walk(roads, water=NOTHING, wet=NOTHING, params=PARAMS):
    return terrain.walk_from_road(SPAN, roads, STRtree(roads), water, wet, params)


def test_the_water_share_is_the_part_of_the_corridor_in_water():
    lake = box(900, 300, 1100, 500)  # covers the corridor's northern 100 m
    assert terrain.share_of(CORRIDOR, lake) == pytest.approx(0.25)
    assert terrain.share_of(CORRIDOR, NOTHING) == 0.0
    assert terrain.share_of(CORRIDOR, box(0, 0, 5000, 5000)) == 1.0


def test_a_road_300_m_away_is_a_walk_of_six_minutes():
    w = walk([LineString([(1300, -500), (1300, 900)])])
    assert w.metres == pytest.approx(300.0) and not w.across_water
    assert w.minutes == pytest.approx(1.3 * 300 / (4000 / 60), abs=0.06)  # 5.85


def test_a_road_that_crosses_the_span_needs_no_walk():
    w = walk([LineString([(500, 200), (1500, 200)])])
    assert (w.metres, w.minutes) == (0.0, 0.0)


def test_bog_on_the_way_slows_the_walk():
    bog = box(1100, -100, 1200, 500)  # 100 m of the 300 m path
    w = walk([LineString([(1300, -500), (1300, 900)])], wet=bog)
    assert w.wet_metres == pytest.approx(100.0)
    assert w.minutes == pytest.approx(1.3 * (200 / (4000 / 60) + 100 / (2500 / 60)), abs=0.06)  # 7.02


def test_water_on_the_way_sends_the_crew_from_the_road_on_the_other_side():
    lake = box(1100, -1000, 1200, 1400)  # between the span and the near road
    near, far = LineString([(1300, -500), (1300, 900)]), LineString([(400, -500), (400, 900)])
    w = walk([near, far], water=lake)
    assert w.metres == pytest.approx(600.0) and not w.across_water


def test_a_span_with_water_on_every_side_is_across_water_and_its_walk_unknown():
    lake = Polygon(box(700, -300, 1300, 700).exterior, [box(940, -40, 1060, 440).exterior])  # a ring of water
    w = walk([LineString([(1500, -500), (1500, 900)]), LineString([(400, -500), (400, 900)])], water=lake)
    assert w.metres is None and w.minutes is None and w.across_water


def test_no_road_within_the_search_distance_is_an_unknown_walk_but_not_water():
    w = walk([LineString([(9000, 0), (9000, 400)])])
    assert w.minutes is None and not w.across_water


def test_the_visit_costs_the_base_plus_the_crews_time_there_and_back():
    six_minutes = terrain.Walk(300.0, 6.0, 0.0, False)
    assert terrain.visit_cost(650, six_minutes, PARAMS) == pytest.approx(650 + 2 * 6.0 * 2 * 1.0)  # 674
    assert terrain.visit_cost(650, terrain.Walk(0.0, 0.0, 0.0, False), PARAMS) == 650
    unknown = terrain.Walk(None, None, 0.0, True)
    longest = 1.3 * 2000 / (2500 / 60)  # 62.4 minutes: the search distance at the wet pace
    assert terrain.visit_cost(650, unknown, PARAMS) == pytest.approx(650 + 2 * longest * 2, abs=0.01)


def test_each_span_gets_its_terrain():
    second = LineString([(1000, 400), (1000, 800)])
    spans = [("S-001", SPAN, CORRIDOR), ("S-002", second, second.buffer(30, cap_style="flat"))]
    lake = box(900, 520, 1100, 900)  # most of the second span's corridor
    bog = box(900, 0, 1100, 200)  # half of the first span's corridor
    road = LineString([(1300, -500), (1300, 300)])
    first, other = terrain.span_terrain(spans, [lake], [bog], [road], 650, PARAMS)
    assert (first.water_share, first.wet_ground) == (0.0, True) and first.wet_share == pytest.approx(0.5)
    assert first.walk.metres == pytest.approx(300.0) and first.visit_cost_eur > 650
    assert other.water_share == pytest.approx(0.7) and not other.wet_ground
    assert other.walk.metres == pytest.approx((300 ** 2 + 100 ** 2) ** 0.5, abs=0.1), "to the dry end of the span"
