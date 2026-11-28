import pytest
import os

os.environ.setdefault("DATABASE_URL", "postgresql://unused@localhost/unused")

from app.main import event_json, event_reason  # noqa: E402


def test_reason_explained_names_the_explainer():
    assert event_reason("explained", "forest_use_declaration", []) == "Explained by forest use declaration"


def test_reason_unexplained_without_explainer():
    assert event_reason("unexplained", None, []) == "No explainer covers the change"


def test_reason_lists_every_rejection():
    text = event_reason("unexplained", "forest_use_declaration", ["wider_than_declared", "before_declaration"])
    assert text == (
        "Not explained: forest use declaration rejected, the change is wider than declared, "
        "the change began before the declaration"
    )


def test_reason_unchecked_never_reads_as_a_pass():
    assert event_reason("unchecked", None, []).startswith("Unchecked")
    assert event_reason("unchecked", "weather", []) == "Unchecked: weather disturbs the measurement"


def row(**over):
    base = {
        "event_id": 7, "state": "unexplained", "exp_kind": None, "explanation_rejected": [],
        "recommended_action": "visit",
        "action_costs": {"visit": {"eur": 650, "delay_h": 24}, "image": {"eur": 900, "delay_h": 48}},
    }
    base.update(over)
    return base


def test_price_of_the_recommended_action():
    out = event_json(row())
    assert (out["price_eur"], out["delay_h"]) == (650, 24)


def test_no_action_means_no_price():
    out = event_json(row(recommended_action=None, action_costs=None))
    assert (out["price_eur"], out["delay_h"]) == (None, None)


from app.main import share  # noqa: E402


def test_share_rounds_and_never_divides_by_zero():
    assert share(1, 3) == 0.333
    assert share(0, 0) is None
    assert share(5, 5) == 1.0


from app.main import cost_model  # noqa: E402


def test_cost_takes_an_image_first_when_it_is_cheaper_than_q_visits():
    m = cost_model(18, image_eur=300, visit_eur=650, q=0.7)
    assert m["image_first"] and m["per_finding_eur"] == 300 + 0.3 * 650
    assert m["per_km_year_eur"] == round(0.18 * (300 + 0.3 * 650), 2)


def test_cost_sends_a_crew_when_the_image_does_not_pay():
    m = cost_model(18, image_eur=900, visit_eur=650, q=0.7)
    assert not m["image_first"] and m["per_finding_eur"] == 650
    assert m["per_100km_year_eur"] == 18 * 650


def test_cost_funnel_shares_take_the_cost_down_and_are_checked():
    worst = cost_model(18, 900, 650, 0.7)
    funnel = cost_model(18, 900, 650, 0.7, desk_share=0.5, wait_free_share=0.2, route_share=0.2, route_eur=150)
    assert funnel["paid_share"] == 0.1
    assert funnel["per_finding_eur"] == round(0.2 * 150 + 0.1 * 650, 2)
    assert funnel["per_km_year_eur"] < worst["per_km_year_eur"] == funnel["worst_case_per_km_year_eur"]
    with pytest.raises(ValueError):
        cost_model(18, 900, 650, 0.7, desk_share=0.8, route_share=0.3)


from datetime import datetime, timezone  # noqa: E402

from app.main import changed_since_dismissed  # noqa: E402


def test_a_dismissed_finding_returns_only_when_the_change_begins_again_after_it():
    t = lambda h: datetime(2026, 11, 28, h, tzinfo=timezone.utc)  # noqa: E731
    base = {"latest_action": "dismiss", "latest_action_at": t(10)}
    assert changed_since_dismissed({**base, "first_seen_at": t(12)})
    assert not changed_since_dismissed({**base, "first_seen_at": t(9)})
    assert not changed_since_dismissed({**base, "first_seen_at": None})
    assert not changed_since_dismissed({"latest_action": "dispatch", "latest_action_at": t(10), "first_seen_at": t(12)})


from app.main import EXPLAINERS_SQL, explainer_feature  # noqa: E402


def test_explainer_feature_carries_kind_source_validity_and_the_simulated_flag():
    row = {
        "exp_id": 12, "kind": "forest_use_declaration", "source": "metsakeskus:123",
        "valid_from": datetime(2025, 3, 1, tzinfo=timezone.utc), "valid_to": None, "simulated": False,
        "geometry": {"type": "Polygon", "coordinates": [[[25, 60], [25.001, 60], [25.001, 60.001], [25, 60]]]},
    }
    f = explainer_feature(row)
    assert f["type"] == "Feature" and f["id"] == 12
    assert f["properties"] == {
        "exp_id": 12, "kind": "forest_use_declaration", "source": "metsakeskus:123",
        "valid_from": "2025-03-01T00:00:00+00:00", "valid_to": None, "simulated": False,
    }
    assert f["geometry"]["type"] == "Polygon"


def test_explainers_view_simplifies_for_the_map_only_and_reads_every_kind_by_default():
    assert "ST_SimplifyPreserveTopology" in EXPLAINERS_SQL
    assert "%(kind)s::text IS NULL" in EXPLAINERS_SQL


from app.main import SITE_WATCH, ActionIn, changed_since_dismissed  # noqa: E402


def test_accept_is_an_action_and_needs_no_reason():
    assert ActionIn(action="accept", set_by="Petri").action == "accept"


def test_a_dismissal_still_needs_its_reason():
    with pytest.raises(ValueError):
        ActionIn(action="dismiss", set_by="Petri", reason=" ")


def test_an_accepted_site_comes_back_only_when_the_change_begins_after_the_decision():
    at = datetime(2026, 11, 28, 12, tzinfo=timezone.utc)
    later = datetime(2026, 12, 5, tzinfo=timezone.utc)
    earlier = datetime(2026, 9, 1, tzinfo=timezone.utc)
    row = {"latest_action": "accept", "latest_action_at": at}
    assert changed_since_dismissed({**row, "first_seen_at": later})
    assert not changed_since_dismissed({**row, "first_seen_at": earlier})
    assert not changed_since_dismissed({**row, "first_seen_at": None})
    assert not changed_since_dismissed({"latest_action": "route", "latest_action_at": at, "first_seen_at": later})


def test_the_site_watch_rule_says_its_area_in_square_metres():
    assert SITE_WATCH["min_new_m2"] == SITE_WATCH["min_new_px"] * SITE_WATCH["pixel_m2"]
