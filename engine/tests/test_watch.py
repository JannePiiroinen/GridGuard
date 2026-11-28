"""Tests for the per-pass radar in the events (decision T40): it raises alone beside the line, it updates every
event with the newest free pass, and a declaration explains what it saw only when the claim fits."""

from dataclasses import replace
from datetime import datetime, timezone

from shapely.geometry import box

from ggengine import events, explainers
from test_events import NOW, by_span, line, params

SEEN = datetime(2026, 10, 3, 4, 45, tzinfo=timezone.utc)
LAST = datetime(2026, 11, 26, 15, 48, tzinfo=timezone.utc)


def watch(alarm: bool, agreeing: int = 0, obs_id: int = 9000) -> events.Watch:
    return events.Watch(obs_id, alarm, SEEN if alarm else None, LAST, agreeing)


def test_the_radar_raises_alone_beside_the_line_and_says_since_when():
    spans = line(20)
    quiet = spans[0]
    spans[0] = replace(quiet, beside_watch=watch(True, 7, obs_id=9001), corridor_watch=watch(False))
    out = by_span(events.evaluate(spans, params(), "normal", NOW, radar_rate={'beside': 0.02, 'corridor': 0.06}))
    e = out[quiet.span_id]
    assert e.state == "unexplained" and e.queue == "maintenance" and e.obs_id == 9001
    assert e.p == 0.02 and e.first_seen_at == SEEN and e.last_pass_at == LAST and e.passes_agreeing == 7


def test_the_corridor_raises_alone_with_its_own_rate():
    spans = line(20)
    quiet = spans[1]
    spans[1] = replace(quiet, corridor_watch=watch(True, 4, obs_id=9002), beside_watch=watch(False))
    e = by_span(events.evaluate(spans, params(), "normal", NOW, radar_rate={"beside": 0.02, "corridor": 0.06}))[quiet.span_id]
    assert e.obs_id == 9002 and e.p == 0.06 and e.passes_agreeing == 4


def test_without_a_measured_rate_the_radar_does_not_raise():
    spans = line(20)
    spans[0] = replace(spans[0], beside_watch=watch(True, 7))
    assert spans[0].span_id not in by_span(events.evaluate(spans, params(), "normal", NOW))


def test_a_quiet_radar_still_tells_the_newest_pass_of_a_sentinel2_event():
    spans = line(20)
    changed = spans[-1]
    spans[-1] = replace(changed, corridor_watch=watch(False), beside_watch=watch(False))
    e = by_span(events.evaluate(spans, params(), "normal", NOW, radar_rate={'beside': 0.02, 'corridor': 0.06}))[changed.span_id]
    assert e.obs_id == changed.obs_id and e.last_pass_at == LAST and e.passes_agreeing == 0 and e.first_seen_at is None


def test_a_declaration_explains_the_radar_only_when_valid_when_it_saw_and_large_enough():
    strip = box(0, 0, 100, 300)
    decl = explainers.Explainer(explainers.DECLARATION, "metsakeskus:1", box(50, 0, 200, 100),
                                datetime(2026, 3, 1, tzinfo=timezone.utc), datetime(2029, 3, 1, tzinfo=timezone.utc))
    ok = explainers.explain_strip(strip, SEEN, [decl])
    assert ok.explained and ok.explainer is decl
    late = replace(decl, valid_from=datetime(2026, 11, 1, tzinfo=timezone.utc))
    told = explainers.explain_strip(strip, SEEN, [late])
    assert not told.explained and told.rejected == ("before_declaration",)
    tiny = replace(decl, geom=box(95, 0, 100, 50))  # under 0.1 ha of the strip even with the tolerance
    assert not explainers.explain_strip(strip, SEEN, [tiny]).explained


def test_a_change_seen_per_scene_says_since_when_even_without_the_radar():
    spans = line(20)
    changed = spans[-1]
    seen = datetime(2026, 6, 14, 9, 50, tzinfo=timezone.utc)
    spans[-1] = replace(changed, seen_at=seen)
    e = by_span(events.evaluate(spans, params(), "normal", NOW))[changed.span_id]
    assert e.first_seen_at == seen and e.last_pass_at is None
    spans[-1] = replace(changed, seen_at=seen, corridor_watch=watch(True, 3))
    e = by_span(events.evaluate(spans, params(), "normal", NOW, radar_rate={"corridor": 0.06}))[changed.span_id]
    assert e.first_seen_at == seen and e.passes_agreeing == 3  # Sentinel-2 saw it before the radar agreed


def test_the_image_option_carries_iceyes_tiers():
    p = params()
    p = events.Params(p.levels, p.image_delay_h, p.visit_delay_h, p.free_data_delay_h, p.image_settles_share,
                      p.image_footprint_m, {"commercial": {"approval_min": 20, "min_lead_h": 12, "window_h": 24,
                                                           "delivery_h": 3},
                                            "tactical_access": {"delivery_h": 3, "available": False}})
    c = events.image_costs(p.levels["normal"], p)
    assert c["image"]["tier"] == "commercial" and c["image"]["delay_h"] == 27.3 and c["image"]["earliest_h"] == 15.3
    assert c["image_urgent"] == {"eur": None, "delay_h": 3, "tier": "tactical_access", "available": False}
    e = events.evaluate(line(20), p, "normal", NOW)[-1]
    assert "image_urgent" in e.action_costs
