"""Tests for the whole grid's coverage: OSM's voltages and operators, pieces, the -2 km rule, gaps and sums."""

import json
from datetime import datetime, timedelta, timezone

import pytest
import shapely
from shapely.geometry import LineString, box

from ggengine import coverage, plans
from ggengine.plans import Acquisition

UTC = timezone.utc
NOW = datetime(2026, 11, 28, 7, 0, tzinfo=UTC)


def footprint_3067(geom, distance_m):
    """A footprint in lon/lat whose edge lies `distance_m` outside the geometry's bounding box."""
    square = shapely.segmentize(box(*geom.bounds).buffer(distance_m, join_style="mitre"), 200)
    return plans._reproject(square, plans._TO_LL)


def acquisition(hours, footprint, orbit=58, mode="IW", satellite="S1D", datatake="ADBB"):
    start = NOW + timedelta(hours=hours)
    return Acquisition(satellite, datatake, mode, "DV", start, start + timedelta(minutes=2), orbit, footprint)


# Two 1 km pieces near 62 N 25.1 E in EPSG:3067, 5 km apart.
LINE_A = LineString([(400000, 6876000), (400000, 6877000)])
LINE_B = LineString([(405000, 6876000), (405000, 6877000)])
CORR_A = LINE_A.buffer(31)
CORR_B = LINE_B.buffer(31)


def test_a_way_may_list_several_voltages_and_counts_in_its_highest_class():
    assert coverage.parse_voltages("400000;110000") == (400, 110)
    assert coverage.parse_voltages("110000") == (110,)
    assert coverage.parse_voltages("500000;400000;0") == (500, 400, 0)
    assert coverage.parse_voltages("110 kV") == (110,)
    assert coverage.parse_voltages(None) == ()
    assert coverage.voltage_class((400, 110)) == 400
    assert coverage.voltage_class((220, 110)) == 220
    assert coverage.voltage_class((500, 400, 0)) == 400
    assert coverage.voltage_class((0,)) is None, "an electrode line is not in the grid"
    assert coverage.voltage_class((45, 20)) is None


def test_fingrid_is_the_operator_by_name_or_by_wikidata():
    assert coverage.is_fingrid({"operator": "Fingrid"})
    assert coverage.is_fingrid({"operator": "Fingrid Oyj"})
    assert coverage.is_fingrid({"operator": "Fingrid;Elenia"})
    assert coverage.is_fingrid({"operator:wikidata": "Q1417185"})
    assert not coverage.is_fingrid({"operator": "Caruna", "operator:wikidata": "Q18688714"})
    assert not coverage.is_fingrid({})


def way(way_id, tags, coords=((25.0, 62.0), (25.0, 62.02))):
    return {"type": "way", "id": way_id, "tags": {"power": "line", **tags},
            "geometry": [{"lon": lon, "lat": lat} for lon, lat in coords]}


def test_the_grid_keeps_fingrid_and_untagged_220_400_kv_ways_and_counts_what_it_leaves_out():
    data = {"elements": [
        way(1, {"operator": "Fingrid", "voltage": "400000;110000", "ref": "1896"}),
        way(2, {"voltage": "400000"}),
        way(3, {"operator": "Caruna", "voltage": "220000"}),
        way(4, {"operator": "Fingrid", "voltage": "0"}),
        way(5, {"operator": "Fingrid", "voltage": "220000", "disused": "yes"}),
        way(6, {"operator": "Fingrid", "voltage": "110000"}, coords=((25.0, 62.0),)),
        {"type": "node", "id": 7, "lat": 62.0, "lon": 25.0},
    ]}
    ways, left_out = coverage.grid_ways(data)
    assert [(w.way_id, w.voltage_kv, w.fingrid, w.ref) for w in ways] == [(1, 400, True, "1896"), (2, 400, False, None)]
    assert ways[0].voltages_kv == (400, 110)
    assert ways[0].line.length == pytest.approx(2226, rel=0.01), "2.2 km of meridian, in metres"
    assert left_out == {"disused": 1, "not 110, 220 or 400 kV": 1,
                        "neither Fingrid nor untagged 220 or 400 kV": 1, "no geometry": 1}


def test_a_line_is_cut_into_pieces_of_about_one_km_that_add_up_to_it():
    line = LineString([(0, 0), (3400, 0)])
    pieces = coverage.cut(line)
    assert len(pieces) == 3
    assert sum(p.length for p in pieces) == pytest.approx(3400)
    assert pieces[0].coords[0] == (0, 0) and pieces[-1].coords[-1] == (3400, 0)
    assert len(coverage.cut(LineString([(0, 0), (300, 0)]))) == 1, "a short way is one piece"


def west_edge_at(geom, distance_m):
    """A wide footprint in lon/lat whose west edge lies `distance_m` west of the geometry."""
    minx, miny, maxx, maxy = geom.bounds
    square = shapely.segmentize(box(minx - distance_m, miny - 30000, maxx + 30000, maxy + 30000), 200)
    return plans._reproject(square, plans._TO_LL)


def test_a_piece_is_covered_only_when_the_footprint_shrunk_by_2_km_covers_its_corridor():
    acq = [
        acquisition(10, west_edge_at(CORR_A, 1500), datatake="NEAR-EDGE"),
        acquisition(20, west_edge_at(CORR_A, 2500), datatake="INSIDE"),
        acquisition(30, west_edge_at(CORR_A, -20), datatake="ACROSS"),  # the edge cuts the corridor
    ]
    passes = coverage.passes_over_tree({"a": CORR_A}, acq, NOW)
    assert [(a.datatake, s) for a, s in passes] == [("INSIDE", {"a"})]
    assert [(a.datatake, s) for a, s in plans.passes_over({"a": CORR_A}, acq, NOW)] == [("INSIDE", {"a"})]


def test_the_spatial_index_agrees_with_plans_passes_over():
    corridors = {"a": CORR_A, "b": CORR_B, "c": LineString([(402000, 6876000), (402000, 6877000)]).buffer(31)}
    acq = [
        acquisition(30, footprint_3067(CORR_A.union(CORR_B), 5000), orbit=160),  # covers all three
        acquisition(5, footprint_3067(CORR_A, 3000), orbit=51),  # a only
        acquisition(8, footprint_3067(CORR_B, 1000), orbit=87),  # within the margin: none
        acquisition(12, footprint_3067(CORR_A, 3000), mode="SM"),  # not IW
        acquisition(-4, footprint_3067(CORR_A, 3000)),  # already past
        acquisition(40, footprint_3067(LineString([(600000, 7500000), (600000, 7501000)]), 3000)),  # elsewhere
    ]
    slow = plans.passes_over(corridors, acq, NOW)
    fast = coverage.passes_over_tree(corridors, acq, NOW)
    assert [(a.start, s) for a, s in fast] == [(a.start, s) for a, s in slow]
    assert [(a.orbit_relative, sorted(s)) for a, s in fast] == [(51, ["a"]), (160, ["a", "b", "c"])]


def test_gaps_run_from_now_to_the_first_pass_and_between_distinct_start_times():
    fp = footprint_3067(CORR_A, 5000)
    end = NOW + timedelta(hours=120)
    acqs = [
        acquisition(34, fp, orbit=160),
        acquisition(10, fp, orbit=51),
        acquisition(34, fp, orbit=160, satellite="S1C"),  # the same start time is one pass
        acquisition(100, fp, orbit=87),
        acquisition(-5, fp),  # before the window
        acquisition(130, fp),  # after the plans end
    ]
    c = coverage.piece_coverage(acqs, NOW, end)
    assert len(c.passes) == 3
    assert c.orbits == frozenset({51, 87, 160})
    assert c.gaps_h == pytest.approx((10, 24, 66))
    assert c.closing_h == pytest.approx(20)
    assert c.worst_gap_h == pytest.approx(66)


def test_a_piece_the_plans_stop_covering_never_reads_as_watched():
    c = coverage.piece_coverage([acquisition(5, footprint_3067(CORR_A, 5000))], NOW, NOW + timedelta(hours=200))
    assert c.gaps_h == pytest.approx((5,))
    assert c.worst_gap_h == pytest.approx(195), "the last pass to the end of the window is a lower bound"


def test_a_piece_never_covered_has_the_whole_window_as_its_gap_and_is_counted_apart():
    end = NOW + timedelta(hours=480)
    never = coverage.piece_coverage([], NOW, end)
    assert not never.covered and never.gaps_h == () and never.worst_gap_h == pytest.approx(480)

    ways = [
        coverage.Way(1, 400, (400,), True, "1896", LINE_A),
        coverage.Way(2, 110, (110,), True, None, LineString([(405000, 6876000), (405000, 6879000)])),
    ]
    pieces = coverage.pieces_of(ways)
    assert [p.piece_id for p in pieces] == ["1:000", "2:000", "2:001", "2:002"]
    fp = footprint_3067(CORR_A, 3000)  # covers way 1 only
    acq = [acquisition(h, fp, orbit=o) for h, o in ((12, 51), (36, 160), (110, 51))]
    passes = coverage.passes_over_tree({p.piece_id: p.corridor for p in pieces}, acq, NOW)
    cov = coverage.coverage([p.piece_id for p in pieces], passes, NOW, end)
    s = coverage.summarise(pieces, cov)
    assert s["km"] == pytest.approx(4.0)
    assert s["km_never_covered"] == pytest.approx(3.0)
    assert s["gap_h"] == {"median": 24.0, "mean": 36.7, "p95": 74.0, "max": 74.0}
    assert s["worst_gap_h_per_piece"]["max"] == pytest.approx(480)
    assert s["share_of_km_worst_gap_at_most_72_h"] == 0.0, "way 1's worst gap is 370 h, to the window's end"
    assert s["relative_orbits_per_piece"] == {"median": 0, "min": 0, "max": 2}


def test_figures_are_weighted_by_length():
    assert coverage.weighted_quantile([10, 100], [1, 3], 0.5) == 100
    assert coverage.weighted_quantile([10, 100], [3, 1], 0.5) == 10
    assert coverage.weighted_quantile([10, 100], [1, 1], 0.5) == 10, "the lower of two halves"
    assert coverage.weighted_quantile([5, 1, 3], [1, 1, 1], 0.95) == 5


def test_the_processing_cost_is_stated_as_arithmetic_from_the_demo_line():
    same = coverage.processing_cost(44.16, 2)
    assert same["pu_year"] == 106 and same["kind"].startswith("arithmetic")
    scaled = coverage.processing_cost(441.6, 4)
    assert scaled["pu_year"] == 2120
    assert scaled["share_of_free_tier"] == pytest.approx(2120 / 12 / 10_000, abs=0.001)


def test_the_cached_plans_give_the_newest_file_per_satellite_running_now(tmp_path):
    for name in ("s1c_mp_user_20261120t180204_20261212t201100", "s1c_mp_user_20261126t171528_20261218t194100",
                 "s1d_mp_user_20261127t180643_20261217t195000", "s1d_mp_user_20261129t180643_20261219t195000",
                 "notes"):
        (tmp_path / f"{name}.kml").write_text("<kml/>")
    files = coverage.cached_plans(tmp_path, NOW)
    assert [f.name for f, _ in files] == ["s1c_mp_user_20261126t171528_20261218t194100",
                                          "s1d_mp_user_20261127t180643_20261217t195000"]
    assert files[1][1] == tmp_path / "s1d_mp_user_20261127t180643_20261217t195000.kml"


def test_a_cached_overpass_answer_is_read_without_a_query(tmp_path, monkeypatch):
    monkeypatch.delenv("GG_OVERPASS_URL", raising=False)
    cache = tmp_path / "lines.json"
    cache.write_text(json.dumps({"elements": [way(1, {"operator": "Fingrid", "voltage": "110000"})]}))
    assert coverage.fetch_grid(cache)["elements"][0]["id"] == 1
