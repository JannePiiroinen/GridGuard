"""Tests for the control room's views (P-15): the PNG, the colouring, the rings, the stretch, the pasting of cached
tiles, the choice of orbit, passes and scene, and the orthophoto request; synthetic arrays, no network."""

import json
import struct
import zlib
from datetime import date

import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin
from shapely.geometry import box as shapely_box

from ggengine import sentinel, views


def decode_png(png: bytes) -> np.ndarray:
    """A PNG written by views.encode_png back to its array (filter type 0 only)."""
    assert png.startswith(sentinel.PNG_SIGNATURE)
    pos, idat, header = 8, b"", None
    while pos < len(png):
        n = struct.unpack(">I", png[pos:pos + 4])[0]
        tag, data = png[pos + 4:pos + 8], png[pos + 8:pos + 8 + n]
        assert struct.unpack(">I", png[pos + 8 + n:pos + 12 + n])[0] == zlib.crc32(tag + data)
        if tag == b"IHDR":
            header = struct.unpack(">IIBBBBB", data)
        elif tag == b"IDAT":
            idat += data
        pos += 12 + n
    w, h, depth, colour_type = header[:4]
    assert depth == 8
    c = 4 if colour_type == 6 else 3
    raw = np.frombuffer(zlib.decompress(idat), dtype=np.uint8).reshape(h, 1 + w * c)
    assert (raw[:, 0] == 0).all()
    return raw[:, 1:].reshape(h, w, c)


def test_the_png_round_trips_and_its_header_gives_the_size():
    rng = np.random.default_rng(1)
    a = rng.integers(0, 256, size=(7, 5, 4), dtype=np.uint8)
    png = views.encode_png(a)
    assert sentinel.png_size(png) == (5, 7)
    assert np.array_equal(decode_png(png), a)
    assert views.encode_png(a) == png, "the same array gives the same bytes"
    rgb = a[..., :3]
    assert np.array_equal(decode_png(views.encode_png(rgb)), rgb)
    with pytest.raises(ValueError):
        views.encode_png(np.zeros((4, 4), dtype=np.uint8))


def test_the_drop_is_grey_until_it_shows_then_turns_from_yellow_to_red():
    drop = np.array([[np.nan, -0.1, 0.0, 0.039, views.DROP_SHOWN, 0.17, views.DROP_FULL, 0.9]])
    rgb = views.drop_colours(drop)[0]
    for k in range(4):
        assert tuple(rgb[k]) == views.GREY
    assert tuple(rgb[4]) == tuple(views.RAMP[0].astype(int)), "the smallest shown drop is pale yellow"
    assert tuple(rgb[6]) == tuple(views.RAMP[-1].astype(int)) == tuple(rgb[7]), "the ramp ends dark red"
    lightness = rgb[4:7].astype(int).sum(axis=1)
    assert lightness[0] > lightness[1] > lightness[2], "a larger drop is a stronger colour"


def test_the_ring_is_inside_or_outside_the_mask_and_not_along_the_image_border():
    m = np.zeros((10, 10), dtype=bool)
    m[3:7, 3:7] = True
    inner = views.ring(m, width=1)
    assert inner[3, 3] and inner[3, 5] and not inner[4, 4] and not inner[2, 2]
    outer = views.ring(m, width=1, outside=True)
    assert outer[2, 2] and outer[2, 5] and not outer[3, 3] and not outer[0, 0]
    full = np.ones((5, 5), dtype=bool)
    assert not views.ring(full).any(), "a mask that fills the image has no edge inside it"
    assert not views.ring(np.zeros((5, 5), dtype=bool), outside=True).any()


def test_the_change_view_rings_the_changed_pixels_and_draws_the_corridor():
    h, w, s = 6, 6, 4
    delta = np.full((h, w), 0.01)
    delta[2:4, 2:4] = -0.25
    valid = np.ones((h, w), dtype=bool)
    valid[0, 0] = False
    changed = np.zeros((h, w), dtype=bool)
    changed[2:4, 2:4] = True
    corridor = np.zeros((h * s, w * s), dtype=bool)
    corridor[:, 0:6] = True  # a corridor along the left edge, on the display grid
    img = views.render_change(delta, valid, changed, corridor, scale=s)
    assert img.shape == (h * s, w * s, 4)
    assert img[0, 0, 3] == 0, "a pixel the summers could not judge is transparent"
    assert tuple(img[22, 22, :3]) == views.GREY, "an unchanged pixel is grey"
    centre = img[2 * s + 3, 2 * s + 3]
    assert centre[3] == 255 and centre[0] > 200 and centre[2] < 100, "the changed pixel keeps its red inside"
    assert tuple(img[2 * s - 1, 2 * s + 2, :3]) == views.CHANGED_RGB, "the ring sits just outside the change"
    assert tuple(img[12, 5, :3]) == views.CORRIDOR_RGB and tuple(img[12, 3, :3]) != views.CORRIDOR_RGB
    assert tuple(img[12, 0, :3]) != views.CORRIDOR_RGB, "the image border is not the corridor's edge"


def test_the_radar_grey_has_a_fixed_stretch():
    lo, hi = views.VH_DB_RANGE
    img = views.grey_db(np.array([[lo - 5, lo, (lo + hi) / 2, hi, hi + 5, np.nan]]))
    assert list(img[0, :, 0]) == [0, 0, 128, 255, 255, 0]
    assert list(img[0, :, 3]) == [255] * 5 + [0]
    assert (img[..., 0] == img[..., 1]).all() and (img[..., 1] == img[..., 2]).all()


def test_a_tile_is_pasted_at_its_offset_and_only_where_nothing_is_yet():
    dst = np.full((2, 4, 5), np.nan)
    covered = np.zeros((4, 5), dtype=bool)
    src = np.arange(2 * 3 * 3, dtype=float).reshape(2, 3, 3)
    views.paste(dst, covered, src, -1, 3)  # one row above the box, two columns past its right edge
    assert covered[:2, 3:].all() and covered.sum() == 4
    assert dst[0, 0, 3] == src[0, 1, 0] and dst[1, 1, 4] == src[1, 2, 1]
    views.paste(dst, covered, np.zeros((2, 4, 5)), 0, 0)
    assert dst[0, 0, 3] == src[0, 1, 0], "a pixel already covered keeps its first value"
    assert covered.all() and dst[0, 3, 0] == 0
    views.paste(dst, covered, src, 10, 10)  # nowhere near: nothing happens
    b = sentinel.Box(1000, 2000, 1100, 2100)
    assert views.offset(b, 1060, 2120, 20.0) == (-1, 3)


def test_the_radar_windows_follow_the_first_sighting_or_the_summer_and_the_newest_pass():
    seen = date(2026, 8, 3)
    before, after = views.radar_windows(seen, date(2026, 11, 25), date(2026, 6, 1))
    assert before == (date(2026, 6, 4), seen) and after == (seen, date(2026, 10, 2))
    before, after = views.radar_windows(None, date(2026, 11, 25), date(2026, 6, 1))
    assert before == (date(2026, 4, 2), date(2026, 6, 1))
    assert after == (date(2026, 9, 27), date(2026, 11, 26)), "the last 60 days, the newest pass included"
    assert views.in_window(["2026-11-25", "2026-09-26", "2026-09-27", "2026-10-01"], after) == [
        "2026-09-27", "2026-10-01", "2026-11-25"]


def test_the_orbit_with_most_passes_on_both_sides_is_chosen_and_a_tie_takes_the_lowest():
    before, after = (date(2026, 1, 1), date(2026, 2, 1)), (date(2026, 2, 1), date(2026, 3, 1))
    days = {
        160: ["2026-01-05", "2026-01-11", "2026-02-04"],
        87: ["2026-01-02", "2026-01-08", "2026-01-14", "2026-01-20", "2026-01-26"],  # nothing after
        153: ["2026-01-03", "2026-02-02", "2026-02-08"],
    }
    assert views.choose_orbit(days, before, after) == 153
    assert views.choose_orbit({87: days[87]}, before, after) is None
    days[160].append("2026-02-10")
    assert views.choose_orbit(days, before, after) == 160
    days[153].append("2026-02-14")
    assert views.choose_orbit(days, before, after) == 153, "on a tie the lowest orbit number"


def test_the_scene_after_a_sighting_is_sought_only_in_the_snow_free_season():
    today = date(2026, 11, 28)
    assert views.scene_after_window(date(2026, 11, 19), today) is None
    assert views.scene_after_window(date(2026, 8, 20), today) == (date(2026, 8, 20), date(2026, 10, 16))
    assert views.scene_after_window(date(2026, 3, 10), today) == (date(2026, 5, 1), date(2026, 10, 16))
    assert views.scene_after_window(date(2026, 6, 10), date(2026, 6, 20)) == (date(2026, 6, 10), date(2026, 6, 21))


def test_the_clearest_scene_counts_the_whole_box_and_a_near_tie_takes_the_latest():
    flags = np.zeros((5, 2, 50), dtype=np.uint8)
    flags[0] = 2
    flags[0, :, 40:] = 0  # the most recent scene covers only 80% of the box
    flags[1] = 2
    flags[1, 0, :5] = 1  # 95% clear
    flags[2] = 1  # all cloud
    flags[3] = 2
    flags[3, 1, 0] = 1  # 99% clear, older
    flags[4] = 2  # 100% clear, the oldest
    dates = ["2026-08-20T00:00:00.000Z", "2026-08-10T00:00:00.000Z", "2026-07-30T00:00:00.000Z",
             "2026-07-02T00:00:00.000Z", "2026-06-12T00:00:00.000Z"]
    s = views.best_scene(flags, dates)
    assert s.day == date(2026, 7, 2) and s.clear_share == pytest.approx(0.99), "one pixel less is a tie, the later wins"
    assert views.best_scene(flags, dates, tie=0.0).day == date(2026, 6, 12)
    assert views.best_scene(flags[:0], []) is None
    assert views.best_scene(flags, dates[:1]).clear_share == pytest.approx(0.8), "bands without a date are ignored"


def test_the_attribution_names_the_years_of_the_data():
    assert views.years_text(date(2026, 4, 2), date(2026, 5, 30)) == "2026"
    assert views.years_text(date(2025, 6, 1), date(2026, 8, 31)) == "2025-2026"


def test_the_orthophoto_request_is_in_etrs_tm35fin_with_whole_pixels_and_no_key():
    footprint = shapely_box(400001.5, 6876010.2, 400519.9, 6877030.0)
    bbox = views.ortho_bbox(footprint)
    assert bbox == (400000.0, 6876008.0, 400520.0, 6877032.0)
    url, w, h = views.ortho_request("https://wms.example/v1", bbox, 2.0)
    assert (w, h) == (260, 512)
    assert url.startswith("https://wms.example/v1?") and "crs=EPSG%3A3067" in url
    assert "bbox=400000%2C6876008%2C400520%2C6877032" in url and "format=image%2Fpng" in url
    assert "key" not in url.lower()
    assert views.ortho_request("https://wms.example/v1?x=1", bbox, 4.0)[0].startswith("https://wms.example/v1?x=1&")


def test_the_orthophoto_is_skipped_without_a_key(monkeypatch, tmp_path):
    monkeypatch.delenv("MML_API_KEY", raising=False)
    ctx = views.Context(None, tmp_path, 2025, 2026, date(2026, 11, 28))
    ev = views.Event(1, "S-001", sentinel.Box(0, 0, 100, 100), shapely_box(0, 0, 100, 100).wkt, None, False, None)
    with pytest.raises(views.Skip, match="MML_API_KEY"):
        views.ortho_rows(ctx, ev)


def write_tile(path, minx, maxy, res, bands, tags=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    with rasterio.open(path, "w", driver="GTiff", width=bands.shape[2], height=bands.shape[1], count=bands.shape[0],
                       dtype=bands.dtype, crs="EPSG:32635", transform=from_origin(minx, maxy, res, res)) as ds:
        ds.write(bands)


def test_the_summer_comes_from_cached_tiles_when_they_cover_the_box_else_it_is_fetched(tmp_path):
    year = 2025
    left = np.stack([np.full((5, 3), 0.5), np.full((5, 3), 0.6), np.full((5, 3), 9.0)]).astype(np.float32)
    right = np.stack([np.full((5, 4), 0.1), np.full((5, 4), 0.2), np.full((5, 4), 4.0)]).astype(np.float32)
    write_tile(tmp_path / "s2" / str(year) / "1000_2000_3x5.tif", 1000, 2100, 20.0, left)
    write_tile(tmp_path / "s2" / str(year) / "1060_2000_4x5.tif", 1060, 2100, 20.0, right)
    fetched = []

    def fetch(box, y, path):
        fetched.append(path)
        write_tile(path, box.minx, box.maxy, 20.0, np.zeros((3, box.height, box.width), dtype=np.float32))
        return path

    box = sentinel.Box(1040, 2020, 1100, 2080)  # 3 x 3 pixels across both tiles
    a, how = views.s2_summer(box, year, tmp_path, fetch)
    assert how == "cached tiles" and not fetched and a.shape == (3, 3, 3)
    assert (a[0, :, 0] == 0.5).all() and (a[0, :, 1:] == 0.1).all()
    beyond = sentinel.Box(1100, 2020, 1160, 2080)  # sticks out past the right tile
    a, how = views.s2_summer(beyond, year, tmp_path, fetch)
    assert how == "fetched for the box" and len(fetched) == 1 and (a == 0).all()
    assert fetched[0].parent == tmp_path / views.VIEWS_RAW / "s2_summer" / str(year)


def test_the_radar_view_is_the_median_of_one_orbits_passes_from_the_cached_tiles(tmp_path):
    img = tmp_path / "s1_pass" / "img"
    box = sentinel.Box(1000, 2000, 1040, 2040)  # 4 x 4 pixels at 10 m

    def encode(db):
        return np.round((np.asarray(db) + 50) * 1000).astype(np.uint16)

    days = ["2026-11-20", "2026-11-14", "2026-10-01", "2026-09-25", "2026-09-19"]  # newest first, as cached
    vh = [-20.0, -21.0, -12.0, -14.0, -13.0]
    bands = np.zeros((2 * len(days), 4, 4), dtype=np.uint16)
    for i, v in enumerate(vh):
        bands[2 * i] = encode(-5.0)
        bands[2 * i + 1] = encode(v)
    bands[3, 0, 0] = 0  # no data in one pass
    tag = "1000_2000_2x2_o153_2026_5"
    write_tile(img / f"{tag}.tif", 1000, 2040, 10.0, bands)
    (img / f"{tag}.json").write_text(json.dumps({"days": days}))
    other = "1000_2000_2x2_o87_2026_1"
    write_tile(img / f"{other}.tif", 1000, 2040, 10.0, np.stack([encode(np.full((4, 4), -5.0))] * 2))
    (img / f"{other}.json").write_text(json.dumps({"days": ["2026-11-15"]}))

    before, after = views.radar_views(box, img, date(2026, 11, 10), date(2026, 6, 1))
    assert before.orbit == after.orbit == 153
    assert before.days == ["2026-09-19", "2026-09-25", "2026-10-01"] and after.days == ["2026-11-14", "2026-11-20"]
    assert before.db[1, 1] == pytest.approx(-13.0) and after.db[1, 1] == pytest.approx(-20.5)
    assert after.db[0, 0] == pytest.approx(-20.0), "a pass without data at a pixel is left out of its median"
    with pytest.raises(views.Skip, match="no cached per-pass radar tile"):
        views.radar_views(sentinel.Box(5000, 5000, 5040, 5040), img, None, date(2026, 6, 1))
    with pytest.raises(views.Skip, match="no relative orbit"):
        views.radar_views(box, img, None, date(2026, 6, 1))  # nothing cached in April and May


def test_wmts_tiles_cover_the_box():
    from ggengine import views

    level, tiles, (ox, oy) = views.wmts_tiles((386300.0, 6709500.0, 386700.0, 6709900.0), 0.5)
    assert level == 14
    span = 256 * 0.5
    assert ox <= 386300.0 < ox + span and oy - span < 6709900.0 <= oy
    cols = sorted({c for _, c in tiles})
    rows = sorted({r for r, _ in tiles})
    assert ox + len(cols) * span >= 386700.0 and oy - len(rows) * span <= 6709500.0
