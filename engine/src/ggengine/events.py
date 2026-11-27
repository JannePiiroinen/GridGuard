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
         "action_costs", "wait_free_until", "wait_delay_h")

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
                   float(data["image_footprint_m"]))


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


def evaluate(spans: Sequence[SpanInput], params: Params, level: str, now: datetime) -> list[Event]:
    """The events of one layer's observations under `level`, in span order."""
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

    residuals = [s for s in checked if s.span_id in scored and not explained(s)]
    half = params.image_footprint_m / 2
    out = []
    for s in sorted(spans, key=lambda s: s.span_id):
        if s.seen and s.span_id not in scored:
            continue  # checked and nothing changed: no event
        visit_eur = s.visit_cost_eur if s.visit_cost_eur is not None else lv.visit_dedicated_eur
        known_at = None
        if s.next_free_pass_at is not None and s.next_free_pass_at > now:
            known_at = s.next_free_pass_at + timedelta(hours=params.free_data_delay_h)
        wait_h = round((known_at - now).total_seconds() / 3600, 1) if known_at else None
        costs = {
            "wait_free": {"eur": 0.0, "delay_h": wait_h},
            "image": {"eur": lv.image_eur, "delay_h": params.image_delay_h},
            "visit": {"eur": float(visit_eur), "delay_h": params.visit_delay_h},
        }
        if not s.seen:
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
        named = s.verdict if s.verdict is not None and state != "unchecked" else None
        out.append(Event(s.span_id, s.obs_id, s.layer, state, p, score, queue, level, action, costs,
                         known_at if waiting else None, wait_h if waiting else None,
                         named.exp_id if named else None, named.rejected if named else ()))
    return out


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
