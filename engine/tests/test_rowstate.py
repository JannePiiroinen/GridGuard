"""Tests for the state of the right-of-way (rowstate.py, P-17)."""

import numpy as np

from ggengine import rowstate as rs


def test_bare_ground_in_the_opening_is_raised_and_a_field_is_not():
    ndvi = np.full((4, 5), 0.7)
    ndvi[0:2, 0:2] = 0.1  # a pit: four bare pixels
    ndvi[3, 3:5] = 0.05  # a ploughed field: bare by design
    count = np.full((4, 5), 6)
    corridor = np.ones((4, 5), dtype=bool)
    fields = np.zeros((4, 5), dtype=bool)
    fields[3, 3:5] = True
    st = rs.row_state("S-HN-103", ndvi, count, corridor, fields)
    assert st.clear_px == 20 and st.bare_px == 4 and st.raised
    assert np.isclose(st.share, 0.2)


def test_too_little_or_too_cloudy_is_not_raised():
    ndvi = np.full((4, 5), 0.7)
    ndvi[0, 0:2] = 0.1  # two bare pixels only
    count = np.full((4, 5), 6)
    st = rs.row_state("S-1", ndvi, count, np.ones((4, 5), bool), np.zeros((4, 5), bool))
    assert not st.raised
    cloudy = rs.row_state("S-2", ndvi, np.zeros((4, 5), int), np.ones((4, 5), bool), np.zeros((4, 5), bool))
    assert cloudy.clear_px == 0 and not cloudy.raised


def test_rarity_ranks_against_the_lines_spans():
    assert rs.rarity([0.0, 0.0, 0.05, 0.2], 0.2) == 0.25
    assert rs.rarity([], 0.2) == 1.0


def test_metal_in_the_opening_is_counted_against_the_lines_own_level():
    vv = np.full((3, 4), -12.0)
    vv[0, 0:3] = -4.0  # three pixels 8 dB above the line: a machine or scrap
    vv[2, 3] = -7.0  # 5 dB above: not enough
    corridor = np.ones((3, 4), dtype=bool)
    assert rs.bright_pixels(vv, corridor, -12.0) == 3
    assert rs.bright_raised([12, 9]) == (10.5, True)
    assert rs.bright_raised([3, 4]) == (3.5, False)
    assert rs.bright_raised([]) == (0.0, False)


def test_a_flash_of_speckle_is_not_metal_but_a_container_that_stays_is():
    n = 6
    vv = np.full((n, 2, 3), -12.0)
    vv[2, 0, 0] = 0.0  # one bright pass: speckle
    vv[2:, 1, 2] = -2.0  # a container from pass 2 on
    corridor = np.ones((2, 3), dtype=bool)
    ref = np.full(n, -12.0)
    bright = rs.bright_stack(vv, corridor, ref)
    metal = rs.persistent(bright, np.isfinite(vv))
    assert not metal[:, 0, 0].any()
    assert list(metal[:, 1, 2]) == [False, False, False, False, True, True]  # bright on 3 of the latest 4


def test_growth_against_the_accepted_state():
    assert rs.orbit_growth([5, 6, 9, 10], accepted=6.0) == [False, False, True, True]
    w = rs.Watch("S-HN-068", 20.0, 26.0, 2, None, 4)
    assert w.raised and not rs.Watch("S", 20.0, 26.0, 1, None, 4).raised
