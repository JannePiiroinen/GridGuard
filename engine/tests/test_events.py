"""Tests for the events (P-10): the probability, the threshold, the queues, the options and the writes."""

import math
from datetime import datetime, timedelta, timezone

import pytest

from ggengine import events

NOW = datetime(2026, 11, 27, 21, 0, tzinfo=timezone.utc)
PASS = datetime(2026, 11, 30, 4, 45, tzinfo=timezone.utc)


def params(capacity_hybrid: int = 2, image_eur: float = 900, visit_eur: float = 650) -> events.Params:
    level = {"visit_dedicated_eur": visit_eur, "visit_piggyback_eur": 150, "image_eur": image_eur, "miss_eur": 10000,
             "explainer_trust": 1.0, "capacity_maintenance": 10, "capacity_hybrid": capacity_hybrid}
    return events.Params.from_json({
        "levels": {"normal": level, "disturbance": {**level, "capacity_hybrid": capacity_hybrid * 3},
                   "exceptional": {**level, "capacity_hybrid": capacity_hybrid * 6}},
        "image_delay_h": 48, "visit_delay_h": 24, "free_data_delay_h": 24,
        "image_settles_share": 0.7, "image_footprint_m": 5000,
    })


def span(i: int, changed_m2: float = 0.0, checked: bool = True, criticality: float = 1.0,
         next_pass: datetime | None = PASS, visit: float | None = None, y: float | None = None) -> events.SpanInput:
    return events.SpanInput(f"S-{i:03d}", 1000 + i, "terrain", checked, changed_m2, criticality, visit, next_pass,
                            400000.0, 6870000.0 + (y if y is not None else i * 340.0))


def line(n: int = 20) -> list[events.SpanInput]:
    """A line of n checked spans: the first n // 2 have no change, the rest grow from 400 m2 upward."""
    return [span(i, changed_m2=0.0 if i <= n // 2 else 400.0 * (i - n // 2)) for i in range(1, n + 1)]


def by_span(evs: list[events.Event]) -> dict[str, events.Event]:
    return {e.span_id: e for e in evs}


def test_a_larger_change_gets_a_smaller_probability_and_the_largest_gets_one_in_n():
    baseline = [0.0, 0.0, 400.0, 800.0, 1200.0]
    assert events.tail_probability(1200.0, baseline) == pytest.approx(1 / 5)
    assert events.tail_probability(400.0, baseline) == pytest.approx(3 / 5)
    assert events.tail_probability(0.0, baseline) == 1.0
    with pytest.raises(ValueError):
        events.tail_probability(1.0, [])


def test_the_false_alarm_tail_is_the_exact_gamma_tail():
    assert events.false_alarm_tail(0.0, 1) == 1.0
    assert events.false_alarm_tail(2.0, 1) == pytest.approx(math.exp(-2.0))
    assert events.false_alarm_tail(2.0, 2) == pytest.approx(math.exp(-2.0) * 3.0)


def test_the_threshold_lets_through_at_most_the_capacity_under_the_baseline():
    assert events.threshold(130, 3) == pytest.approx(math.log(130 / 3), abs=1e-9)
    assert 130 * events.false_alarm_tail(events.threshold(130, 3, layers=2), 2) <= 3 + 1e-9
    assert events.threshold(130, 3, layers=2) > events.threshold(130, 3)
    assert events.threshold(5, 8) == 0.0, "more capacity than spans: everything fits"
    assert events.threshold(130, 0) == math.inf, "no capacity: nothing is an alarm"


def test_a_checked_span_with_no_change_gets_no_event_and_a_change_is_unexplained():
    evs = by_span(events.evaluate(line(), params(), "normal", NOW))
    assert set(evs) == {f"S-{i:03d}" for i in range(11, 21)}
    assert all(e.state == "unexplained" and e.layer == "terrain" for e in evs.values())
    assert evs["S-020"].p == pytest.approx(1 / 20) and evs["S-020"].score == pytest.approx(math.log(20), abs=1e-4)
    assert evs["S-011"].p == pytest.approx(10 / 20)


def test_the_hybrid_queue_holds_the_capacity_and_the_rest_go_to_maintenance():
    evs = by_span(events.evaluate(line(), params(capacity_hybrid=2), "normal", NOW))
    hybrid = sorted(s for s, e in evs.items() if e.queue == "hybrid")
    assert hybrid == ["S-019", "S-020"]
    assert all(e.queue == "maintenance" for s, e in evs.items() if s not in hybrid)


def test_spans_that_tie_at_the_threshold_all_pass():
    spans = line()
    spans[17] = span(18, changed_m2=spans[18].changed_m2)  # S-018 ties with S-019 for the second place
    evs = by_span(events.evaluate(spans, params(capacity_hybrid=3), "normal", NOW))
    assert evs["S-018"].p == evs["S-019"].p == pytest.approx(3 / 20)
    assert sorted(s for s, e in evs.items() if e.queue == "hybrid") == ["S-018", "S-019", "S-020"]
    one_less = by_span(events.evaluate(spans, params(capacity_hybrid=2), "normal", NOW))
    assert sorted(s for s, e in one_less.items() if e.queue == "hybrid") == ["S-020"], "a tie never squeezes in"


def test_a_higher_readiness_level_lowers_the_threshold():
    normal = events.evaluate(line(), params(capacity_hybrid=2), "normal", NOW)
    raised = events.evaluate(line(), params(capacity_hybrid=2), "disturbance", NOW)
    assert sum(e.queue == "hybrid" for e in raised) == 6 > sum(e.queue == "hybrid" for e in normal)
    assert all(e.level == "disturbance" for e in raised)


def test_the_operators_weight_moves_a_span_over_the_threshold():
    spans = line()
    spans[16] = span(17, changed_m2=spans[16].changed_m2, criticality=6.0)
    evs = by_span(events.evaluate(spans, params(capacity_hybrid=2), "normal", NOW))
    assert evs["S-017"].queue == "hybrid", "a critical span is an alarm at a smaller change"
    assert evs["S-017"].p == pytest.approx(4 / 20), "the weight never changes what was measured"


def test_a_span_that_could_not_be_checked_is_unchecked_and_never_a_pass():
    spans = line() + [span(21, checked=False)]
    evs = by_span(events.evaluate(spans, params(), "normal", NOW))
    e = evs["S-021"]
    assert (e.state, e.queue, e.p, e.score) == ("unchecked", "none", None, None)
    assert e.recommended_action == "wait_free", "the next free look is what checks it"
    assert evs["S-020"].p == pytest.approx(1 / 20), "an unchecked span is not in the baseline"


def test_waiting_for_the_free_look_costs_the_pass_and_the_data_delay():
    evs = by_span(events.evaluate(line(), params(), "normal", NOW))
    e = evs["S-012"]
    assert e.queue == "maintenance" and e.recommended_action == "wait_free"
    assert e.wait_free_until == PASS + timedelta(hours=24)
    assert e.wait_delay_h == pytest.approx(55.75 + 24, abs=0.05)
    assert e.action_costs["wait_free"] == {"eur": 0.0, "delay_h": e.wait_delay_h}
    assert e.action_costs["image"] == {"eur": 900.0, "delay_h": 48.0}
    assert e.action_costs["visit"] == {"eur": 650.0, "delay_h": 24.0}


def test_without_a_known_pass_the_free_look_is_not_recommended():
    spans = [span(s_i, changed_m2=s.changed_m2, next_pass=NOW - timedelta(hours=1))
             for s_i, s in enumerate(line(), start=1)]
    evs = by_span(events.evaluate(spans, params(), "normal", NOW))
    e = evs["S-012"]
    assert e.recommended_action == "visit" and e.wait_free_until is None and e.wait_delay_h is None
    assert e.action_costs["wait_free"] == {"eur": 0.0, "delay_h": None}


def test_the_span_s_own_visit_cost_replaces_the_level_s():
    spans = line()
    spans[11] = span(12, changed_m2=spans[11].changed_m2, visit=1240.0)
    evs = by_span(events.evaluate(spans, params(), "normal", NOW))
    assert evs["S-012"].action_costs["visit"]["eur"] == 1240.0
    assert evs["S-013"].action_costs["visit"]["eur"] == 650.0


def test_an_image_is_ordered_first_only_when_it_is_cheaper_per_residual_than_a_visit():
    assert events.image_first(900, 1, 0.7, 650) is False
    assert events.image_first(900, 2, 0.7, 650) is True
    # Ten residuals within one 5 km image: the image settles them cheaper than ten visits.
    near = by_span(events.evaluate(line(), params(capacity_hybrid=2), "normal", NOW))
    assert near["S-020"].recommended_action == "image"
    # The same alarm alone in its image: a visit.
    far = [span(i, changed_m2=s.changed_m2, y=i * 6000.0) for i, s in enumerate(line(), start=1)]
    alone = by_span(events.evaluate(far, params(capacity_hybrid=2), "normal", NOW))
    assert alone["S-020"].recommended_action == "visit"


def with_radar(spans: list[events.SpanInput], flagged: dict[str, float], unchecked: tuple[str, ...] = ()):
    """The same spans, each with a second source that checked it and flagged the given areas."""
    return [events.SpanInput(s.span_id, s.obs_id, s.layer, s.checked, s.changed_m2, s.criticality, s.visit_cost_eur,
                             s.next_free_pass_at, s.x, s.y,
                             (events.Confirmation("radar", 5000 + i, s.span_id not in unchecked,
                                                  flagged.get(s.span_id, 0.0)),))
            for i, s in enumerate(spans)]


def test_two_sources_that_agree_make_the_alarm_and_a_silent_second_source_holds_it_back():
    # The largest change (S-020) is seen by the first source only; S-016 is seen by both.
    evs = by_span(events.evaluate(with_radar(line(), {"S-016": 2400.0, "S-013": 400.0}), params(capacity_hybrid=2),
                                  "normal", NOW))
    assert evs["S-016"].queue == "hybrid"
    assert evs["S-020"].queue == "maintenance", "one source alone is not an alarm when a second one looked"
    assert evs["S-020"].recommended_action == "wait_free"
    alone = by_span(events.evaluate(line(), params(capacity_hybrid=2), "normal", NOW))
    assert alone["S-020"].queue == "hybrid", "with one source only, its largest change is the alarm"


def test_the_events_p_is_the_chance_of_its_score_with_no_change():
    evs = by_span(events.evaluate(with_radar(line(), {"S-016": 2400.0, "S-013": 400.0}), params(), "normal", NOW))
    e = evs["S-016"]
    # First source: 5 of 20 spans changed at least as much; second: 1 of 20 flagged at least as much.
    assert e.score == pytest.approx(math.log(20 / 5) + math.log(20 / 1), abs=1e-4)
    assert e.p == pytest.approx(math.exp(-e.score) * (1 + e.score), abs=1e-5)
    quiet = evs["S-020"]  # the second source checked it and saw nothing: its p is 1 and adds nothing
    assert quiet.score == pytest.approx(math.log(20), abs=1e-4)
    assert quiet.p == pytest.approx(math.exp(-quiet.score) * (1 + quiet.score), abs=1e-5)


def test_a_second_source_that_could_not_check_the_span_changes_nothing():
    spans = with_radar(line(), {"S-016": 2400.0}, unchecked=("S-020",))
    evs = by_span(events.evaluate(spans, params(capacity_hybrid=2), "normal", NOW))
    e = evs["S-020"]
    assert e.queue == "hybrid" and e.p == pytest.approx(1 / 20), "judged as a single source"


def test_a_second_source_never_raises_an_event_alone():
    evs = by_span(events.evaluate(with_radar(line(), {"S-003": 9999.0}), params(), "normal", NOW))
    assert "S-003" not in evs, "the first source checked S-003 and saw no change"


def test_a_span_whose_corridor_is_mostly_water_is_unchecked_whatever_was_measured():
    spans = line()
    big = spans[19]  # S-020, the largest change
    spans[19] = events.SpanInput(big.span_id, big.obs_id, big.layer, True, big.changed_m2, big.criticality,
                                 big.visit_cost_eur, big.next_free_pass_at, big.x, big.y, (), 0.62)
    dry = spans[18]
    spans[18] = events.SpanInput(dry.span_id, dry.obs_id, dry.layer, True, dry.changed_m2, dry.criticality,
                                 dry.visit_cost_eur, dry.next_free_pass_at, dry.x, dry.y, (), 0.31)
    evs = by_span(events.evaluate(spans, params(), "normal", NOW))
    assert (evs["S-020"].state, evs["S-020"].p, evs["S-020"].queue) == ("unchecked", None, "none")
    assert evs["S-019"].state == "unexplained", "a third of the corridor in water still shows the rest"
    assert evs["S-019"].p == pytest.approx(1 / 19, abs=1e-6), "the water span is not in the baseline"


def test_the_same_inputs_give_the_same_events():
    assert events.evaluate(line(), params(), "normal", NOW) == events.evaluate(list(reversed(line())), params(), "normal", NOW)


def existing_from(evs: list[events.Event], first_id: int = 100) -> dict[tuple[str, str], dict]:
    return {(e.span_id, e.layer): {"event_id": first_id + i, "span_id": e.span_id, "layer": e.layer, **e.owned()}
            for i, e in enumerate(evs)}


def test_a_rerun_with_nothing_new_writes_nothing():
    evs = events.evaluate(line(), params(), "normal", NOW)
    plan = events.plan_writes(existing_from(evs), evs)
    assert (plan.inserts, plan.updates, plan.unchanged) == ([], [], len(evs))


def test_a_rerun_updates_in_place_and_never_deletes():
    before = events.evaluate(line(), params(), "normal", NOW)
    existing = existing_from(before)
    spans = [s for s in line() if s.span_id != "S-015"]  # this run no longer sees S-015's change
    spans[-1] = span(20, changed_m2=99999.0, next_pass=None)  # and S-020 lost its next pass
    spans.append(span(21, changed_m2=123.0))  # a new change
    plan = events.plan_writes(existing, events.evaluate(spans, params(), "normal", NOW))
    assert [e.span_id for e in plan.inserts] == ["S-021"]
    assert existing[("S-020", "terrain")]["event_id"] in [event_id for event_id, _ in plan.updates]
    assert plan.not_observed == ["S-015"], "the old event stays; a person sees it in the run's summary"


def with_verdicts(spans: list[events.SpanInput], verdicts: dict[str, events.Verdict]) -> list[events.SpanInput]:
    from dataclasses import replace

    return [replace(s, verdict=verdicts.get(s.span_id)) for s in spans]


def test_an_explained_change_is_in_no_queue_and_asks_for_nothing():
    spans = with_verdicts(line(), {"S-020": events.Verdict(True, 77)})
    evs = by_span(events.evaluate(spans, params(capacity_hybrid=2), "normal", NOW))
    e = evs["S-020"]
    assert (e.state, e.queue, e.recommended_action, e.action_costs) == ("explained", "none", None, None)
    assert e.exp_id == 77 and e.explanation_rejected == () and e.wait_free_until is None
    assert e.p == pytest.approx(1 / 20) and e.score is not None, "what was measured stays on the event"
    assert evs["S-019"].p == pytest.approx(2 / 20), "an explained change is still a change in the baseline"


def test_a_rejected_claim_stays_on_the_unexplained_event_with_its_reason():
    spans = with_verdicts(line(), {"S-015": events.Verdict(False, 78, ("wider_than_declared",)),
                                   "S-016": events.Verdict(False, None)})
    evs = by_span(events.evaluate(spans, params(), "normal", NOW))
    assert evs["S-015"].state == "unexplained" and evs["S-015"].queue == "maintenance"
    assert (evs["S-015"].exp_id, evs["S-015"].explanation_rejected) == (78, ("wider_than_declared",))
    assert (evs["S-016"].exp_id, evs["S-016"].explanation_rejected) == (None, ())


def test_an_image_is_shared_only_among_the_changes_still_unexplained():
    # Ten residuals within one 5 km image: an image first. With nine of them explained, the alarm is alone: a visit.
    explained = {f"S-{i:03d}": events.Verdict(True, i) for i in range(11, 20)}
    evs = by_span(events.evaluate(with_verdicts(line(), explained), params(capacity_hybrid=2), "normal", NOW))
    assert evs["S-020"].queue == "hybrid" and evs["S-020"].recommended_action == "visit"


def test_an_unchecked_span_carries_no_explanation():
    spans = with_verdicts(line() + [span(21, checked=False)], {"S-021": events.Verdict(True, 5)})
    e = by_span(events.evaluate(spans, params(), "normal", NOW))["S-021"]
    assert (e.state, e.exp_id, e.explanation_rejected) == ("unchecked", None, ())


def test_an_explanation_that_arrives_later_updates_the_event_in_place():
    before = events.evaluate(line(), params(), "normal", NOW)
    existing = existing_from(before)
    after = events.evaluate(with_verdicts(line(), {"S-013": events.Verdict(True, 9)}), params(), "normal", NOW)
    plan = events.plan_writes(existing, after)
    assert plan.inserts == [] and [e.span_id for _, e in plan.updates] == ["S-013"]
    # And when the explainer is withdrawn, the event goes back to unexplained the same way.
    back = events.plan_writes(existing_from(after), before)
    assert [e.span_id for _, e in back.updates] == ["S-013"] and back.updates[0][1].state == "unexplained"


def test_the_free_look_is_the_next_pass_plus_the_data_delay():
    from datetime import datetime, timedelta, timezone

    p = params()
    now = datetime(2026, 11, 28, 12, 0, tzinfo=timezone.utc)
    known, h = events.free_look(now + timedelta(hours=40), now, p)
    assert known == now + timedelta(hours=40 + p.free_data_delay_h)
    assert h == round(40 + p.free_data_delay_h, 1)
    assert events.free_look(None, now, p) == (None, None)
    assert events.free_look(now - timedelta(hours=1), now, p) == (None, None)  # a pass already gone is no look ahead
