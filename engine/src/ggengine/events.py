"""Events from the observations (P-10): a span's change becomes an event with a state, a probability, a
score, a queue and the options a person chooses from, under the readiness level a person has set.

Deterministic: the same observations, parameters and `now` give the same events (docs/architecture.md,
"The engine"). No language model and no randomness.

- A span whose layer could not be checked is `unchecked` and never reads as a pass. So is a span whose
  corridor is mostly water, whatever was measured on the rest of it.
- A checked span with a change is `explained` when the explainers' claim holds (explainers.py) and
  `unexplained` otherwise, with the reason when a claim was rejected; a checked span with no change gets
  no event. An explained change keeps its probability and score but is in no queue and asks for no action.
- A source's probability is the share of the line's checked spans whose change is at least as large,
  the score is the sum of ln(1 / p) over the sources that checked the span, and the hybrid queue's
  threshold tau comes from N * P(S >= tau) <= C_a for that number of sources. The event's p is the chance
  of a score that high with no change (the Gamma tail, Fisher's way of combining independent sources).
- A second source confirms, it does not raise: a span gets an event from its primary source (Sentinel-2
  in the demo), and a confirming source that checked the span (Sentinel-1) adds its evidence. A span the
  second source looked at and found quiet needs more from the first, so at `normal` an alarm takes two
  sources that agree.
- Waiting for the next free satellite look is always offered with what it costs in time: the pass from
  ESA's published plan plus the data's delay. It is the cheapest way to tell a lasting change from a
  passing one before anything is paid.

The baseline of p is this run's own spans, so p ranks the line's spans against each other; a baseline of
earlier years is the next step and would make p a measured false alarm rate.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Sequence

LEVELS = ("normal", "disturbance", "exceptional")
ACTIONS = ("wait_free", "image", "visit")

# The fields of an event the engine owns; a rerun updates a row only when one of them differs.
OWNED = ("obs_id", "state", "exp_id", "explanation_rejected", "p", "score", "queue", "level", "recommended_action",
         "action_costs", "wait_free_until", "wait_delay_h", "first_seen_at", "last_pass_at", "passes_agreeing")

# A span exactly at the threshold is let through, also when rounding puts its score a hair under it. Spans
# that tie at the threshold all pass, so the hybrid queue can exceed its capacity by the size of the tie.
THRESHOLD_TOLERANCE = 1e-9

# A corridor that is at least half water cannot show the change the layers look for (decision P2): the span
# is unchecked, whatever the layer measured on the rest.
WATER_UNCHECKED_SHARE = 0.5


@dataclass(frozen=True)
class Level:
    """One readiness level's row of cost_params."""

    level: str
    visit_dedicated_eur: float
    visit_piggyback_eur: float
    image_eur: float
    miss_eur: float
    explainer_trust: float
    capacity_maintenance: int
    capacity_hybrid: int


@dataclass(frozen=True)
class Params:
    """The parameters of data/cost_params.json: estimates until the operator gives its own."""

    levels: dict[str, Level]
    image_delay_h: float  # from ordering an image to knowing
    visit_delay_h: float  # from sending a crew to knowing
    free_data_delay_h: float  # from a free satellite pass to its data being available
    image_settles_share: float  # q of the imagery rule: the share of cases an image settles
    image_footprint_m: float  # the side of one paid image on the ground
    image_tiers: dict | None = None  # ICEYE's tiers (data/cost_params.json): commercial and tactical_access

    @classmethod
    def from_json(cls, data: dict) -> "Params":
        levels = {}
        for name in LEVELS:
            row = data["levels"][name]
            levels[name] = Level(
                name, float(row["visit_dedicated_eur"]), float(row["visit_piggyback_eur"]), float(row["image_eur"]),
                float(row["miss_eur"]), float(row["explainer_trust"]), int(row["capacity_maintenance"]),
                int(row["capacity_hybrid"]),
            )
        return cls(levels, float(data["image_delay_h"]), float(data["visit_delay_h"]),
                   float(data["free_data_delay_h"]), float(data["image_settles_share"]),
                   float(data["image_footprint_m"]), data.get("image_tiers"))


@dataclass(frozen=True)
class Confirmation:
    """A second source's newest observation of the same span."""

    source: str
    obs_id: int
    checked: bool
    changed_m2: float


@dataclass(frozen=True)
class Verdict:
    """What the explainers say about the span's change; explainers.py decides it, with its reasons."""

    explained: bool
    exp_id: int | None  # the explainer named on the event: the one that explains, or the one rejected
    rejected: tuple[str, ...] = ()


@dataclass(frozen=True)
class Watch:
    """Where the per-pass radar (overpass.py) stands on one part of a span after the newest free pass."""

    obs_id: int
    alarm: bool  # at least two relative orbits in alarm at the newest pass
    first_seen_at: datetime | None  # the pass that began the current alarm
    last_pass_at: datetime | None  # the newest pass that compared this part of the span
    passes_agreeing: int  # passes since first_seen_at at which the alarm held


@dataclass(frozen=True)
class SpanInput:
    """One span's newest observation of a layer, with what the decision needs from the span."""

    span_id: str
    obs_id: int
    layer: str
    checked: bool  # False when the layer could not check the span
    changed_m2: float  # the changed area in the corridor; 0 when checked and nothing changed
    criticality: float  # the operator's weight c_j (decision T15), read and never computed here
    visit_cost_eur: float | None  # the span's own visit cost once the terrain gives it (P-3)
    next_free_pass_at: datetime | None
    x: float  # the span's midpoint in EPSG:3067, for the residuals one image covers
    y: float
    confirmations: tuple[Confirmation, ...] = ()
    water_share: float | None = None  # of the corridor, from the terrain (P-3); None when not measured
    verdict: Verdict | None = None  # None until the explainers have run
    corridor_watch: Watch | None = None  # the per-pass radar in the corridor: it updates, it does not raise
    beside_watch: Watch | None = None  # the per-pass radar in the strip beside it: it may raise alone (T40)
    radar_verdict: Verdict | None = None  # what the explainers say about a change the radar raised alone
    seen_at: datetime | None = None  # the clear scene that first showed the change, when the layer is per scene
    beside_change: tuple[int, float, datetime] | None = None  # Sentinel-2 per scene beside the corridor:
    # (obs_id, changed m2, first seen) of a lasting change in the strip, None without one
    beside_verdict: Verdict | None = None  # what the explainers say about that change

    @property
    def seen(self) -> bool:
        """Whether the layer checked the span: it did not if it says so, or if the corridor is mostly water."""
        return self.checked and not (self.water_share is not None and self.water_share >= WATER_UNCHECKED_SHARE)


@dataclass(frozen=True)
class Event:
    span_id: str
    obs_id: int
    layer: str
    state: str
    p: float | None
    score: float | None
    queue: str
    level: str
    recommended_action: str | None
    action_costs: dict | None
    wait_free_until: datetime | None
    wait_delay_h: float | None
    exp_id: int | None = None
    explanation_rejected: tuple[str, ...] = ()
    first_seen_at: datetime | None = None
    last_pass_at: datetime | None = None
    passes_agreeing: int | None = None

    def owned(self) -> dict:
        return {name: getattr(self, name) for name in OWNED}


def tail_probability(value: float, baseline: Sequence[float]) -> float:
    """P(m >= value) under the empirical distribution of `baseline`. A large change gets a small p."""
    if not baseline:
        raise ValueError("an empty baseline has no distribution")
    return sum(1 for b in baseline if b >= value) / len(baseline)


def false_alarm_tail(tau: float, layers: int) -> float:
    """P(S >= tau) for the sum of `layers` independent continuous layers: the exact Gamma tail."""
    if tau <= 0:
        return 1.0
    return math.exp(-tau) * sum(tau ** i / math.factorial(i) for i in range(layers))


def threshold(n: int, capacity: int, layers: int = 1) -> float:
    """The smallest tau with n * P(S >= tau) <= capacity; infinite when there is no capacity."""
    if capacity <= 0:
        return math.inf
    if n <= capacity:
        return 0.0
    if layers == 1:
        return math.log(n / capacity)  # exp(-tau) = capacity / n
    lo, hi = 0.0, 1.0
    while n * false_alarm_tail(hi, layers) > capacity:
        hi *= 2
    for _ in range(80):
        mid = (lo + hi) / 2
        if n * false_alarm_tail(mid, layers) > capacity:
            lo = mid
        else:
            hi = mid
    return hi


def image_first(image_eur: float, residuals_in_image: int, settles_share: float, visit_eur: float) -> bool:
    """The imagery rule: order an image first if i / n < q * k."""
    return image_eur / max(1, residuals_in_image) < settles_share * visit_eur


def radar_part(s: SpanInput) -> str | None:
    """The part of a span in which the per-pass radar is in alarm: the strip beside it first (the radar's own
    ground, where it separates best), then the corridor; None when neither is."""
    if s.beside_watch is not None and s.beside_watch.alarm:
        return "beside"
    if s.corridor_watch is not None and s.corridor_watch.alarm:
        return "corridor"
    return None


def image_costs(lv: "Level", params: Params) -> dict:
    """The paid image's options in the shape the control room reads: ICEYE's commercial tier (the result known by
    the end of the window plus delivery; the earliest when the acquisition comes as soon as the lead time allows)
    and its Tactical Access tier, which needs a subscription. Without tiers, the one image of cost_params."""
    tiers = params.image_tiers or {}
    c = tiers.get("commercial")
    if not c:
        return {"image": {"eur": lv.image_eur, "delay_h": params.image_delay_h}}
    approval_h = c["approval_min"] / 60
    out = {"image": {"eur": lv.image_eur, "delay_h": round(approval_h + c["window_h"] + c["delivery_h"], 1),
                     "earliest_h": round(approval_h + c["min_lead_h"] + c["delivery_h"], 1), "tier": "commercial",
                     "approval_min": c["approval_min"], "window_h": c["window_h"], "delivery_h": c["delivery_h"]}}
    t = tiers.get("tactical_access")
    if t:
        out["image_urgent"] = {"eur": None, "delay_h": t["delivery_h"], "tier": "tactical_access",
                               "available": bool(t.get("available"))}
    return out


def watch_fields(s: SpanInput, raised_by_radar: bool) -> tuple[datetime | None, datetime | None, int | None]:
    """(first_seen_at, last_pass_at, passes_agreeing) of a span's event from the per-pass radar: the newest free
    pass that compared the span, and, while the radar is in alarm, when it began and how many passes agree.
    None when no per-pass radar watches the span."""
    watches = [w for w in (s.beside_watch, s.corridor_watch) if w is not None]
    if not watches:
        return (s.seen_at if not raised_by_radar else None), None, None
    last = max((w.last_pass_at for w in watches if w.last_pass_at is not None), default=None)
    part = radar_part(s)
    in_alarm = ([s.beside_watch if part == "beside" else s.corridor_watch] if raised_by_radar
                else [w for w in watches if w.alarm])
    seen = s.seen_at if not raised_by_radar else None
    if not in_alarm:
        return seen, last, 0
    w = max(in_alarm, key=lambda x: x.passes_agreeing)
    first = min((t for t in (seen, w.first_seen_at) if t is not None), default=None)
    return first, last, w.passes_agreeing


def evaluate(spans: Sequence[SpanInput], params: Params, level: str, now: datetime,
             radar_rate: dict[str, float] | None = None, beside_rate: float | None = None) -> list[Event]:
    """The events of one layer's observations under `level`, in span order.

    `radar_rate` is the per-pass radar's measured false alarm rate per span part ("beside", "corridor") and
    year: a span the radar raises alone (no Sentinel-2 change in its corridor, two orbits in alarm) gets the
    rate of the part that raised it as p."""
    lv = params.levels[level]
    checked = [s for s in spans if s.seen]
    baseline = [s.changed_m2 for s in checked]
    second: dict[str, list[float]] = {}  # each confirming source's own baseline: the spans it checked
    for s in spans:
        for c in s.confirmations:
            if c.checked:
                second.setdefault(c.source, []).append(c.changed_m2)
    c_mean = sum(s.criticality for s in spans) / len(spans) if spans else 1.0

    scored: dict[str, tuple[float, float, str]] = {}  # span_id -> (p, score, queue) of a residual
    for s in checked:
        if s.changed_m2 <= 0:
            continue
        score = math.log(1 / tail_probability(s.changed_m2, baseline))
        sources = 1
        for c in s.confirmations:
            if c.checked:
                score += math.log(1 / tail_probability(c.changed_m2, second[c.source]))
                sources += 1
        tau = threshold(len(checked), lv.capacity_hybrid, layers=sources)
        over = score + math.log(s.criticality / c_mean) >= tau - THRESHOLD_TOLERANCE
        queue = "hybrid" if over else "maintenance"
        scored[s.span_id] = (round(false_alarm_tail(score, sources), 6), round(score, 4), queue)

    def explained(s: SpanInput) -> bool:
        return s.verdict is not None and s.verdict.explained

    # The per-pass radar raises alone beside the line (T40): two orbits in alarm, measured to raise few quiet spans.
    radar_raised: dict[str, str] = {}
    if radar_rate:
        for s in spans:
            part = radar_part(s)
            if s.span_id not in scored and part is not None and radar_rate.get(part):
                radar_raised[s.span_id] = part
                r = radar_rate[part]
                scored[s.span_id] = (round(r, 6), round(math.log(1 / r), 4), "maintenance")

    # Sentinel-2 per scene raises beside the line too (felling, construction or extraction next to the corridor):
    # a span with nothing in its corridor and a lasting change in the strip beside it, p its measured rate.
    beside_raised: set[str] = set()
    if beside_rate:
        for s in spans:
            if s.span_id not in scored and s.beside_change is not None and s.beside_change[1] > 0:
                beside_raised.add(s.span_id)
                scored[s.span_id] = (round(beside_rate, 6), round(math.log(1 / beside_rate), 4), "maintenance")

    def explained(s: SpanInput) -> bool:  # noqa: F811 (the radar's own verdict for what it raised)
        if s.span_id in beside_raised:
            return s.beside_verdict is not None and s.beside_verdict.explained
        v = s.radar_verdict if s.span_id in radar_raised else s.verdict
        return v is not None and v.explained

    residuals = [s for s in checked if s.span_id in scored and not explained(s)]
    half = params.image_footprint_m / 2
    out = []
    for s in sorted(spans, key=lambda s: s.span_id):
        by_radar = s.span_id in radar_raised
        by_beside = s.span_id in beside_raised
        if s.seen and s.span_id not in scored:
            continue  # checked and nothing changed: no event
        visit_eur = s.visit_cost_eur if s.visit_cost_eur is not None else lv.visit_dedicated_eur
        known_at, wait_h = free_look(s.next_free_pass_at, now, params)
        costs = {
            "wait_free": {"eur": 0.0, "delay_h": wait_h},
            **image_costs(lv, params),
            "visit": {"eur": float(visit_eur), "delay_h": params.visit_delay_h},
        }
        if not s.seen and not by_radar and not by_beside:
            state, p, score, queue = "unchecked", None, None, "none"
            action = "wait_free" if known_at else None
        elif explained(s):
            state, queue, action, costs = "explained", "none", None, None
            p, score, _ = scored[s.span_id]
        else:
            state = "unexplained"
            p, score, queue = scored[s.span_id]
            if queue == "hybrid":
                n = sum(1 for r in residuals if abs(r.x - s.x) <= half and abs(r.y - s.y) <= half)
                action = "image" if image_first(lv.image_eur, n, params.image_settles_share, visit_eur) else "visit"
            else:
                action = "wait_free" if known_at else "visit"
        waiting = action == "wait_free"
        verdict = s.beside_verdict if by_beside else (s.radar_verdict if by_radar else s.verdict)
        named = verdict if verdict is not None and state != "unchecked" else None
        first, last, agreeing = watch_fields(s, by_radar)
        if by_beside:
            first = s.beside_change[2]
        radar_obs = (s.beside_watch if radar_raised.get(s.span_id) == "beside" else s.corridor_watch) if by_radar else None
        obs_id = s.beside_change[0] if by_beside else (radar_obs.obs_id if radar_obs else s.obs_id)
        out.append(Event(s.span_id, obs_id, s.layer, state, p, score, queue,
                         level, action, costs, known_at if waiting else None, wait_h if waiting else None,
                         named.exp_id if named else None, named.rejected if named else (), first, last, agreeing))
    return out


def free_look(next_free_pass_at: datetime | None, now: datetime, params: "Params") -> tuple[datetime | None, float | None]:
    """When the next free satellite look's result is known, and in how many hours (decision T40): the pass from
    ESA's published plan plus the data's delay; (None, None) when no pass ahead is known."""
    if next_free_pass_at is None or next_free_pass_at <= now:
        return None, None
    known_at = next_free_pass_at + timedelta(hours=params.free_data_delay_h)
    return known_at, round((known_at - now).total_seconds() / 3600, 1)


@dataclass(frozen=True)
class Plan:
    """What a run writes: events are inserted or updated in place, never deleted."""

    inserts: list[Event]
    updates: list[tuple[int, Event]]  # (event_id, the new values)
    unchanged: int
    not_observed: list[str]  # spans with an event whose change this run no longer sees; left as it is


def plan_writes(existing: dict[tuple[str, str], dict], desired: Sequence[Event]) -> Plan:
    """Compares the engine's events in the database, keyed by (span_id, layer), with this run's."""
    inserts, updates, unchanged = [], [], 0
    seen = set()
    for e in desired:
        key = (e.span_id, e.layer)
        seen.add(key)
        row = existing.get(key)
        if row is None:
            inserts.append(e)
        elif all(row[name] == value for name, value in e.owned().items()):
            unchanged += 1
        else:
            updates.append((row["event_id"], e))
    gone = sorted(span_id for (span_id, layer) in existing if (span_id, layer) not in seen)
    return Plan(inserts, updates, unchanged, gone)
