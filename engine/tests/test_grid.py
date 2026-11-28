"""Tests for the grid geometry: tower matching, ordering, ids, spans, corridor and reference strip."""

from shapely.geometry import LineString, Point

from ggengine import grid

# A straight north-going line, 1 km, with towers every 250 m.
LINE = LineString([(400000, 6880000), (400000, 6881000)])
OSM = [(400000 + 2.0, 6880000 + 250 * i, None) for i in (3, 0, 2, 1, 4)]  # unordered on purpose
MTK = [(400000, 6880000 + 250 * i) for i in range(5)]
PARALLEL_POLES = [(400000 - 30, 6880000 + 250 * i) for i in range(5)]  # a 110 kV line 30 m west


def test_towers_are_ordered_by_chainage_with_deterministic_ids():
    towers = grid.match_towers(LINE, OSM, MTK)
    assert [t.tower_id for t in towers] == ["T-001", "T-002", "T-003", "T-004", "T-005"]
    assert [round(t.chainage_m) for t in towers] == [0, 250, 500, 750, 1000]
    assert towers == grid.match_towers(LINE, list(reversed(OSM)), MTK), "input order must not matter"


def test_mml_position_is_used_when_a_pole_is_close():
    towers = grid.match_towers(LINE, OSM, MTK)
    assert all(t.source == "mtk" and t.x == 400000 for t in towers)


def test_parallel_line_poles_are_not_taken():
    towers = grid.match_towers(LINE, OSM, PARALLEL_POLES)
    assert all(t.source == "osm" for t in towers), "poles 30 m away belong to the 110 kV line"


def test_a_pole_is_used_only_once():
    one_pole = [(400000, 6880000 + 125)]  # halfway between two towers, 125 m from both: too far
    towers = grid.match_towers(LINE, OSM, one_pole)
    assert sum(t.source == "mtk" for t in towers) == 0
    close = [(400000, 6880001)]
    towers = grid.match_towers(LINE, [(400000, 6880000, None), (400000, 6880002, None)], close)
    assert sum(t.source == "mtk" for t in towers) == 1


def test_plate_number_from_osm_when_present_else_ordinal():
    osm = [(400000, 6880000, "1896-7"), (400000, 6880250, None), (400000, 6880500, " ")]
    towers = grid.match_towers(LINE, osm, [])
    assert [t.number for t in towers] == ["1896-7", "2", "3"]


def test_orient_puts_chainage_zero_at_the_south_end():
    north_first = LineString([(0, 10), (0, 0)])
    assert grid.orient(north_first, "south").coords[0] == (0.0, 0.0)
    assert grid.orient(north_first, "north").coords[0] == (0.0, 10.0)


def test_spans_join_consecutive_towers():
    towers = grid.match_towers(LINE, OSM, MTK)
    spans = grid.build_spans(towers)
    assert [s.span_id for s in spans] == ["S-001", "S-002", "S-003", "S-004"]
    assert [(s.tower_a, s.tower_b) for s in spans][0] == ("T-001", "T-002")
    assert all(round(s.geom.length) == 250 for s in spans)


def test_corridor_and_reference_do_not_overlap():
    towers = grid.match_towers(LINE, OSM, MTK)
    parallel = LineString([(400000 - 30, 6879900), (400000 - 30, 6881100)])
    for s in grid.build_spans(towers, parallel):
        mid = s.geom.interpolate(0.5, normalized=True)
        assert s.corridor.contains(mid)
        assert s.corridor.contains(Point(mid.x - 30 - 20, mid.y)), "the parallel line's opening is corridor"
        assert not s.corridor.contains(Point(mid.x + 40, mid.y)), "40 m east is beyond the 400 kV corridor"
        assert s.reference.contains(Point(mid.x + 100, mid.y))
        assert not s.reference.contains(Point(mid.x + 40, mid.y)), "the guard band is neither"
        assert s.corridor.intersection(s.reference).area < 1e-6
        assert not s.reference.contains(Point(mid.x - 80, mid.y)), "within 60 m of the parallel line is guard"


def test_corridor_ends_flat_at_the_towers():
    towers = grid.match_towers(LINE, OSM, MTK)
    first = grid.build_spans(towers)[0]
    assert not first.corridor.contains(Point(400000, 6880000 - 5)), "no round cap past the tower"


def test_a_second_line_gets_its_own_ids_and_the_operators_opening_is_the_corridor():
    from shapely.geometry import box as rect

    towers = [grid.Tower(grid.tower_id(i, "HN"), i, str(i), 0.0, 300.0 * (i - 1), 300.0 * (i - 1), "mtk")
              for i in range(1, 4)]
    opening = rect(-20, -50, 20, 700)  # the operator's 40 m right-of-way
    spans = grid.build_spans(towers, code="HN", opening=opening, corridor_m=25.0)
    assert [s.span_id for s in spans] == ["S-HN-001", "S-HN-002"]
    assert spans[0].tower_a == "T-HN-001"
    assert abs(spans[0].corridor.area - 40 * 300) < 1.0  # the opening within the span's slab
    assert spans[0].corridor.intersection(spans[0].reference).area < 1.0
    assert grid.line_code("S-HN-001") == "HN" and grid.line_code("S-014") == ""


def test_a_line_with_only_its_end_towers_in_osm_takes_its_poles_from_mml():
    line = LineString([(0, 0), (0, 3000)])
    osm = [(0.0, 0.0, None), (0.0, 3000.0, None)]
    poles = [(3.0, 300.0 * i) for i in range(1, 10)] + [(30.0, 450.0)]  # nine on the line, one on a parallel line
    out = grid.towers_from_poles(line, osm, poles)
    assert len(out) == 11 and (30.0, 450.0, None) not in out
    many = [(0.0, 300.0 * i, None) for i in range(11)]
    assert grid.towers_from_poles(line, many, poles) == many  # OSM already has them
