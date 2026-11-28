import os
from datetime import datetime, timedelta, timezone

os.environ.setdefault("DATABASE_URL", "postgresql://unused@localhost/unused")

from app.main import order_status  # noqa: E402

T0 = datetime(2026, 11, 28, 12, 0, tzinfo=timezone.utc)
ACTIVE = {"created_at": T0, "outcome": "active", "approve_after_s": 20.0, "acquire_after_s": 1440.0, "deliver_after_s": 1620.0}
REJECTED = {"created_at": T0, "outcome": "rejected", "approve_after_s": 20.0, "acquire_after_s": None, "deliver_after_s": None}


def at(seconds):
    return T0 + timedelta(seconds=seconds)


def test_an_order_moves_created_active_fulfilled():
    assert order_status(ACTIVE, at(5))["status"] == "created"
    assert order_status(ACTIVE, at(30))["status"] == "active"
    mid = order_status(ACTIVE, at(1500))
    assert mid["status"] == "active" and mid["imaged"]  # acquired, still ACTIVE until delivered
    done = order_status(ACTIVE, at(2000))
    assert done["status"] == "fulfilled"
    assert [s["step"] for s in done["timeline"]] == ["created", "active", "acquired", "fulfilled"]
    assert all(s["reached"] for s in done["timeline"])


def test_a_rejected_order_stops_at_the_approval():
    assert order_status(REJECTED, at(5))["status"] == "created"
    r = order_status(REJECTED, at(60))
    assert r["status"] == "rejected" and not r["imaged"]
    assert [s["step"] for s in r["timeline"]] == ["created", "rejected"]
