"""GridGuard API: the service the map and the field view read.

The routes follow the contract in docs/architecture.md. Geometries are stored in EPSG:3067 and
served as GeoJSON in EPSG:4326.
"""

import json
import os
import socket
import threading
import time
from datetime import datetime, timezone
from decimal import Decimal
from typing import Literal
from uuid import UUID

import psycopg
from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from psycopg.rows import dict_row
from pydantic import BaseModel, Field, model_validator

DATABASE_URL = os.environ["DATABASE_URL"]
CORS_ORIGINS = [o.strip() for o in os.environ.get("CORS_ORIGINS", "").split(",") if o.strip()]

app = FastAPI(title="GridGuard API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)


def connect() -> psycopg.Connection:
    return psycopg.connect(DATABASE_URL, connect_timeout=2, row_factory=dict_row)


def database_reachable() -> bool:
    """True when the database answers a trivial query within two seconds."""
    try:
        with connect() as conn:
            conn.execute("SELECT 1")
        return True
    except psycopg.Error:
        return False


def parse_bbox(bbox: str | None) -> tuple[float, float, float, float] | None:
    """'min_lon,min_lat,max_lon,max_lat' in EPSG:4326, or None for no filter.

    Raises ValueError with a readable reason when the box is malformed.
    """
    if bbox is None or bbox.strip() == "":
        return None
    parts = bbox.split(",")
    if len(parts) != 4:
        raise ValueError("bbox needs four numbers: min_lon,min_lat,max_lon,max_lat")
    try:
        min_lon, min_lat, max_lon, max_lat = (float(p) for p in parts)
    except ValueError:
        raise ValueError("bbox values must be numbers") from None
    if not (-180 <= min_lon < max_lon <= 180 and -90 <= min_lat < max_lat <= 90):
        raise ValueError("bbox must be min_lon < max_lon and min_lat < max_lat within WGS84")
    return min_lon, min_lat, max_lon, max_lat


def json_value(value):
    """Database values that JSON does not carry as such."""
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, datetime):
        return value.isoformat()
    return value


SPAN_PROPERTIES = (
    "span_id", "line_id", "tower_a", "tower_b", "voltage_kv",
    "criticality", "criticality_simulated",
    "water_share", "wet_ground", "radar_visible", "walk_min_from_road", "visit_cost_eur",
    "next_free_pass_at", "next_free_pass_mission", "simulated",
)

SPANS_SQL = f"""
    SELECT {", ".join(SPAN_PROPERTIES)},
           ST_AsGeoJSON(ST_Transform(geom, 4326), 6)::json AS geometry
    FROM span
    WHERE %(bbox)s::boolean IS FALSE
       OR ST_Intersects(geom, ST_Transform(
              ST_MakeEnvelope(%(min_lon)s, %(min_lat)s, %(max_lon)s, %(max_lat)s, 4326), 3067))
    ORDER BY span_id
"""


STATES = ("explained", "unexplained", "unchecked")
QUEUES = ("maintenance", "hybrid", "none")

REJECTION_TEXT = {
    "wider_than_declared": "the change is wider than declared",
    "before_declaration": "the change began before the declaration",
    "different_kind": "the change is of another kind than declared",
}


def event_reason(state: str, exp_kind: str | None, rejected: list[str]) -> str:
    """One deterministic sentence: why the event is in the state it is."""
    if state == "explained":
        return f"Explained by {exp_kind.replace('_', ' ')}" if exp_kind else "Explained"
    if state == "unchecked":
        if exp_kind:
            return f"Unchecked: {exp_kind.replace('_', ' ')} disturbs the measurement"
        return "Unchecked: the check could not run"
    if rejected:
        reasons = ", ".join(REJECTION_TEXT.get(r, r.replace("_", " ")) for r in rejected)
        kind = exp_kind.replace("_", " ") if exp_kind else "the explainer"
        return f"Not explained: {kind} rejected, {reasons}"
    return "No explainer covers the change"


EVENT_SQL = """
    SELECT e.event_id, e.span_id, e.obs_id, e.layer, e.state, e.exp_id, x.kind AS exp_kind,
           e.explanation_rejected, e.p, e.score, e.queue, e.level, e.recommended_action,
           e.action_costs, e.wait_free_until, e.wait_delay_h, e.created_at, e.simulated,
           e.first_seen_at, e.last_pass_at, e.passes_agreeing,
           s.criticality, s.criticality_simulated, s.next_free_pass_at, s.next_free_pass_mission,
           o.source AS obs_source, o.t_end AS obs_t_end, o.magnitude, o.area_m2,
           round((extract(epoch FROM now() - o.t_end) / 3600)::numeric, 1) AS data_age_h,
           la.action AS latest_action, la.set_by AS latest_action_by, la.set_at AS latest_action_at,
           lo.order_id AS latest_order_id
    FROM event e
    JOIN span s USING (span_id)
    LEFT JOIN observation o ON o.obs_id = e.obs_id
    LEFT JOIN explainer x ON x.exp_id = e.exp_id
    LEFT JOIN LATERAL (
        SELECT a.action, a.set_by, a.set_at FROM action a
        WHERE a.event_id = e.event_id ORDER BY a.set_at DESC, a.action_id DESC LIMIT 1
    ) la ON true
    LEFT JOIN LATERAL (
        SELECT o.order_id FROM image_order o WHERE o.event_id = e.event_id ORDER BY o.created_at DESC, o.order_id DESC LIMIT 1
    ) lo ON true
"""


# The decisions that take a finding out of the queue until the change begins again: "nothing there" (a false
# alarm, T38) and "no action: known site" (the site's accepted state, not a false alarm, T56).
SETTLING_ACTIONS = ("dismiss", "accept")


def changed_since_dismissed(row: dict) -> bool:
    """A person dismissed the finding or accepted the site as known, and the engine has seen the change begin again
    after that."""
    return (row.get("latest_action") in SETTLING_ACTIONS and row.get("first_seen_at") is not None
            and row.get("latest_action_at") is not None and row["first_seen_at"] > row["latest_action_at"])


def event_json(row: dict) -> dict:
    out = {key: json_value(value) for key, value in row.items()}
    out["changed_since_dismissed"] = changed_since_dismissed(row)
    out["reason"] = event_reason(row["state"], row["exp_kind"], row["explanation_rejected"] or [])
    costs = row["action_costs"] or {}
    chosen = costs.get(row["recommended_action"]) if row["recommended_action"] else None
    out["price_eur"] = chosen.get("eur") if chosen else None
    out["delay_h"] = chosen.get("delay_h") if chosen else None
    return out


def query(sql: str, params: dict | None = None) -> list[dict]:
    try:
        with connect() as conn:
            return conn.execute(sql, params or {}).fetchall()
    except psycopg.OperationalError:
        raise HTTPException(status_code=503, detail="database unavailable") from None


@app.get("/events")
def events(
    state: str | None = Query(None, description="explained, unexplained or unchecked"),
    queue: str | None = Query(None, description="maintenance, hybrid or none"),
    since: datetime | None = Query(None, description="only events created after this time"),
) -> list[dict]:
    """Events, newest first, each with its reason and data age."""
    if state is not None and state not in STATES:
        raise HTTPException(status_code=400, detail=f"state must be one of {', '.join(STATES)}")
    if queue is not None and queue not in QUEUES:
        raise HTTPException(status_code=400, detail=f"queue must be one of {', '.join(QUEUES)}")
    rows = query(
        EVENT_SQL + """
        WHERE (%(state)s::text IS NULL OR e.state = %(state)s)
          AND (%(queue)s::text IS NULL OR e.queue = %(queue)s)
          AND (%(since)s::timestamptz IS NULL OR e.created_at > %(since)s)
        ORDER BY e.created_at DESC, e.event_id DESC
        """,
        {"state": state, "queue": queue, "since": since},
    )
    return [event_json(r) for r in rows]


# The order of each queue (architecture.md, the engine): the hybrid queue by score, the maintenance
# queue by the span's consequence times how unlikely the change is to be noise.
QUEUE_ORDER = {
    "hybrid": "e.score DESC NULLS LAST, e.event_id",
    "maintenance": "s.criticality * (1 - coalesce(e.p, 1)) DESC, e.event_id",
}


LEVELS = ("normal", "disturbance", "exceptional")


def current_level() -> str:
    rows = query("SELECT level FROM readiness ORDER BY set_at DESC, readiness_id DESC LIMIT 1")
    return rows[0]["level"] if rows else "normal"


def queue_list(name: str, level: str | None = None) -> list[dict]:
    """The queue in the engine's order. Each item says whether it fits the queue's weekly capacity at
    `level` (the current level when none is given): the ?level= preview. The engine re-scores the events
    under a new level on its next run; the preview does not imitate that, it shows the capacity cut."""
    if level is not None and level not in LEVELS:
        raise HTTPException(status_code=400, detail=f"level must be one of {', '.join(LEVELS)}")
    level = level or current_level()
    # A finding a person dismissed ("nothing there") or accepted as a known site leaves the queue; it stays in
    # /events and the log. It comes back when the engine has seen the change begin again after the decision
    # (Petri, 28.11., T56): first_seen_at later than the decision, marked "changed since".
    rows = query(
        EVENT_SQL + f""" WHERE e.queue = %(queue)s
              AND (la.action IS NULL OR la.action NOT IN ('dismiss', 'accept') OR e.first_seen_at > la.set_at)
            ORDER BY {QUEUE_ORDER[name]}""",
        {"queue": name},
    )
    cap_rows = query(f"SELECT capacity_{name} AS capacity FROM cost_params WHERE level = %(level)s", {"level": level})
    capacity = cap_rows[0]["capacity"] if cap_rows else None
    out = []
    for i, r in enumerate(rows):
        item = event_json(r)
        item["preview_level"] = level
        item["capacity"] = capacity
        item["within_capacity"] = None if capacity is None else i < capacity
        out.append(item)
    return out


@app.get("/queue/maintenance")
def queue_maintenance(level: str | None = Query(None, description="preview at normal, disturbance or exceptional")) -> list[dict]:
    """The maintenance queue in order, each with its reason, data age, recommended action and price."""
    return queue_list("maintenance", level)


@app.get("/queue/hybrid")
def queue_hybrid(level: str | None = Query(None, description="preview at normal, disturbance or exceptional")) -> list[dict]:
    """The hybrid queue in order, each with its reason, data age, recommended action and price."""
    return queue_list("hybrid", level)


def geojson(column: str) -> str:
    return f"ST_AsGeoJSON(ST_Transform({column}, 4326), 6)::json"


@app.get("/events/{event_id}")
def event_detail(event_id: int) -> dict:
    """The reasoning: the measurement, the explainers considered and why one was rejected, p, score,
    data age, the options with their prices and delays, the field reports and the ledger link."""
    rows = query(EVENT_SQL + " WHERE e.event_id = %(id)s", {"id": event_id})
    if not rows:
        raise HTTPException(status_code=404, detail="no such event")
    event = event_json(rows[0])

    span = query(
        f"""
        SELECT span_id, line_id, tower_a, tower_b, voltage_kv, criticality, criticality_simulated,
               water_share, wet_ground, radar_visible, walk_min_from_road, visit_cost_eur,
               next_free_pass_at, next_free_pass_mission, simulated,
               {geojson('geom')} AS geom, {geojson('corridor_geom')} AS corridor,
               {geojson('reference_geom')} AS reference
        FROM span WHERE span_id = %(span)s
        """,
        {"span": event["span_id"]},
    )[0]

    observation = None
    if event["obs_id"] is not None:
        obs = query(
            f"""
            SELECT obs_id, layer, source, t_start, t_end, magnitude, area_m2, simulated,
                   {geojson('geom')} AS geom
            FROM observation WHERE obs_id = %(obs)s
            """,
            {"obs": event["obs_id"]},
        )
        observation = {k: json_value(v) for k, v in obs[0].items()} if obs else None

    # Every explainer that touches the span's corridor or the observed change, so the reasoning shows
    # what was considered, not only what won.
    explainers = query(
        f"""
        SELECT x.exp_id, x.kind, x.source, x.valid_from, x.valid_to, x.simulated,
               {geojson('x.geom')} AS geom,
               CASE WHEN x.exp_id = %(exp)s AND %(state)s = 'explained' THEN 'explains'
                    WHEN x.exp_id = %(exp)s AND %(state)s = 'unchecked' THEN 'disturbs'
                    WHEN x.exp_id = %(exp)s THEN 'rejected'
                    ELSE 'nearby' END AS role
        FROM explainer x, span s
        LEFT JOIN observation o ON o.obs_id = %(obs)s
        WHERE s.span_id = %(span)s
          AND (x.exp_id = %(exp)s
               OR ST_Intersects(x.geom, coalesce(s.corridor_geom, ST_Buffer(s.geom, 30)))
               OR (o.geom IS NOT NULL AND ST_DWithin(x.geom, o.geom, 10)))
        ORDER BY (x.exp_id = %(exp)s) DESC NULLS LAST, x.valid_from DESC NULLS LAST
        """,
        {"exp": event["exp_id"], "state": event["state"], "obs": event["obs_id"], "span": event["span_id"]},
    )

    reports = query(
        """
        SELECT report_id, client_id, tower_id, result, note, position_source, position_quality,
               reported_at, received_at, simulated
        FROM field_report WHERE event_id = %(id)s ORDER BY reported_at
        """,
        {"id": event_id},
    )

    # What every source last said about this span, so the reasoning shows whether a second source
    # (the radar) agrees with the one that raised the event.
    sources = query(
        """
        SELECT DISTINCT ON (source) obs_id, layer, source, t_start, t_end, magnitude, area_m2, simulated,
               round((extract(epoch FROM now() - t_end) / 3600)::numeric, 1) AS data_age_h
        FROM observation WHERE span_id = %(span)s
        ORDER BY source, t_end DESC, obs_id DESC
        """,
        {"span": event["span_id"]},
    )

    # The before and after images (decision T36): metadata here, the PNG from its own address, so the
    # reasoning stays light. Corners run top-left, top-right, bottom-right, bottom-left, as MapLibre's
    # image source wants them, each transformed from the EPSG:3067 footprint.
    images = query(
        """
        SELECT i.kind, i.role, i.source, i.taken_from, i.taken_to, i.width_px, i.height_px,
               i.png_sha256, i.attribution, i.simulated,
               json_build_array(
                   json_build_array(ST_X(tl), ST_Y(tl)), json_build_array(ST_X(tr), ST_Y(tr)),
                   json_build_array(ST_X(br), ST_Y(br)), json_build_array(ST_X(bl), ST_Y(bl))) AS corners
        FROM event_image i,
             LATERAL (SELECT ST_XMin(i.bounds) AS x0, ST_YMin(i.bounds) AS y0,
                             ST_XMax(i.bounds) AS x1, ST_YMax(i.bounds) AS y1) b,
             LATERAL (SELECT ST_Transform(ST_SetSRID(ST_MakePoint(b.x0, b.y1), 3067), 4326) AS tl,
                             ST_Transform(ST_SetSRID(ST_MakePoint(b.x1, b.y1), 3067), 4326) AS tr,
                             ST_Transform(ST_SetSRID(ST_MakePoint(b.x1, b.y0), 3067), 4326) AS br,
                             ST_Transform(ST_SetSRID(ST_MakePoint(b.x0, b.y0), 3067), 4326) AS bl) c
        WHERE i.event_id = %(id)s
        ORDER BY i.kind, i.role DESC
        """,
        {"id": event_id},
    )

    actions = query(
        """
        SELECT a.action_id, a.action, a.set_by, a.set_at, a.reason, a.level, a.simulated, l.seq AS ledger_seq
        FROM action a
        LEFT JOIN ledger l ON l.kind = 'action' AND l.ref_id = a.action_id::text
        WHERE a.event_id = %(id)s ORDER BY a.set_at DESC, a.action_id DESC
        """,
        {"id": event_id},
    )

    link = query(
        """
        SELECT seq, hash, created_at FROM ledger
        WHERE kind = 'event' AND ref_id = %(ref)s ORDER BY seq DESC LIMIT 1
        """,
        {"ref": str(event_id)},
    )

    return {
        "event": event,
        "span": {k: json_value(v) for k, v in span.items()},
        "observation": observation,
        "explainers": [{k: json_value(v) for k, v in x.items()} for x in explainers],
        "field_reports": [{k: json_value(v) for k, v in r.items()} for r in reports],
        "actions": [{k: json_value(v) for k, v in r.items()} for r in actions],
        "image_orders": get_image_orders(event_id),
        "sources": [{k: json_value(v) for k, v in r.items()} for r in sources],
        "images": [
            {**{k: json_value(v) for k, v in r.items()},
             "url": f"/events/{event_id}/image/{r['kind']}/{r['role']}.png"}
            for r in images
        ],
        "ledger": {k: json_value(v) for k, v in link[0].items()} if link else None,
        "site_watch": SITE_WATCH,
    }


# The engine's site watch (engine/src/ggengine/rowstate.py, decision T56): after a person's decision, or the summer
# when there is none, every free Sentinel-1 pass compares the persistent metal in the right-of-way with that accepted
# state. A pixel is metal when bright on PERSIST_NEED of its latest PERSIST_WINDOW passes; the site is raised again
# when at least MIN_NEW_PX more 10 m pixels are metal on MIN_WATCH_ORBITS orbits at their newest pass. Kept here so the
# control room can say the threshold; the engine's values are the truth, and this mirrors them.
SITE_WATCH = {"min_new_px": 3, "pixel_m2": 100, "min_new_m2": 300, "min_orbits": 2, "persist_need": 3,
              "persist_window": 4, "accepted_days_after_decision": 30}


class ActionIn(BaseModel):
    action: Literal["route", "order_image", "dispatch", "wait_free", "dismiss", "accept"]
    set_by: str = Field(min_length=1, max_length=80, pattern=r"\S")
    reason: str | None = Field(None, max_length=2000)

    @model_validator(mode="after")
    def dismissal_has_a_reason(self) -> "ActionIn":
        # Decision T38: "nothing there" is always said with why; the false alarm rate is counted from these.
        if self.action == "dismiss" and not (self.reason or "").strip():
            raise ValueError("a dismissal needs a reason")
        return self


@app.post("/events/{event_id}/action", status_code=201)
def post_action(event_id: int, body: ActionIn) -> dict:
    """A person's decision for an event, appended to `action` and chained in the ledger. It is decided
    under the readiness level in force now; a changed mind is a new action."""
    try:
        with connect() as conn:
            with conn.transaction():
                event = conn.execute(
                    "SELECT simulated FROM event WHERE event_id = %(id)s", {"id": event_id}
                ).fetchone()
                if not event:
                    raise HTTPException(status_code=404, detail="no such event")
                row = conn.execute(
                    """
                    INSERT INTO action (event_id, action, set_by, reason, level, simulated)
                    VALUES (%(id)s, %(action)s, %(set_by)s, %(reason)s,
                            coalesce((SELECT level FROM readiness ORDER BY set_at DESC, readiness_id DESC LIMIT 1), 'normal'),
                            %(simulated)s)
                    RETURNING action_id, event_id, action, set_by, set_at, reason, level, simulated
                    """,
                    {"id": event_id, "action": body.action, "set_by": body.set_by.strip(),
                     "reason": (body.reason or "").strip() or None, "simulated": event["simulated"]},
                ).fetchone()
                seq = conn.execute(
                    "SELECT seq FROM ledger WHERE kind = 'action' AND ref_id = %(r)s", {"r": str(row["action_id"])}
                ).fetchone()
    except psycopg.errors.CheckViolation:
        raise HTTPException(status_code=422, detail="the action is outside the contract") from None
    except psycopg.OperationalError:
        raise HTTPException(status_code=503, detail="database unavailable") from None
    return {**{k: json_value(v) for k, v in row.items()}, "ledger_seq": seq["seq"] if seq else None}


# ---- Paid images: the ICEYE mock adapter (backlog P-18) -------------------------------------------

# ICEYE's tiers from architecture.md ("How a paid ICEYE image is ordered"): approval after about 20 min;
# COMMERCIAL acquires in a window of at least 24 h whose target is fixed at least 12 h ahead and delivers 3 h
# after the acquisition; Tactical Access needs a subscription. The event's action_costs may carry the
# engine's own numbers for the tier (approval_min, earliest_h, window_h, delivery_h); these are the fallback.
ICEYE_DEFAULTS = {"approval_min": 20.0, "earliest_h": 12.0, "window_h": 24.0, "delivery_h": 3.0}
ICEYE_SPEEDUP = float(os.environ.get("ICEYE_MOCK_SPEEDUP", "60") or 60)
TACTICAL_REJECTION = "No Tactical Access subscription: the operator or an authority would need one with ICEYE."


def order_status(row: dict, now: datetime) -> dict:
    """The order's state at `now` from its plan: created, then active or rejected, then fulfilled."""
    elapsed = (now - row["created_at"]).total_seconds()
    steps = [("created", 0.0)]
    if row["outcome"] == "rejected":
        steps.append(("rejected", row["approve_after_s"]))
    else:
        steps += [("active", row["approve_after_s"]), ("acquired", row["acquire_after_s"]),
                  ("fulfilled", row["deliver_after_s"])]
    status = "created"
    timeline = []
    for name, after in steps:
        at = row["created_at"].timestamp() + after
        reached = elapsed >= after
        if reached:
            status = name
        timeline.append({"step": name, "at": datetime.fromtimestamp(at, tz=row["created_at"].tzinfo).isoformat(),
                         "reached": reached})
    # "acquired" is a step on the way, not one of ICEYE's task states: the task stays ACTIVE until FULFILLED.
    api_status = "active" if status == "acquired" else status
    return {"status": api_status, "imaged": status in ("acquired", "fulfilled"), "timeline": timeline}


ORDER_SQL = """
    SELECT o.order_id, o.event_id, o.action_id, o.tier, o.provider, o.radius_m, o.created_at, o.speedup,
           o.approve_after_s, o.acquire_after_s, o.deliver_after_s, o.window_start, o.window_end,
           o.outcome, o.rejected_reason, o.simulated, a.set_by, l.seq AS ledger_seq
    FROM image_order o
    JOIN action a ON a.action_id = o.action_id
    LEFT JOIN ledger l ON l.kind = 'action' AND l.ref_id = o.action_id::text
"""


def order_json(row: dict, now: datetime) -> dict:
    out = {k: json_value(v) for k, v in row.items()}
    out.update(order_status(row, now))
    return out


class ImageOrderIn(BaseModel):
    tier: Literal["commercial", "tactical_access"]
    set_by: str = Field(min_length=1, max_length=80, pattern=r"\S")
    reason: str | None = Field(None, max_length=2000)


@app.post("/events/{event_id}/image-orders", status_code=201)
def post_image_order(event_id: int, body: ImageOrderIn) -> dict:
    """Order a paid image for an event through the mock adapter: an `order_image` action (chained in the
    ledger) and an order whose state follows ICEYE's state machine on an accelerated clock, simulated."""
    try:
        with connect() as conn:
            with conn.transaction():
                ev = conn.execute(
                    """
                    SELECT e.simulated, e.action_costs, ST_LineInterpolatePoint(s.geom, 0.5) AS target,
                           greatest(250, round(ST_Length(s.geom) / 2 + 100))::integer AS radius_m
                    FROM event e JOIN span s USING (span_id) WHERE e.event_id = %(id)s
                    """,
                    {"id": event_id},
                ).fetchone()
                if not ev:
                    raise HTTPException(status_code=404, detail="no such event")
                costs = ev["action_costs"] or {}
                tier_costs = costs.get("image" if body.tier == "commercial" else "image_urgent") or {}
                p = {k: float(tier_costs.get(k) or v) for k, v in ICEYE_DEFAULTS.items()}
                approve_s = p["approval_min"] * 60 / ICEYE_SPEEDUP
                if body.tier == "tactical_access" and not tier_costs.get("available", False):
                    outcome, reason, acquire_s, deliver_s, w0, w1 = "rejected", TACTICAL_REJECTION, None, None, None, None
                else:
                    outcome, reason = "active", None
                    # Acquisition in the middle of the window, which opens at the earliest commitment time.
                    acquire_h = p["earliest_h"] + p["window_h"] / 2
                    acquire_s = acquire_h * 3600 / ICEYE_SPEEDUP
                    deliver_s = acquire_s + p["delivery_h"] * 3600 / ICEYE_SPEEDUP
                    w0, w1 = p["earliest_h"], p["earliest_h"] + p["window_h"]
                action = conn.execute(
                    """
                    INSERT INTO action (event_id, action, set_by, reason, level, simulated)
                    VALUES (%(id)s, 'order_image', %(by)s, %(reason)s,
                            coalesce((SELECT level FROM readiness ORDER BY set_at DESC, readiness_id DESC LIMIT 1), 'normal'),
                            %(sim)s)
                    RETURNING action_id
                    """,
                    {"id": event_id, "by": body.set_by.strip(),
                     "reason": (body.reason or "").strip() or f"ICEYE {body.tier.replace('_', ' ')} image ordered",
                     "sim": ev["simulated"]},
                ).fetchone()
                row = conn.execute(
                    """
                    INSERT INTO image_order (event_id, action_id, tier, target, radius_m, speedup, approve_after_s,
                                             acquire_after_s, deliver_after_s, window_start, window_end, outcome,
                                             rejected_reason)
                    VALUES (%(id)s, %(action)s, %(tier)s, %(target)s, %(radius)s, %(speedup)s, %(approve)s,
                            %(acquire)s, %(deliver)s,
                            CASE WHEN %(w0)s::float IS NULL THEN NULL ELSE now() + make_interval(secs => %(w0)s::float * 3600) END,
                            CASE WHEN %(w1)s::float IS NULL THEN NULL ELSE now() + make_interval(secs => %(w1)s::float * 3600) END,
                            %(outcome)s, %(reason)s)
                    RETURNING order_id
                    """,
                    {"id": event_id, "action": action["action_id"], "tier": body.tier, "target": ev["target"],
                     "radius": ev["radius_m"], "speedup": ICEYE_SPEEDUP, "approve": approve_s, "acquire": acquire_s,
                     "deliver": deliver_s, "w0": w0, "w1": w1, "outcome": outcome, "reason": reason},
                ).fetchone()
                full = conn.execute(ORDER_SQL + " WHERE o.order_id = %(o)s", {"o": row["order_id"]}).fetchone()
                now = conn.execute("SELECT now() AS now").fetchone()["now"]
    except psycopg.OperationalError:
        raise HTTPException(status_code=503, detail="database unavailable") from None
    return order_json(full, now)


@app.get("/events/{event_id}/image-orders")
def get_image_orders(event_id: int) -> list[dict]:
    """The event's image orders, newest first, each with its state now."""
    rows = query(ORDER_SQL + " WHERE o.event_id = %(id)s ORDER BY o.created_at DESC, o.order_id DESC", {"id": event_id})
    now = datetime.now(tz=rows[0]["created_at"].tzinfo) if rows else None
    return [order_json(r, now) for r in rows]


# ---- The field ---------------------------------------------------------------------------------

TASK_SQL = f"""
    SELECT e.event_id, e.span_id, e.state, e.queue, e.recommended_action, e.explanation_rejected,
           e.simulated, x.kind AS exp_kind, o.area_m2,
           la.action AS latest_action, la.set_by AS latest_action_by, la.set_at AS latest_action_at,
           s.tower_a, s.tower_b, s.walk_min_from_road, s.wet_ground,
           {geojson('s.geom')} AS span_geom,
           {geojson('o.geom')} AS change_geom,
           {geojson('ta.geom')} AS tower_a_geom,
           {geojson('tb.geom')} AS tower_b_geom
    FROM event e
    JOIN span s USING (span_id)
    JOIN tower ta ON ta.tower_id = s.tower_a
    JOIN tower tb ON tb.tower_id = s.tower_b
    LEFT JOIN observation o ON o.obs_id = e.obs_id
    LEFT JOIN explainer x ON x.exp_id = e.exp_id
    LEFT JOIN LATERAL (
        SELECT a.action, a.set_by, a.set_at FROM action a
        WHERE a.event_id = e.event_id ORDER BY a.set_at DESC, a.action_id DESC LIMIT 1
    ) la ON true
"""


def task_text(row: dict) -> str:
    """What the engineer checks, from a fixed template (no language model)."""
    area = f"about {row['area_m2'] / 10000:.2f} ha of" if row.get("area_m2") else "a"
    text = f"Satellite shows {area} changed ground between towers {row['tower_a']} and {row['tower_b']}."
    if row.get("explanation_rejected"):
        text += " A declaration exists but does not cover it."
    else:
        text += " Nothing on record explains it."
    return text + " Check for felling, earthworks, a new road or a structure, and photograph the tower bases."


@app.get("/tasks")
def tasks() -> list[dict]:
    """The field engineer's tasks: the events whose latest action is route or dispatch, each with only
    the place, the towers and what to check. A crew sent now comes before one added to a route."""
    rows = query(
        TASK_SQL + """
        WHERE la.action IN ('dispatch', 'route')
        ORDER BY (la.action = 'dispatch') DESC, la.set_at, e.event_id
        """
    )
    return [
        {
            "event_id": r["event_id"], "span_id": r["span_id"], "simulated": r["simulated"],
            "tower_a": r["tower_a"], "tower_b": r["tower_b"],
            "tower_a_lonlat": r["tower_a_geom"]["coordinates"], "tower_b_lonlat": r["tower_b_geom"]["coordinates"],
            "span_geom": r["span_geom"], "change_geom": r["change_geom"],
            "area_m2": r["area_m2"], "walk_min_from_road": json_value(r["walk_min_from_road"]),
            "wet_ground": r["wet_ground"], "check": task_text(r),
            "action": r["latest_action"], "sent_by": r["latest_action_by"],
            "sent_at": json_value(r["latest_action_at"]),
        }
        for r in rows
    ]


class PositionQuality(BaseModel):
    source: str | None = None
    accuracy_m: float | None = Field(None, ge=0)
    osnma: Literal["verified", "failed", "unknown"] | None = None


class FieldReportIn(BaseModel):
    client_id: UUID
    event_id: int
    tower_id: str | None = None
    result: Literal["confirmed", "rejected", "no_access"]
    note: str | None = Field(None, max_length=2000)
    position_source: Literal["tower_number", "galileo", "gnss", "simulated"]
    position_quality: PositionQuality | None = None
    lon: float | None = Field(None, ge=-180, le=180)
    lat: float | None = Field(None, ge=-90, le=90)
    reported_at: datetime
    simulated: bool = False


REPORT_COLUMNS = (
    "report_id, client_id, event_id, tower_id, result, note, position_source, position_quality, "
    "reported_at, received_at, simulated"
)


@app.post("/reports")
def post_report(report: FieldReportIn, response: Response) -> dict:
    """A field confirmation. Idempotent by client_id: an offline phone may send the same report
    again after a sync, and it is stored once (201 the first time, 200 after)."""
    quality = report.position_quality.model_dump(exclude_none=True) if report.position_quality else None
    has_point = report.lon is not None and report.lat is not None
    try:
        with connect() as conn:
            with conn.transaction():
                inserted = conn.execute(
                    f"""
                    INSERT INTO field_report (client_id, event_id, tower_id, result, note, geom,
                                              position_source, position_quality, reported_at, simulated)
                    VALUES (%(client_id)s, %(event_id)s, %(tower_id)s, %(result)s, %(note)s,
                            CASE WHEN %(has_point)s THEN ST_Transform(ST_SetSRID(ST_MakePoint(%(lon)s, %(lat)s), 4326), 3067) END,
                            %(position_source)s, %(quality)s::jsonb, %(reported_at)s, %(simulated)s)
                    ON CONFLICT (client_id) DO NOTHING
                    RETURNING {REPORT_COLUMNS}
                    """,
                    {**report.model_dump(), "quality": json.dumps(quality) if quality else None,
                     "has_point": has_point},
                ).fetchone()
                if inserted:
                    response.status_code = 201
                    return {k: json_value(v) for k, v in inserted.items()}
                existing = conn.execute(
                    f"SELECT {REPORT_COLUMNS} FROM field_report WHERE client_id = %(c)s", {"c": report.client_id}
                ).fetchone()
                if existing["event_id"] != report.event_id:
                    raise HTTPException(status_code=409, detail="client_id already used for another event")
                return {k: json_value(v) for k, v in existing.items()}
    except psycopg.errors.ForeignKeyViolation:
        raise HTTPException(status_code=422, detail="unknown event or tower") from None
    except psycopg.OperationalError:
        raise HTTPException(status_code=503, detail="database unavailable") from None


IMAGE_KINDS = Literal["true_colour", "radar_vh", "change", "false_colour", "scene_true_colour", "orthophoto",
                      "superres_sim"]


@app.get("/events/{event_id}/image/{kind}/{role}.png")
def event_image(event_id: int, kind: IMAGE_KINDS, role: Literal["before", "after"],
                request: Request) -> Response:
    """One of an event's before and after images, as stored by the engine. Its SHA-256 is the ETag."""
    rows = query(
        "SELECT png, png_sha256 FROM event_image WHERE event_id = %(id)s AND kind = %(kind)s AND role = %(role)s",
        {"id": event_id, "kind": kind, "role": role},
    )
    if not rows:
        raise HTTPException(status_code=404, detail="no such image")
    etag = f'"{rows[0]["png_sha256"]}"'
    headers = {"ETag": etag, "Cache-Control": "private, max-age=3600"}
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=headers)
    return Response(content=bytes(rows[0]["png"]), media_type="image/png", headers=headers)


# The explanation rate (decision T32): the share of the changes near the line that the registers
# explain, said as two numbers. Counted over the real events whose check could run (unchecked ones say
# nothing either way); seed rows are left out. The operator's own project is the Metsäkeskus
# declarations with purpose code 5 (land-use change), as the engine writes it into explainer.version.
STATS_SQL = """
    WITH e AS (
        SELECT ev.event_id, ev.state, coalesce(o.area_m2, 0) AS area_m2,
               x.exp_id IS NOT NULL AND ev.state = 'explained' AS explained,
               coalesce(x.simulated, false) AS by_simulated,
               coalesce(x.version LIKE 'purpose-5 %%', false) AS by_operator_project
        FROM event ev
        LEFT JOIN observation o ON o.obs_id = ev.obs_id
        LEFT JOIN explainer x ON x.exp_id = ev.exp_id
        WHERE NOT ev.simulated AND ev.state IN ('explained', 'unexplained')
    )
    SELECT count(*) AS events,
           coalesce(sum(area_m2), 0) AS area_m2,
           count(*) FILTER (WHERE explained AND NOT by_simulated) AS ev_open,
           coalesce(sum(area_m2) FILTER (WHERE explained AND NOT by_simulated), 0) AS area_open,
           count(*) FILTER (WHERE explained AND NOT by_simulated AND NOT by_operator_project) AS ev_open_wo,
           coalesce(sum(area_m2) FILTER (WHERE explained AND NOT by_simulated AND NOT by_operator_project), 0) AS area_open_wo,
           count(*) FILTER (WHERE explained) AS ev_with_sim,
           coalesce(sum(area_m2) FILTER (WHERE explained), 0) AS area_with_sim,
           (SELECT count(*) FROM event WHERE NOT simulated AND state = 'unchecked') AS unchecked
    FROM e
"""


def share(part, whole):
    return round(float(part) / float(whole), 3) if whole else None


@app.get("/stats/explained")
def stats_explained() -> dict:
    """The explanation rate as two numbers (T32): all open data, and without the grid company's own
    project; by changed area and by event, with the sample and how it was measured."""
    r = query(STATS_SQL)[0]
    return {
        "all_open_data": {"area_share": share(r["area_open"], r["area_m2"]), "event_share": share(r["ev_open"], r["events"])},
        "without_operator_project": {"area_share": share(r["area_open_wo"], r["area_m2"]),
                                     "event_share": share(r["ev_open_wo"], r["events"])},
        "with_simulated_worklist": {"area_share": share(r["area_with_sim"], r["area_m2"]),
                                    "event_share": share(r["ev_with_sim"], r["events"]), "simulated": True},
        "sample": {"events": r["events"], "changed_ha": round(float(r["area_m2"]) / 10000, 2), "unchecked_left_out": r["unchecked"]},
        "how": ("Real events whose check could run (explained or unexplained), seed rows left out. An event counts as "
                "explained when the engine matched it to an explainer that held. Open data: every explainer that is not "
                "simulated. Without the operator's project: Metsakeskus declarations with purpose code 5 (land-use change) "
                "do not count. The simulated work list is reported separately and never as a measured number."),
    }


# ---- The cost (contract: GET /cost) -------------------------------------------------------------

# The defaults say where they come from; every one is an estimate until the operator gives its own.
COST_DEFAULTS = {
    "findings_per_100km_year": 18.0,  # decision P8: cases left for a person in an ordinary year on the demo line
    "image_settles_share": 0.7,       # q of the imagery rule (data/cost_params.json)
    "grid_km": 15000.0,               # Fingrid's transmission grid, about 15,000 km (decision T36)
}


def cost_model(findings_per_100km_year: float, image_eur: float, visit_eur: float, q: float,
               desk_share: float = 0.0, wait_free_share: float = 0.0, route_share: float = 0.0,
               route_eur: float = 0.0) -> dict:
    """The cost of what reaches a person, per km and year. The free satellite screen and the registers cost
    nothing. Of the findings left for a person, a share is settled at the desk (the comparison, "nothing
    there") and a share by waiting for the next free pass, both at no cost; a share goes on a planned
    maintenance route at the route price; the rest by the imagery rule of architecture.md with one finding
    per image (n = 1): an image first if i < q * k, then a crew for the share it does not settle; else a crew."""
    if min(desk_share, wait_free_share, route_share) < 0 or desk_share + wait_free_share + route_share > 1 + 1e-9:
        raise ValueError("the shares must be between 0 and 1 and add up to at most 1")
    image_first = image_eur < q * visit_eur
    paid = image_eur + (1 - q) * visit_eur if image_first else visit_eur
    rest = max(0.0, 1 - desk_share - wait_free_share - route_share)
    per_finding = route_share * route_eur + rest * paid
    per_km_year = findings_per_100km_year / 100 * per_finding
    worst = findings_per_100km_year / 100 * paid
    return {"image_first": image_first, "paid_path_eur": round(paid, 2), "paid_share": round(rest, 3),
            "per_finding_eur": round(per_finding, 2), "per_km_year_eur": round(per_km_year, 2),
            "per_100km_year_eur": round(per_km_year * 100, 2), "worst_case_per_km_year_eur": round(worst, 2)}


@app.get("/cost")
def cost(
    level: str | None = Query(None, description="normal, disturbance or exceptional (the current level when none)"),
    findings_per_100km_year: float = Query(COST_DEFAULTS["findings_per_100km_year"], ge=0, le=10000),
    image_settles_share: float = Query(COST_DEFAULTS["image_settles_share"], ge=0, le=1),
    image_eur: float | None = Query(None, ge=0),
    visit_eur: float | None = Query(None, ge=0),
    grid_km: float = Query(COST_DEFAULTS["grid_km"], gt=0),
    desk_share: float = Query(0.0, ge=0, le=1, description="settled at the desk at no cost"),
    wait_free_share: float = Query(0.0, ge=0, le=1, description="settled by the next free pass at no cost"),
    route_share: float = Query(0.0, ge=0, le=1, description="checked on a planned maintenance route"),
    route_eur: float | None = Query(None, ge=0),
) -> dict:
    """Cost per km per year with the given parameters; prices default to the level's row of cost_params."""
    if level is not None and level not in LEVELS:
        raise HTTPException(status_code=400, detail=f"level must be one of {', '.join(LEVELS)}")
    level = level or current_level()
    rows = query("SELECT image_eur, visit_dedicated_eur, visit_piggyback_eur, km FROM cost_params WHERE level = %(l)s", {"l": level})
    line_km = query("SELECT round((sum(ST_Length(geom)) / 1000)::numeric, 2) AS km FROM span")[0]["km"]
    row = rows[0] if rows else {}
    i = image_eur if image_eur is not None else json_value(row.get("image_eur"))
    k = visit_eur if visit_eur is not None else json_value(row.get("visit_dedicated_eur"))
    if i is None or k is None:
        raise HTTPException(status_code=409, detail="no prices for this level yet: run the engine's gg-events, or give image_eur and visit_eur")
    r = route_eur if route_eur is not None else json_value(row.get("visit_piggyback_eur"))
    try:
        m = cost_model(findings_per_100km_year, float(i), float(k), image_settles_share,
                       desk_share, wait_free_share, route_share, float(r or 0))
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err)) from None
    line_km = float(line_km or 0)
    return {
        "level": level,
        **m,
        "line_km": line_km,
        "line_year_eur": round(m["per_km_year_eur"] * line_km, 2),
        "grid_km": grid_km,
        "grid_year_eur": round(m["per_km_year_eur"] * grid_km, 2),
        "inputs": {
            "findings_per_100km_year": {"value": findings_per_100km_year, "source": "decision P8 (ordinary year, demo line), an estimate"},
            "image_eur": {"value": float(i), "source": "given" if image_eur is not None else f"cost_params, {level}: an estimate"},
            "visit_eur": {"value": float(k), "source": "given" if visit_eur is not None else f"cost_params, {level}: an estimate"},
            "image_settles_share": {"value": image_settles_share, "source": "q of the imagery rule, an assumption"},
            "free_screen_eur": {"value": 0, "source": "Sentinel-1 and Sentinel-2 are free"},
            "desk_share": {"value": desk_share, "source": "given; 0 is the worst case"},
            "wait_free_share": {"value": wait_free_share, "source": "given; 0 is the worst case"},
            "route_share": {"value": route_share, "source": "given; 0 is the worst case"},
            "route_eur": {"value": float(r or 0), "source": "given" if route_eur is not None else f"cost_params, {level}: an estimate"},
        },
        "how": ("The free screen and the registers explain most changes at no cost; only what stays unexplained "
                "reaches a person. Of those, the shares settled at the desk or by the next free pass cost nothing, the "
                "share on a planned route costs the route price, and the rest an image first when it costs less than q "
                "times a visit (then a crew for what it does not settle), else a crew. Software, staff time and the "
                "operator's own work are not counted."),
    }


@app.get("/log/verify")
def log_verify() -> dict:
    """The ledger's verification: every link recomputed in the database (ledger_verify). first_bad_seq is
    null when the whole chain holds; head is the last good hash."""
    rows = query(
        """
        SELECT v.checked, v.first_bad_seq, v.head,
               (SELECT count(*) FROM ledger) AS links,
               (SELECT max(created_at) FROM ledger) AS last_link_at,
               clock_timestamp() AS verified_at
        FROM ledger_verify() v
        """
    )
    r = rows[0]
    return {
        "ok": r["first_bad_seq"] is None,
        "checked": r["checked"],
        "links": r["links"],
        "first_bad_seq": r["first_bad_seq"],
        "head": r["head"],
        "last_link_at": json_value(r["last_link_at"]),
        "verified_at": json_value(r["verified_at"]),
    }


LEVEL_PARAMS_SQL = """
    SELECT level, miss_eur, explainer_trust, capacity_maintenance, capacity_hybrid,
           visit_dedicated_eur, visit_piggyback_eur, image_eur
    FROM cost_params
"""


@app.get("/readiness")
def readiness() -> dict:
    """The current readiness level, who set it, when and why (normal when no one has set one), and what
    each level means for the decision: the engine's parameters per level from cost_params."""
    rows = query("SELECT level, set_by, set_at, reason FROM readiness ORDER BY set_at DESC, readiness_id DESC LIMIT 1")
    out = ({key: json_value(value) for key, value in rows[0].items()} if rows
           else {"level": "normal", "set_by": None, "set_at": None, "reason": None})
    params = {r["level"]: {k: json_value(v) for k, v in r.items() if k != "level"} for r in query(LEVEL_PARAMS_SQL)}
    out["levels"] = [{"level": lv, **params.get(lv, {})} for lv in LEVELS]
    return out


class ReadinessIn(BaseModel):
    level: Literal["normal", "disturbance", "exceptional"]
    set_by: str = Field(min_length=1, max_length=80, pattern=r"\S")
    reason: str = Field(min_length=1, max_length=2000, pattern=r"\S")


@app.post("/readiness", status_code=201)
def set_readiness(body: ReadinessIn) -> dict:
    """A person sets the readiness level, always with a reason (decision T12: never inferred). The change
    is chained in the ledger; the engine takes the new level on its next run."""
    try:
        with connect() as conn:
            with conn.transaction():
                row = conn.execute(
                    """
                    INSERT INTO readiness (level, set_by, reason) VALUES (%(level)s, %(by)s, %(reason)s)
                    RETURNING readiness_id, level, set_by, set_at, reason
                    """,
                    {"level": body.level, "by": body.set_by.strip(), "reason": body.reason.strip()},
                ).fetchone()
                seq = conn.execute(
                    "SELECT seq FROM ledger WHERE kind = 'readiness' AND ref_id = %(r)s",
                    {"r": str(row["readiness_id"])},
                ).fetchone()
    except psycopg.OperationalError:
        raise HTTPException(status_code=503, detail="database unavailable") from None
    return {**{k: json_value(v) for k, v in row.items()}, "ledger_seq": seq["seq"] if seq else None,
            "note": "The engine re-scores the events under this level on its next run."}


# The box is isolated when it cannot open a connection to the outside. The probe's host comes from the
# environment (HEALTH_PROBE_HOST, host:port); without it the mode is not claimed either way.
HEALTH_PROBE_HOST = os.environ.get("HEALTH_PROBE_HOST", "").strip()
# The code's version on every screen (decision T46): scripts/gg-version, passed by Compose when the stack is built.
GG_VERSION = os.environ.get("GG_VERSION", "").strip() or "unknown"
_probe_cache: dict = {"at": 0.0, "mode": None}


def network_mode() -> str | None:
    if not HEALTH_PROBE_HOST or ":" not in HEALTH_PROBE_HOST:
        return None
    now = time.monotonic()
    if now - _probe_cache["at"] < 20:
        return _probe_cache["mode"]
    host, port = HEALTH_PROBE_HOST.rsplit(":", 1)
    try:
        with socket.create_connection((host, int(port)), timeout=1.5):
            mode = "online"
    except OSError:
        mode = "isolated"
    previous = _probe_cache["mode"]
    _probe_cache.update(at=now, mode=mode)
    if mode == "isolated" and previous != "isolated":
        queue_isolation_alert()
    return mode


# ---- The Kinéis alert when the box turns isolated (decision T49): simulated, no kit is used ----------------
# 16 bytes, the most one Kinéis message carries. The first 11 are the alert's fields, big-endian:
#   0      message type: 1 = the box turned isolated
#   1-4    when, seconds since 1970 (UTC)
#   5      readiness level: 0 normal, 1 disturbance, 2 exceptional
#   6-7    unexplained events open
#   8-9    field tasks waiting for a report
#   10     data age in hours, 255 when older or unknown
# and the last 5 are the first 5 bytes of the ledger head, so a receiver can match the alert to the log; the
# full SHA-256 anchor would take three messages (architecture.md "Still open").
KINEIS_ISOLATED = 1
READINESS_CODE = {"normal": 0, "disturbance": 1, "exceptional": 2}


def kineis_payload(at: datetime, readiness: str | None, unexplained: int, pending: int,
                   data_age_h: float | None, ledger_head: str) -> str:
    """The alert's 16 bytes as lower-case hex."""
    def u16(n: int) -> bytes:
        return max(0, min(0xFFFF, int(n))).to_bytes(2, "big")
    age = 255 if data_age_h is None else max(0, min(255, round(float(data_age_h))))
    fields = (bytes([KINEIS_ISOLATED]) + int(at.timestamp()).to_bytes(4, "big")
              + bytes([READINESS_CODE.get(readiness or "normal", 0)]) + u16(unexplained) + u16(pending) + bytes([age]))
    head = bytes.fromhex(ledger_head[:10])
    if len(fields) != 11 or len(head) != 5:
        raise ValueError("a Kinéis alert is 11 bytes of fields and 5 of the ledger head")
    return (fields + head).hex()


ALERT_FIELDS_SQL = """
    SELECT (SELECT seq FROM ledger ORDER BY seq DESC LIMIT 1) AS seq,
           (SELECT hash FROM ledger ORDER BY seq DESC LIMIT 1) AS head,
           (SELECT level FROM readiness ORDER BY set_at DESC, readiness_id DESC LIMIT 1) AS readiness,
           (SELECT count(*) FROM event WHERE state = 'unexplained') AS unexplained,
           (SELECT count(*) FROM event e
               JOIN LATERAL (SELECT action, set_at FROM action a WHERE a.event_id = e.event_id
                             ORDER BY set_at DESC, action_id DESC LIMIT 1) la ON true
               WHERE la.action IN ('dispatch', 'route')
                 AND NOT EXISTS (SELECT 1 FROM field_report r WHERE r.event_id = e.event_id
                                 AND r.reported_at >= la.set_at)) AS pending,
           (SELECT extract(epoch FROM now() - max(t_end)) / 3600 FROM observation) AS data_age_h
"""


def queue_isolation_alert() -> int | None:
    """Writes one simulated Kinéis row for the turn to isolated; the ledger's trigger chains it. Never fails
    the caller: the box keeps working isolated whether or not the alert could be written."""
    try:
        with connect() as conn:
            f = conn.execute(ALERT_FIELDS_SQL).fetchone()
            if f["seq"] is None:
                return None
            payload = kineis_payload(datetime.now(timezone.utc), f["readiness"], f["unexplained"], f["pending"],
                                     f["data_age_h"], f["head"])
            row = conn.execute(
                """INSERT INTO outbound (ledger_seq, channel, payload_hex, sent_at, status, simulated)
                   VALUES (%s, 'kineis', %s, now(), 'sent', true) RETURNING out_id""",
                (f["seq"], payload),
            ).fetchone()
            return row["out_id"]
    except (psycopg.Error, ValueError):
        return None


def _watch_network() -> None:
    """Probes the network in the background, so the alert leaves when the box turns isolated even when no
    screen is open."""
    while True:
        try:
            network_mode()
        except Exception:  # noqa: BLE001 - the watcher must outlive any one probe
            pass
        time.sleep(15)


@app.on_event("startup")
def start_network_watch() -> None:
    if HEALTH_PROBE_HOST:
        threading.Thread(target=_watch_network, name="network-watch", daemon=True).start()


# The newest engine run that wrote the events (decision T46); the table comes with 007_engine_run.sql, so a
# database without it says so (null) instead of failing the health.
ENGINE_RUN_SQL = """
    SELECT command, version, finished_at FROM engine_run
    WHERE command = 'gg-events' ORDER BY finished_at DESC, run_id DESC LIMIT 1
"""


def engine_run(conn) -> dict | None:
    if not conn.execute("SELECT to_regclass('engine_run') IS NOT NULL AS ok").fetchone()["ok"]:
        return None
    run = conn.execute(ENGINE_RUN_SQL).fetchone()
    if run is None:
        return None
    return {"command": run["command"], "version": run["version"], "finished_at": json_value(run["finished_at"])}


HEALTH_SQL = """
    SELECT
        (SELECT max(t_end) FROM observation) AS last_sync,
        (SELECT round((extract(epoch FROM now() - max(t_end)) / 3600)::numeric, 1) FROM observation) AS data_age_h,
        (SELECT level FROM readiness ORDER BY set_at DESC, readiness_id DESC LIMIT 1) AS readiness,
        (SELECT head FROM ledger_verify()) AS ledger_head,
        -- Field tasks still waiting for a report: the latest action sent a crew or put the span on a
        -- route, and no report came in after it.
        (SELECT count(*) FROM event e
            JOIN LATERAL (SELECT action, set_at FROM action a WHERE a.event_id = e.event_id
                          ORDER BY set_at DESC, action_id DESC LIMIT 1) la ON true
            WHERE la.action IN ('dispatch', 'route')
              AND NOT EXISTS (SELECT 1 FROM field_report r WHERE r.event_id = e.event_id
                              AND r.reported_at >= la.set_at)) AS pending_reports,
        (SELECT json_build_object('channel', channel, 'state', status, 'at', coalesce(sent_at, NULL),
                                  'simulated', simulated)
           FROM outbound ORDER BY out_id DESC LIMIT 1) AS alert
"""


@app.get("/health")
def health() -> dict:
    """The contract's health: online or isolated, the data's age and last sync, field tasks waiting for a
    report, the readiness level, the start of the ledger head and the out-of-band alert's state."""
    # A plain def runs in the thread pool, so a slow database or probe never blocks the event loop.
    mode = network_mode()
    try:
        with connect() as conn:
            row = conn.execute(HEALTH_SQL).fetchone()
            engine = engine_run(conn)
    except psycopg.Error:
        return {"status": "online", "db": False, "mode": mode, "data_age_h": None, "last_sync": None,
                "pending_reports": None, "readiness": None, "ledger_head": None,
                "alert": {"channel": None, "state": "none"}, "version": GG_VERSION, "engine": None}
    alert = row["alert"] or {"channel": None, "state": "none"}
    return {
        "status": "online",
        "db": True,
        "mode": mode,
        "data_age_h": json_value(row["data_age_h"]),
        "last_sync": json_value(row["last_sync"]),
        "pending_reports": row["pending_reports"],
        "readiness": row["readiness"] or "normal",
        "ledger_head": (row["ledger_head"] or "")[:12] or None,
        "alert": alert,
        "version": GG_VERSION,
        "engine": engine,
    }


@app.get("/spans")
def spans(bbox: str | None = Query(None, description="min_lon,min_lat,max_lon,max_lat (EPSG:4326)")) -> dict:
    """Spans for the map as a GeoJSON FeatureCollection, with the terrain fields and the next free pass."""
    try:
        box = parse_bbox(bbox)
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err)) from None
    params = {
        "bbox": box is not None,
        **dict(zip(("min_lon", "min_lat", "max_lon", "max_lat"), box or (0, 0, 0, 0))),
    }
    try:
        with connect() as conn:
            rows = conn.execute(SPANS_SQL, params).fetchall()
    except psycopg.OperationalError:
        raise HTTPException(status_code=503, detail="database unavailable") from None
    return {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "id": row["span_id"],
                "geometry": row["geometry"],
                "properties": {key: json_value(row[key]) for key in SPAN_PROPERTIES},
            }
            for row in rows
        ],
    }


# The open registers (and the operator's work list, simulated) the engine checks every change against, for the
# map: each entry's geometry simplified to SIMPLIFY_M metres, which the eye cannot tell from the original at any
# zoom the control room uses. The engine's matching uses the full geometry in the database; this is a view.
SIMPLIFY_M = 2.0
EXPLAINER_PROPERTIES = ("exp_id", "kind", "source", "valid_from", "valid_to", "simulated")

EXPLAINERS_SQL = f"""
    SELECT {", ".join(EXPLAINER_PROPERTIES)},
           ST_AsGeoJSON(ST_Transform(ST_SimplifyPreserveTopology(geom, {SIMPLIFY_M}), 4326), 6)::json AS geometry
    FROM explainer
    WHERE geom IS NOT NULL
      AND (%(kind)s::text IS NULL OR kind = %(kind)s::text)
      AND (%(bbox)s::boolean IS FALSE
           OR ST_Intersects(geom, ST_Transform(
                  ST_MakeEnvelope(%(min_lon)s, %(min_lat)s, %(max_lon)s, %(max_lat)s, 4326), 3067)))
    ORDER BY kind, exp_id
"""


def explainer_feature(row: dict) -> dict:
    """One register entry as a GeoJSON feature: its kind, its source id, when it is valid, simulated or not."""
    return {
        "type": "Feature",
        "id": row["exp_id"],
        "geometry": row["geometry"],
        "properties": {key: json_value(row[key]) for key in EXPLAINER_PROPERTIES},
    }


@app.get("/explainers")
def explainers(
    bbox: str | None = Query(None, description="min_lon,min_lat,max_lon,max_lat (EPSG:4326)"),
    kind: str | None = Query(None, description="one kind only, e.g. forest_use_declaration"),
) -> dict:
    """Every register entry the engine checks a change against, as a GeoJSON FeatureCollection (read-only)."""
    try:
        box = parse_bbox(bbox)
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err)) from None
    params = {
        "kind": kind or None,
        "bbox": box is not None,
        **dict(zip(("min_lon", "min_lat", "max_lon", "max_lat"), box or (0, 0, 0, 0))),
    }
    rows = query(EXPLAINERS_SQL, params)
    return {"type": "FeatureCollection", "features": [explainer_feature(row) for row in rows]}
