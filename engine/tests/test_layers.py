"""Tests for the Sentinel-2 change rule, the patch filter, the per-span measure and the grid snapping."""

import numpy as np
from rasterio.transform import from_origin
from shapely.geometry import box

from ggengine import layers, sentinel


def bands(ndmi, ndvi=0.8, n=10, shape=(1, 1)):
    full = lambda v: np.full(shape, v, dtype="float32")  # noqa: E731
    return np.stack([full(ndmi), full(ndvi), full(n)])


def test_the_harvest_rule():
    changed, valid, delta = layers.changed_pixels(bands(0.45), bands(0.30))
    assert changed.all() and valid.all() and np.isclose(delta, -0.15).all()


def test_a_small_drop_is_not_change():
    changed, _, _ = layers.changed_pixels(bands(0.45), bands(0.36))
    assert not changed.any()


def test_ending_wet_is_not_change():
    changed, _, _ = layers.changed_pixels(bands(0.60), bands(0.40))  # dropped 0.2 but still above 0.35
    assert not changed.any()


def test_water_before_is_not_change():
    changed, _, _ = layers.changed_pixels(bands(0.45, ndvi=0.1), bands(0.20))
    assert not changed.any()


def test_too_few_clear_observations_is_invalid():
    changed, valid, _ = layers.changed_pixels(bands(0.45, n=2), bands(0.20))
    assert not valid.any() and not changed.any()


def test_patches_smaller_than_three_pixels_are_dropped():
    changed = np.zeros((5, 5), dtype=bool)
    changed[0, 0] = changed[0, 1] = True  # two pixels
    changed[3, 3] = changed[4, 4] = changed[4, 3] = True  # three, diagonal counts
    kept = layers.drop_small_patches(changed, np.ones_like(changed))
    assert not kept[0, 0] and kept[3, 3] and kept.sum() == 3


def test_span_change_area_residual_and_unchecked():
    # 10 x 10 pixels of 20 m; the corridor is the middle two columns, the reference the outer two.
    tf = from_origin(0, 200, 20, 20)
    zones = layers.SpanZones("S-001", box(80, 0, 120, 200), box(0, 0, 40, 200).union(box(160, 0, 200, 200)),
                             box(0, 0, 200, 200))
    before = bands(0.45, shape=(10, 10))
    after = bands(0.45, shape=(10, 10))
    after[0, 0:4, 4:6] = 0.25  # an 8-pixel clearing in the corridor
    after[0, :, 0:2] -= 0.05  # the reference strip dries a little everywhere
    after[0, :, 8:10] -= 0.05
    res = layers.span_change(zones, before, after, tf)
    assert res.checked and res.changed_m2 == 8 * 400
    assert np.isclose(res.residual, 0.0 - (-0.05))  # corridor median unchanged, reference -0.05
    assert res.geom_3067 is not None and not res.geom_3067.is_empty

    cloudy = bands(0.45, n=1, shape=(10, 10))
    res = layers.span_change(zones, cloudy, after, tf)
    assert not res.checked and res.changed_m2 is None and res.residual is None


def test_the_changed_pixels_that_ended_bare_are_told_apart():
    # The same 8-pixel clearing; three of its pixels have almost no vegetation the summer after.
    tf = from_origin(0, 200, 20, 20)
    zones = layers.SpanZones("S-001", box(80, 0, 120, 200), box(0, 0, 40, 200).union(box(160, 0, 200, 200)),
                             box(0, 0, 200, 200))
    before = bands(0.45, shape=(10, 10))
    after = bands(0.45, shape=(10, 10))
    after[0, 0:4, 4:6] = 0.25
    after[1, 0:4, 4:6] = 0.55  # a felling: slash and ground vegetation stay green
    after[1, 0:3, 4] = 0.12  # bare soil
    after[1, 8, 8] = 0.05  # bare, but not a changed pixel: not counted
    res = layers.span_change(zones, before, after, tf)
    assert res.changed_m2 == 8 * 400 and res.bare_m2 == 3 * 400
    assert np.isclose(res.bare_geom_3067.area, 3 * 400, rtol=0.01)
    assert res.geom_3067.buffer(1).contains(res.bare_geom_3067), "bare ground is a part of the change"
    green = bands(0.45, shape=(10, 10))
    green[0, 0:4, 4:6] = 0.25
    none = layers.span_change(zones, before, green, tf)
    assert none.bare_m2 == 0.0 and none.bare_geom_3067 is None


def test_box_snaps_outward_to_the_20_m_grid():
    b = sentinel.Box.snapped(401, 6880019, 459, 6880041)
    assert (b.minx, b.miny, b.maxx, b.maxy) == (400, 6880000, 460, 6880060)
    assert (b.width, b.height) == (3, 3)
