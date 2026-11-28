"""Tests for the explainers: a claim explains a change only when it fits where and when the change was seen."""

from datetime import datetime, timezone

import pytest
from shapely.geometry import LineString, box

from ggengine import explainers
from ggengine.explainers import Explainer

UTC = timezone.utc
T0, T1 = datetime(2025, 6, 1, tzinfo=UTC), datetime(2026, 8, 31, tzinfo=UTC)  # the window the change was seen in
CHANGE = box(0, 0, 100, 40)  # 0.4 ha of changed pixels


def declaration(geom, arrived=datetime(2025, 3, 1, tzinfo=UTC), source="metsakeskus:forestusedeclaration.1",
                version="purpose-1 practice-5"):
    return Explainer(explainers.DECLARATION, source, geom, arrived, arrived.replace(year=arrived.year + 3), version)


def test_a_declaration_that_covers_the_change_explains_it():
    e = explainers.explain(CHANGE, T0, T1, [declaration(box(-50, -50, 150, 90))])
    assert e.explained and e.rejected == () and e.covered_share == 1.0
    assert e.explainer.source == "metsakeskus:forestusedeclaration.1"


def test_a_change_wider_than_declared_stays_unexplained_with_the_reason():
    half = declaration(box(-50, -50, 40, 90))  # the declared stand ends at x = 40; with 10 m tolerance, half the change
    e = explainers.explain(CHANGE, T0, T1, [half])
    assert not e.explained and e.rejected == ("wider_than_declared",)
    assert e.covered_share == pytest.approx(0.5) and e.explainer is half, "the event names the claim it rejected"


def test_the_positional_tolerance_is_ten_metres():
    just_short = declaration(box(-50, -50, 70, 90))  # 70 m declared + 10 m tolerance = 80% of the change
    assert explainers.explain(CHANGE, T0, T1, [just_short]).explained
    shorter = declaration(box(-50, -50, 65, 90))  # 75%
    assert not explainers.explain(CHANGE, T0, T1, [shorter]).explained


def test_two_declarations_together_can_explain_a_change():
    west = declaration(box(-50, -50, 45, 90), source="metsakeskus:forestusedeclaration.1")
    east = declaration(box(55, -50, 150, 90), source="metsakeskus:forestusedeclaration.2")
    e = explainers.explain(CHANGE, T0, T1, [west, east])
    assert e.explained and e.covered_share == 1.0
    assert e.explainer.source in ("metsakeskus:forestusedeclaration.1", "metsakeskus:forestusedeclaration.2")


def test_a_declaration_filed_after_the_change_was_seen_explains_nothing():
    late = declaration(box(-50, -50, 150, 90), arrived=datetime(2026, 10, 5, tzinfo=UTC))
    e = explainers.explain(CHANGE, T0, T1, [late])
    assert not e.explained and e.rejected == ("before_declaration",) and e.covered_share == 0.0
    assert e.explainer is late


def test_a_declaration_that_had_run_out_is_no_claim_at_all():
    old = declaration(box(-50, -50, 150, 90), arrived=datetime(2021, 5, 1, tzinfo=UTC))  # valid to 1.5.2024
    e = explainers.explain(CHANGE, T0, T1, [old])
    assert not e.explained and e.rejected == () and e.explainer is None


def test_a_declaration_elsewhere_or_no_declaration_leaves_the_change_unexplained_without_a_reason():
    far = declaration(box(500, 500, 600, 600))
    for candidates in ([far], []):
        e = explainers.explain(CHANGE, T0, T1, candidates)
        assert (e.explained, e.explainer, e.rejected) == (False, None, ())


BARE = box(0, 0, 60, 40)  # 60% of the change ended as bare ground


def test_bare_ground_where_a_felling_was_declared_is_another_kind_of_change():
    felling = declaration(box(-50, -50, 150, 90))  # purpose 1, practice 5: a felling
    e = explainers.explain(CHANGE, T0, T1, [felling], BARE)
    assert not e.explained and e.rejected == ("different_kind",) and e.explainer is felling
    assert e.covered_share == 0.0
    assert explainers.explain(CHANGE, T0, T1, [felling]).explained, "without the bare ground it explains"
    assert explainers.explain(CHANGE, T0, T1, [felling], box(0, 0, 40, 40)).explained, "40% bare is still a felling"


def test_a_declared_land_use_change_explains_bare_ground():
    land_use = declaration(box(-50, -50, 150, 90), version="purpose-5 practice-9")
    e = explainers.explain(CHANGE, T0, T1, [land_use], BARE)
    assert e.explained and e.rejected == ()


def test_the_kind_is_judged_on_what_each_explainer_covers():
    # The western declaration covers only bare ground; the eastern one only the green part.
    west = declaration(box(-50, -50, 50, 90), source="metsakeskus:forestusedeclaration.1")
    east = declaration(box(70, -50, 150, 90), source="metsakeskus:forestusedeclaration.2")
    e = explainers.explain(CHANGE, T0, T1, [west, east], BARE)
    assert not e.explained and e.rejected == ("wider_than_declared", "different_kind")
    assert e.covered_share == pytest.approx(0.4), "only the east one holds: x 60 to 100 with the tolerance"
    assert e.explainer is west, "the event names the claim that covers most, held or not"


def test_the_work_lists_clearing_does_not_explain_earthworks_either():
    spans = [("S-002", box(-40, -100, 160, 140))]
    rows = explainers.worklist(spans, LineString([(50, -500), (50, 500)]), 60.0, "S-001", "S-009", T0, T1)
    assert explainers.explain(CHANGE, T0, T1, rows).explained
    e = explainers.explain(CHANGE, T0, T1, rows, BARE)
    assert not e.explained and e.rejected == ("different_kind",)


def test_the_same_claims_give_the_same_verdict_in_any_order():
    a = declaration(box(-50, -50, 30, 90), source="metsakeskus:forestusedeclaration.1")
    b = declaration(box(20, -50, 60, 90), source="metsakeskus:forestusedeclaration.2")
    assert explainers.explain(CHANGE, T0, T1, [a, b]) == explainers.explain(CHANGE, T0, T1, [b, a])


def feature(fid, arrived, purpose=1, practice=5, geometry=None):
    return {"id": f"forestusedeclaration.{fid}",
            "geometry": geometry or {"type": "Polygon", "coordinates": [[[0, 0], [100, 0], [100, 50], [0, 50], [0, 0]]]},
            "properties": {"DECLARATIONARRIVALDATE": arrived, "CUTTINGPURPOSE": purpose,
                           "CUTTINGREALIZATIONPRACTICE": practice}}


def test_declarations_are_valid_three_years_and_keep_the_registers_codes():
    feats = [feature(1, "2024-02-29T10:00:00+02:00", purpose=5), feature(2, "2021-04-11T16:08:23+03:00"),
             feature(3, "2026-10-01T09:00:00+03:00"), feature(4, None)]
    got = explainers.declarations(feats, valid_at=T0)
    assert [e.source for e in got] == ["metsakeskus:forestusedeclaration.1", "metsakeskus:forestusedeclaration.3"]
    first = got[0]
    assert first.kind == "forest_use_declaration" and first.version == "purpose-5 practice-5" and first.own_project
    assert (first.valid_to.year, first.valid_to.month, first.valid_to.day) == (2027, 2, 28)
    assert not got[1].own_project and got[1].geom.area == 5000


def test_the_simulated_work_list_is_the_parallel_lines_strip_inside_the_sections_corridors():
    spans = [(f"S-{i:03d}", box(-40, (i - 1) * 300, 60, i * 300)) for i in range(1, 6)]  # corridors 100 m wide
    parallel = LineString([(30, -100), (30, 2000)])  # the 110 kV line, 30 m east of the main line
    rows = explainers.worklist(spans, parallel, 25.0, "S-002", "S-004", T0, T1)
    assert [e.source for e in rows] == ["simulated:worklist:S-002", "simulated:worklist:S-003", "simulated:worklist:S-004"]
    assert all(e.simulated and e.kind == "operator_worklist" for e in rows)
    assert rows[0].geom.area == pytest.approx(50 * 300), "25 m on each side of the parallel line, inside the corridor"
    # A change in the 400 kV opening, west of the strip, is not what the work list declares.
    in_strip, outside = box(10, 320, 50, 380), box(-40, 320, -10, 380)
    assert explainers.explain(in_strip, T0, T1, rows).explained
    assert not explainers.explain(outside, T0, T1, rows).explained


def test_the_explained_area_counts_only_claims_that_hold():
    half = declaration(box(-50, -50, 40, 90))
    late = declaration(box(-50, -50, 150, 90), arrived=datetime(2026, 10, 5, tzinfo=UTC), source="metsakeskus:x.2")
    assert explainers.area_explained([(CHANGE, T0, T1)], [half, late]) == pytest.approx(2000)
    assert explainers.area_explained([(CHANGE, T0, T1)], []) == 0.0
    felling = declaration(box(-50, -50, 150, 90), source="metsakeskus:x.3")
    assert explainers.area_explained([(CHANGE, T0, T1)], [felling]) == pytest.approx(4000)
    assert explainers.area_explained([(CHANGE, T0, T1, BARE)], [felling]) == 0.0, "another kind explains no area"


def test_a_field_parcel_explains_farming_even_when_the_ground_ends_bare():
    from datetime import datetime, timezone

    from shapely.geometry import box

    from ggengine import explainers as ex

    feats = [{"type": "Feature", "geometry": {"type": "Polygon", "coordinates": [[[0, 0], [100, 0], [100, 100], [0, 100], [0, 0]]]},
              "properties": {"TUNNUS": 7, "VUOSI": 2025, "KASVIKOODI": "1400", "KASVIKOODI_SELITE_FI": "Kaura"}}]
    parcel = ex.field_parcels(feats)[0]
    assert parcel.kind == ex.FIELD_PARCEL and parcel.source == "ruokavirasto:2025:7"
    assert parcel.valid_to.year == 2026 and parcel.declares_bare_ground
    change = box(10, 10, 60, 60)
    seen = datetime(2026, 8, 20, tzinfo=timezone.utc)
    told = ex.explain(change, seen, seen, [parcel], bare=change)  # a ploughed field ends bare: still farming
    assert told.explained and told.explainer is parcel


def test_an_older_parcel_layer_without_its_id_is_named_by_its_base_parcel():
    from ggengine import explainers as ex

    feats = [{"type": "Feature", "geometry": {"type": "Polygon", "coordinates": [[[0, 0], [10, 0], [10, 10], [0, 10], [0, 0]]]},
              "properties": {"VUOSI": 2022, "PERUSLOHKOTUNNUS": "8580109233", "LOHKONUMERO": 2, "KASVIKOODI": "1400"}}]
    assert ex.field_parcels(feats)[0].source == "ruokavirasto:2022:8580109233-2"


def test_permits_stand_for_their_site_and_their_time():
    from datetime import datetime, timezone

    from ggengine import explainers as ex

    b = ex.building_permits([{"type": "Feature", "geometry": {"type": "Point", "coordinates": [24.9, 60.6]},
                              "properties": {"rakennusavain": "k1", "pysyva_lupatunnus": "L1", "paatospaivamaara": "2025-01-27Z",
                                             "valmistumispaivamaara": "2024-02-29Z", "toimenpiteen_laji": "Uusi rakennus",
                                             "paaasiallinen_kayttotarkoitus": "Teollisuus", "toimenpiteen_tila": "Valmistunut"}}])[0]
    assert b.kind == ex.BUILDING_PERMIT and b.declares_bare_ground
    assert abs(b.geom.area - 3.14159 * ex.BUILDING_SITE_M ** 2) < 200
    assert b.valid_to.date().isoformat() == "2025-02-28"  # a year after a leap-day completion
    e = ex.extraction_permits([{"type": "Feature", "geometry": {"type": "Point", "coordinates": [386475, 6709760]},
                                "properties": {"lupa_id": 39333, "lupatunnus": "2115", "tilanimet": "Keskitalo",
                                               "luvanalkamispvm": "2020-09-08T00:00:00Z", "luvanpaattymispvm": "2030-10-21T00:00:00Z"}}])[0]
    assert e.kind == ex.SOIL_EXTRACTION and e.valid_to.year == 2030 and e.source == "syke:maa-aines:39333"
    ended = ex.extraction_permits([{"type": "Feature", "geometry": {"type": "Point", "coordinates": [0, 0]},
                                    "properties": {"lupa_id": 1, "luvanalkamispvm": "2004-04-27T00:00:00Z",
                                                   "luvanpaattymispvm": "2014-04-27T00:00:00Z"}}])[0]
    from shapely.geometry import box
    seen = datetime(2026, 5, 1, tzinfo=timezone.utc)
    assert not ex.explain(box(-10, -10, 10, 10), seen, seen, [ended]).explained  # an ended permit explains nothing
