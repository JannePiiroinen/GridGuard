import os
from datetime import datetime, timezone
from decimal import Decimal

import pytest

os.environ.setdefault("DATABASE_URL", "postgresql://unused@localhost/unused")

from app.main import json_value, parse_bbox  # noqa: E402


def test_no_bbox_means_no_filter():
    assert parse_bbox(None) is None
    assert parse_bbox("") is None


def test_bbox_is_parsed_in_order():
    assert parse_bbox("25.07,61.88,25.20,62.29") == (25.07, 61.88, 25.2, 62.29)


@pytest.mark.parametrize(
    "bbox",
    [
        "25,61,26",            # three numbers
        "25,61,26,x",          # not a number
        "26,61,25,62",         # min_lon > max_lon
        "25,62,26,61",         # min_lat > max_lat
        "25,61,25,62",         # empty width
        "-190,61,26,62",       # outside WGS84
    ],
)
def test_malformed_bbox_is_refused(bbox):
    with pytest.raises(ValueError):
        parse_bbox(bbox)


def test_json_values():
    assert json_value(Decimal("812.50")) == 812.5
    assert json_value(datetime(2026, 11, 28, 5, 10, tzinfo=timezone.utc)) == "2026-11-28T05:10:00+00:00"
    assert json_value(None) is None
    assert json_value("S-001") == "S-001"
