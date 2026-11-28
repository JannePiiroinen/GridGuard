"""Tests for the Sentinel-2 layer per clear scene (scenes.py, decision T40)."""

from datetime import date, timedelta

import numpy as np

from ggengine import scenes as sc


def season_days(years, step=10):
    out = []
    for y in years:
        d = date(y, 5, 3)
        while d <= date(y, 10, 28):
            out.append(d)
            d += timedelta(days=step)
    return out


def test_half_months_cover_the_season_only():
    assert sc.half_month(date(2026, 5, 1)) == 0
    assert sc.half_month(date(2026, 5, 16)) == 1
    assert sc.half_month(date(2026, 10, 31)) == 11
    assert sc.half_month(date(2026, 11, 2)) is None and sc.half_month(date(2026, 4, 30)) is None


def test_the_normal_comes_from_earlier_summers_only_and_needs_four():
    years = list(range(2019, 2027))
    days = season_days(years)
    stack = np.array([[[0.40 if d.year < 2026 else 0.10]] for d in days], dtype=np.float32)
    med = sc.bin_medians(stack, days, years)
    norm = sc.own_normals(med, years)
    assert np.isnan(norm[years.index(2022)]).all()  # only three earlier summers
    assert np.allclose(norm[years.index(2023)][np.isfinite(norm[years.index(2023)])], 0.40)
    assert np.allclose(norm[years.index(2026)][np.isfinite(norm[years.index(2026)])], 0.40)  # 2026 never in its own normal
    dev = sc.deviations(stack, days, norm, years)
    late = [i for i, d in enumerate(days) if d.year == 2026 and d.month == 7]
    assert np.allclose(dev[late], -0.30)


def test_the_days_own_level_cancels_a_dry_summer():
    # two tiles, one class: every pixel 0.1 drier on a day is the day's level, not a change
    a = np.full((2, 2, 2), -0.1)
    b = np.full((2, 1, 3), -0.1)
    b[1, 0, 0] = -0.4  # one pixel really drops on day 2
    classes_a = np.zeros((2, 2), dtype=int)
    classes_b = np.zeros((1, 3), dtype=int)
    levels = sc.day_levels([a, b], [classes_a, classes_b], 1)
    assert np.allclose(levels[:, 0], -0.1)
    out = sc.subtract_levels(b, classes_b, levels)
    assert np.isclose(out[1, 0, 0], -0.3) and np.isclose(out[0, 0, 1], 0.0)


def test_spread_leaves_out_the_judged_summer():
    days = season_days([2023, 2024])
    dev = np.array([[[0.02 if i % 2 else -0.02]] for i in range(len(days))], dtype=np.float32)
    for i, d in enumerate(days):
        if d.year == 2024:
            dev[i] = -0.5
    s = sc.spreads(dev, days, judged=2024)
    assert np.isclose(s[0, 0], max(1.4826 * 0.02, sc.MIN_SPREAD), atol=1e-3)


def test_a_change_must_repeat_on_two_clear_days_and_clouds_do_not_break_it():
    n = 6
    dev = np.zeros((n, 1, 3), dtype=np.float32)
    spread = np.full((1, 3), 0.03)
    dev[2, 0, 0] = dev[4, 0, 0] = -0.2  # pixel 0: low on day 2, cloud on day 3, low on day 4
    dev[3, 0, 0] = np.nan
    dev[1, 0, 1] = -0.2  # pixel 1: one bad day only
    dev[3:, 0, 2] = -0.05  # pixel 2: too small in absolute terms
    first = sc.first_change(dev, spread, list(range(n)))
    assert first[0, 0] == 2 and first[0, 1] == -1 and first[0, 2] == -1


def test_a_part_needs_a_patch_and_says_since_when():
    first = np.full((5, 5), -1)
    first[1, 1], first[1, 2], first[2, 1] = 7, 5, 9  # a patch of three
    first[4, 4] = 3  # a lone pixel
    zone = np.ones((5, 5), dtype=bool)
    part = np.zeros((5, 5), dtype=bool)
    part[:, :2] = True
    clear = np.array([True] * 10)
    out = sc.part_change(first, part, zone, clear, list(range(10)))
    assert out.changed_px.sum() == 2  # the patch's pixels inside the part
    assert out.first_seen_idx == 7 and out.last_clear_idx == 9
    none = sc.part_change(first, part, zone, clear, [0, 1, 2])
    assert none.changed_px.sum() == 0 and none.first_seen_idx is None


def test_a_lasting_drop_is_a_change_and_a_shadow_is_not():
    n = 8
    dev = np.zeros((n, 1, 3), dtype=np.float32)
    spread = np.full((1, 3), 0.03)
    dev[3:, 0, 0] = -0.2  # pixel 0: felled on day 3, stays low
    dev[2:4, 0, 1] = -0.2  # pixel 1: two low days, then back (a shadow over two passes)
    dev[6:, 0, 2] = -0.2  # pixel 2: low on the last two days only: not yet confirmed by two after
    dev[4, 0, 0] = np.nan  # a cloud does not break the felled pixel
    first = sc.lasting_change(dev, spread, list(range(n)))
    assert first[0, 0] == 3 and first[0, 1] == -1 and first[0, 2] == -1
