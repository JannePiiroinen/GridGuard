"""Tests for the per-overpass radar (overpass.py, decision T40)."""

from datetime import datetime, timedelta, timezone

import numpy as np

from ggengine import overpass as op
from ggengine import overpass_fetch as of


def utc(*a):
    return datetime(*a, tzinfo=timezone.utc)


def test_ground_state_uses_the_days_before_a_morning_pass():
    w = {"2026-01-08": (-5.0, 0.3), "2026-01-09": (-2.0, 0.3), "2026-01-10": (-1.0, 0.3), "2026-01-11": (3.0, 0.3)}
    assert op.ground_state(utc(2026, 1, 11, 4, 45), w) == "frozen"  # judged by 8.-10.1.
    assert op.ground_state(utc(2026, 1, 11, 15, 50), w) == "wet_snow"  # 11.1. thawed with snow on the ground
    assert op.ground_state(utc(2026, 1, 12, 15, 50), w) is None  # a missing day is unknown, never a guess
    summer = {f"2026-07-{d:02d}": (20.0, 0.0) for d in range(1, 5)}
    assert op.ground_state(utc(2026, 7, 4, 15, 50), summer) == "thawed"


def test_box_filter_averages_in_linear_power_and_keeps_missing_pixels_missing():
    a = np.full((1, 5, 5), -10.0)
    a[0, 2, 2] = 0.0  # ten times the power of its neighbours
    a[0, 0, 0] = np.nan
    out = op.box_filter_db(a, 3)
    assert np.isnan(out[0, 0, 0])
    expected = 10 * np.log10((8 * 0.1 + 1.0) / 9)
    assert abs(out[0, 2, 2] - expected) < 1e-6


def test_the_reference_removes_what_moves_the_whole_class():
    v = np.array([[1.0, 1.0, 5.0], [3.0, 3.0, 9.0]])  # pass 2: everything 2 dB brighter in class 0
    out = op.subtract_reference(v, np.array([0, 0, 1]))
    assert np.allclose(out[:, :2], 0.0)
    assert np.allclose(out[:, 2], 0.0)  # class 1 has its own reference


def test_a_normal_needs_enough_passes_in_the_state():
    rng = np.random.default_rng(1)
    res = rng.normal(0, 1, size=(20, 3))
    states = np.array(["thawed"] * 14 + ["frozen"] * 4 + ["wet_snow"] * 2)
    base = np.ones(20, dtype=bool)
    n = op.normals(res, states, base)
    assert np.isfinite(n["thawed"][0]).all()
    assert np.isnan(n["frozen"][0]).all() and np.isnan(n["wet_snow"][1]).all()


def test_standardise_against_the_pass_state():
    res = np.array([[2.0], [2.0]])
    states = np.array(["thawed", "frozen"])
    norm = {"thawed": (np.array([0.0]), np.array([1.0])), "frozen": (np.array([2.0]), np.array([0.5])),
            "wet_snow": (np.array([np.nan]), np.array([np.nan]))}
    z = op.standardise(res, states, norm)
    assert z[0, 0] == 2.0 and z[1, 0] == 0.0


def test_span_mean_needs_half_its_pixels():
    z = np.array([[1.0, np.nan, np.nan, 3.0], [1.0, 1.0, np.nan, 3.0]])
    span_of = np.array([0, 0, 0, 1])
    m = op.span_means(z, span_of, 2)
    assert np.isnan(m[0, 0]) and m[1, 0] == 1.0  # one of three valid on pass 1 is too few
    assert m[0, 1] == 3.0


def test_cusum_accumulates_a_shift_and_forgets_noise():
    v = np.array([[0.2], [-0.3], [1.5], [1.5], [1.5], [np.nan], [1.5]])
    up, lo = op.cusum(v, drift=0.5)
    assert up[1, 0] == 0.0
    assert np.isclose(up[4, 0], 3.0)
    assert np.isclose(up[5, 0], 3.0)  # a pass that could not compare leaves the evidence as it was
    assert np.isclose(up[6, 0], 4.0)
    assert lo.max() < 0.5


def test_cusum_rarely_alarms_on_pure_noise():
    rng = np.random.default_rng(7)
    v = rng.normal(0, 1, size=(150, 2000))  # about three years of one orbit, 2000 quiet spans
    up, lo = op.cusum(v, drift=0.5)
    share = ((np.maximum(up, lo) >= op.THRESHOLD).any(axis=0)).mean()
    assert share < 0.2


def test_orbit_evidence_reports_the_direction():
    times = [utc(2026, 1, 1) + timedelta(days=12 * i) for i in range(6)]
    z = {"VH": np.array([[0.0], [0.0], [-3.0], [-3.0], [-3.0], [-3.0]]), "VV": np.zeros((6, 1))}
    ev = op.orbit_evidence(160, times, z, np.array([False, True, True, True, True, True]), threshold=6.0)
    assert len(ev.times) == 5
    assert ev.sign[-1, 0] == -1
    assert ev.level[-1, 0] >= 1.0 and ev.level[1, 0] < 1.0


def evidence(orbit, days, levels):
    return op.OrbitEvidence(orbit, [utc(2026, 3, d) for d in days], np.array(levels, dtype=float)[:, None],
                            np.ones((len(days), 1), dtype=int), np.ones((len(days), 1), dtype=bool))


def test_one_orbit_alone_cannot_raise_a_span():
    out = op.combine([evidence(160, [1, 13], [0.5, 1.2]), evidence(51, [2, 14], [0.1, 0.2])], 1)
    assert not out[0].alarm and out[0].ever_alarm_at is None
    assert out[0].last_pass_at == utc(2026, 3, 14)


def test_two_orbits_agree_and_the_event_counts_its_passes():
    a = evidence(160, [1, 13, 25], [0.5, 1.2, 1.5])
    b = evidence(51, [2, 14, 26], [0.3, 1.1, 1.3])
    out = op.combine([a, b], 1)[0]
    assert out.alarm and out.first_seen_at == utc(2026, 3, 14)
    assert out.passes_agreeing == 3  # 14., 25. and 26.
    assert sorted(out.orbits_in_alarm) == [51, 160]


def test_an_alarm_that_fades_resets():
    a = evidence(160, [1, 13, 25], [1.2, 1.3, 0.4])
    b = evidence(51, [2, 14, 26], [1.1, 1.1, 1.1])
    out = op.combine([a, b], 1)[0]
    assert not out.alarm and out.first_seen_at is None and out.passes_agreeing == 0
    assert out.ever_alarm_at == utc(2026, 3, 2)


def test_catalogue_slices_collapse_and_same_day_same_direction_is_dropped():
    def product(start, orbit, direction):
        return {"ContentDate": {"Start": start}, "Attributes": [
            {"Name": "relativeOrbitNumber", "Value": orbit}, {"Name": "orbitDirection", "Value": direction},
            {"Name": "platformSerialIdentifier", "Value": "C"}]}

    rows = [product("2026-11-25T15:56:10.000Z", 160, "ASCENDING"), product("2026-11-25T15:56:35.000Z", 160, "ASCENDING"),
            product("2026-11-25T04:40:00.000Z", 153, "DESCENDING"), product("2026-11-25T04:49:00.000Z", 51, "DESCENDING"),
            product("2026-11-26T15:48:00.000Z", 87, "ASCENDING")]
    passes = of.parse_catalogue(rows)
    assert len(passes) == 4
    keep, drop = of.unambiguous(passes)
    assert [q.orbit for q in keep] == [160, 87]
    assert sorted(q.orbit for q in drop) == [51, 153]


def test_decode_db():
    out = of.decode_db(np.array([0, 40000, 33000], dtype=np.uint16))
    assert np.isnan(out[0]) and np.isclose(out[1], -10.0) and np.isclose(out[2], -17.0)


def test_the_trail_and_the_current_run():
    a = evidence(160, [1, 13, 25], [0.5, 1.2, 1.5])
    b = evidence(51, [2, 14, 26], [0.3, 1.1, 1.3])
    trail = []
    op.combine([a, b], 1, trail=trail)
    assert [int(c[0]) for _, _, _, c in trail] == [0, 0, 1, 2, 2, 2]
    first, n = op.current_run([(t, int(c[0])) for t, _, ok, c in trail if ok[0]])
    assert first == utc(2026, 3, 14) and n == 3
    assert op.current_run([(utc(2026, 1, 1), 2), (utc(2026, 1, 2), 1)]) == (None, 0)


def test_a_thawed_pass_is_judged_by_its_own_season():
    times = [utc(2023 + y, m, 10) for y in range(3) for m in (5, 6, 7, 9, 10, 11)]
    states = np.array(["thawed"] * len(times))
    # the span is 1 dB darker every October and November (leaves off), equal in summer
    res = np.array([[-1.0 if t.month in (10, 11) else 0.0] for t in times]) + 0.01 * np.arange(len(times))[:, None]
    base = np.ones(len(times), dtype=bool)
    norm = op.seasonal_normals(res, times, states, base, floor=0.1, min_n=3)
    keys = op.pass_keys(times, states)
    z = op.standardise(res, keys, norm)
    october = [i for i, t in enumerate(times) if t.month == 10]
    assert np.all(np.abs(z[october]) < 2.0)  # a recurring October is normal for October
    assert set(keys) == {"thawed-05", "thawed-06", "thawed-07", "thawed-09", "thawed-10", "thawed-11"}


def test_prewhitening_keeps_a_lasting_step_and_removes_the_echo():
    v = np.array([[0.0], [0.0], [3.0], [3.0], [3.0]])
    out = op.prewhiten(v, np.array([0, 1, 1, 1, 1]), {1: 0.5})
    assert np.isclose(out[2, 0], 3.0 / np.sqrt(0.75))
    assert np.isclose(out[3, 0], 1.5 / np.sqrt(0.75))  # what the previous pass did not already say
    assert op.lag1(np.array([[1.0, -1.0]] * 40), np.ones(40, dtype=bool)) == 0.95


def test_year_ago_shows_what_is_new_since_the_same_season():
    times = [utc(2024, 10, 1) + timedelta(days=12 * i) for i in range(70)]
    states = np.array(["thawed"] * 70)
    # slow growth of 0.5 dB a year, and a clearing that drops 2 dB from pass 45 on
    v = np.array([[0.5 * i * 12 / 365 - (2.0 if i >= 45 else 0.0)] for i in range(70)])
    d = op.year_ago(v, times, states)
    assert np.isnan(d[0, 0])  # no year earlier
    assert abs(d[40, 0] - 0.5) < 0.1  # one year of growth only
    assert d[50, 0] < -1.3  # the clearing is new
    frozen = np.array(["frozen"] * 35 + ["thawed"] * 35)
    assert np.isnan(op.year_ago(v, times, frozen)[35, 0])  # a thawed pass is not judged against a frozen year
