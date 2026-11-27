"""Tests for the control room's images: the PNG header and the image box around a span."""

import pytest
from shapely.geometry import LineString

from ggengine import cli, sentinel


def png_header(width: int, height: int) -> bytes:
    return sentinel.PNG_SIGNATURE + b"\x00\x00\x00\x0dIHDR" + width.to_bytes(4, "big") + height.to_bytes(4, "big")


def test_the_png_size_comes_from_its_header():
    assert sentinel.png_size(png_header(54, 61)) == (54, 61)
    with pytest.raises(ValueError):
        sentinel.png_size(b"GIF89a" + bytes(20))


def test_the_image_box_holds_the_span_and_its_margin_on_the_20_m_grid():
    span = LineString([(400000, 6876000), (400000, 6876400)])
    b = cli.image_box(span.buffer(cli.IMAGE_MARGIN_M))
    assert all(v % 20 == 0 for v in (b.minx, b.miny, b.maxx, b.maxy))
    assert b.width * 20 >= 2 * cli.IMAGE_MARGIN_M and b.height * 20 >= 400 + 2 * cli.IMAGE_MARGIN_M
    assert b.width * 20 < 2 * cli.IMAGE_MARGIN_M + 80, "the box is the span's area, not more"
