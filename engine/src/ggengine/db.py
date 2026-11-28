"""Reading and writing the database of db/migrations (the contract of docs/architecture.md)."""

from __future__ import annotations

import psycopg
from psycopg.types.json import Jsonb
from shapely.geometry import LineString, MultiLineString

from .events import Confirmation, Params, Plan, SpanInput
from .explainers import Explainer
from .grid import Span, Tower


def upsert_grid(
    conn: psycopg.Connection,
    line_id: str,
    voltage_kv: int,
    towers: list[Tower],
    spans: list[Span],
) -> None:
    """Inserts or updates the line, its towers and spans in one transaction.

    Existing rows keep the fields the engine does not own here (criticality, terrain, next pass);
    a rerun with the same sources changes nothing.
    """
    line_geom = MultiLineString([LineString([(t.x, t.y) for t in towers])])
    with conn.transaction():
        conn.execute(
            """
            INSERT INTO line (line_id, voltage_kv, geom)
            VALUES (%s, %s, ST_Multi(ST_GeomFromText(%s, 3067)))
            ON CONFLICT (line_id) DO UPDATE SET voltage_kv = EXCLUDED.voltage_kv, geom = EXCLUDED.geom
            """,
            (line_id, voltage_kv, line_geom.wkt),
        )
        with conn.cursor() as cur:
            cur.executemany(
                """
                INSERT INTO tower (tower_id, line_id, number, geom)
                VALUES (%s, %s, %s, ST_SetSRID(ST_MakePoint(%s, %s), 3067))
                ON CONFLICT (tower_id) DO UPDATE
                    SET line_id = EXCLUDED.line_id, number = EXCLUDED.number, geom = EXCLUDED.geom
                """,
                [(t.tower_id, line_id, t.number, t.x, t.y) for t in towers],
            )
            cur.executemany(
                """
                INSERT INTO span (span_id, line_id, tower_a, tower_b, geom, voltage_kv,
                                  corridor_geom, reference_geom)
                VALUES (%s, %s, %s, %s, ST_GeomFromText(%s, 3067), %s,
                        ST_Multi(ST_GeomFromText(%s, 3067)), ST_Multi(ST_GeomFromText(%s, 3067)))
                ON CONFLICT (span_id) DO UPDATE
                    SET line_id = EXCLUDED.line_id, tower_a = EXCLUDED.tower_a, tower_b = EXCLUDED.tower_b,
                        geom = EXCLUDED.geom, voltage_kv = EXCLUDED.voltage_kv,
                        corridor_geom = EXCLUDED.corridor_geom, reference_geom = EXCLUDED.reference_geom
                """,
                [
                    (s.span_id, line_id, s.tower_a, s.tower_b, s.geom.wkt, voltage_kv,
                     s.corridor.wkt, s.reference.wkt)
                    for s in spans
                ],
            )


def read_span_zones(conn: psycopg.Connection, zone_m: float) -> list[tuple[str, str, str, str]]:
    """(span_id, corridor WKT, reference WKT, zone WKT) in EPSG:3067, in span order."""
    rows = conn.execute(
        """
        SELECT span_id, ST_AsText(corridor_geom), ST_AsText(reference_geom),
               ST_AsText(ST_Buffer(geom, %s, 'endcap=flat'))
        FROM span ORDER BY span_id
        """,
        (zone_m,),
    ).fetchall()
    return [tuple(r) for r in rows]


def read_corridors(conn: psycopg.Connection) -> list[tuple[str, str]]:
    """(span_id, corridor WKT) in EPSG:3067, in span order."""
    rows = conn.execute("SELECT span_id, ST_AsText(corridor_geom) FROM span ORDER BY span_id").fetchall()
    return [tuple(r) for r in rows]


def read_span_lines(conn: psycopg.Connection) -> list[tuple[str, str, str]]:
    """(span_id, the span's line WKT, corridor WKT) in EPSG:3067, in span order."""
    rows = conn.execute(
        "SELECT span_id, ST_AsText(geom), ST_AsText(corridor_geom) FROM span ORDER BY span_id"
    ).fetchall()
    return [tuple(r) for r in rows]


def write_span_terrain(conn: psycopg.Connection, rows: list[tuple[str, float, bool, float | None, float]]) -> None:
    """Sets each span's terrain: (span_id, water_share, wet_ground, walk_min_from_road or None, visit_cost_eur)."""
    with conn.transaction(), conn.cursor() as cur:
        cur.executemany(
            """
            UPDATE span SET water_share = %s, wet_ground = %s, walk_min_from_road = %s, visit_cost_eur = %s
            WHERE span_id = %s
            """,
            [(water, wet, walk, cost, sid) for sid, water, wet, walk, cost in rows],
        )


def write_next_free_pass(conn: psycopg.Connection, rows: list[tuple[str, object, str | None]]) -> None:
    """Sets each span's next free pass: (span_id, time or None, mission or None)."""
    with conn.transaction(), conn.cursor() as cur:
        cur.executemany(
            "UPDATE span SET next_free_pass_at = %s, next_free_pass_mission = %s WHERE span_id = %s",
            [(at, mission, sid) for sid, at, mission in rows],
        )


def read_unexplained_events(conn: psycopg.Connection, margin_m: float) -> list[tuple[int, str, str]]:
    """(event_id, span_id, WKT of the span buffered by margin_m) in EPSG:3067 for every unexplained event."""
    rows = conn.execute(
        """
        SELECT e.event_id, e.span_id, ST_AsText(ST_Buffer(s.geom, %s))
        FROM event e JOIN span s USING (span_id)
        WHERE e.state = 'unexplained'
        ORDER BY e.event_id
        """,
        (margin_m,),
    ).fetchall()
    return [tuple(r) for r in rows]


def write_event_images(conn: psycopg.Connection, rows: list[dict]) -> None:
    """Inserts or replaces an event's images; each row has the columns of event_image.

    A real image replaces a simulated seed image of the same event, kind and role, and the row stops
    being marked simulated.
    """
    with conn.transaction(), conn.cursor() as cur:
        cur.executemany(
            """
            INSERT INTO event_image (event_id, kind, role, source, taken_from, taken_to, bounds,
                                     width_px, height_px, png, attribution, simulated)
            VALUES (%(event_id)s, %(kind)s, %(role)s, %(source)s, %(taken_from)s, %(taken_to)s,
                    ST_GeomFromText(%(bounds)s, 3067), %(width_px)s, %(height_px)s, %(png)s,
                    %(attribution)s, false)
            ON CONFLICT (event_id, kind, role) DO UPDATE
                SET source = EXCLUDED.source, taken_from = EXCLUDED.taken_from, taken_to = EXCLUDED.taken_to,
                    bounds = EXCLUDED.bounds, width_px = EXCLUDED.width_px, height_px = EXCLUDED.height_px,
                    png = EXCLUDED.png, attribution = EXCLUDED.attribution,
                    simulated = EXCLUDED.simulated, created_at = now()
            """,
            rows,
        )


def upsert_observations(
    conn: psycopg.Connection,
    source: str,
    layer: str,
    t_start: str,
    t_end: str,
    rows: list[tuple[str, float | None, float | None, str | None]],
) -> None:
    """Writes this source's observations for the window in place: (span_id, magnitude, area_m2, geom WKT or None).

    A span's row keeps its obs_id over reruns, because events point at it (and an event is never deleted);
    a span that is not in `rows` keeps its old row.
    """
    with conn.transaction(), conn.cursor() as cur:
        for sid, mag, area, geom in rows:
            cur.execute(
                """
                UPDATE observation
                SET layer = %s, magnitude = %s, area_m2 = %s, geom = ST_GeomFromText(%s, 3067)
                WHERE span_id = %s AND source = %s AND t_start = %s AND t_end = %s AND NOT simulated
                """,
                (layer, mag, area, geom, sid, source, t_start, t_end),
            )
            if cur.rowcount == 0:
                cur.execute(
                    """
                    INSERT INTO observation (span_id, layer, source, t_start, t_end, magnitude, area_m2, geom)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, ST_GeomFromText(%s, 3067))
                    """,
                    (sid, layer, source, t_start, t_end, mag, area, geom),
                )


def upsert_cost_params(conn: psycopg.Connection, params: Params) -> float:
    """Loads the parameters of every readiness level into cost_params; returns the line length in km."""
    km = conn.execute("SELECT round((sum(ST_Length(geom)) / 1000)::numeric, 2) FROM line").fetchone()[0]
    if km is None:
        raise SystemExit("no line in the database; run gg-grid first")
    with conn.transaction(), conn.cursor() as cur:
        cur.executemany(
            """
            INSERT INTO cost_params (level, visit_dedicated_eur, visit_piggyback_eur, image_eur, miss_eur,
                                     explainer_trust, capacity_maintenance, capacity_hybrid, km)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (level) DO UPDATE
                SET visit_dedicated_eur = EXCLUDED.visit_dedicated_eur,
                    visit_piggyback_eur = EXCLUDED.visit_piggyback_eur, image_eur = EXCLUDED.image_eur,
                    miss_eur = EXCLUDED.miss_eur, explainer_trust = EXCLUDED.explainer_trust,
                    capacity_maintenance = EXCLUDED.capacity_maintenance,
                    capacity_hybrid = EXCLUDED.capacity_hybrid, km = EXCLUDED.km
            """,
            [(lv.level, lv.visit_dedicated_eur, lv.visit_piggyback_eur, lv.image_eur, lv.miss_eur,
              lv.explainer_trust, lv.capacity_maintenance, lv.capacity_hybrid, km)
             for lv in params.levels.values()],
        )
    return float(km)


def line_km(conn: psycopg.Connection) -> float | None:
    """The length of the lines in the database, in km."""
    km = conn.execute("SELECT sum(ST_Length(geom)) / 1000 FROM line").fetchone()[0]
    return float(km) if km is not None else None


def read_level(conn: psycopg.Connection) -> str:
    """The readiness level a person set last; `normal` when nobody has set one."""
    row = conn.execute("SELECT level FROM readiness ORDER BY set_at DESC, readiness_id DESC LIMIT 1").fetchone()
    return row[0] if row else "normal"


def read_event_inputs(conn: psycopg.Connection, source: str, confirming: tuple[str, ...] = ()) -> list[SpanInput]:
    """Each span's newest real observation from `source`, with what the decision needs from the span and
    the newest real observation of each confirming source."""
    second: dict[str, list[Confirmation]] = {}
    for sid, src, obs_id, checked, area in conn.execute(
        """
        SELECT DISTINCT ON (span_id, source) span_id, source, obs_id, magnitude IS NOT NULL, coalesce(area_m2, 0)
        FROM observation
        WHERE source = ANY(%s) AND NOT simulated
        ORDER BY span_id, source, t_end DESC, obs_id DESC
        """,
        (list(confirming),),
    ).fetchall():
        second.setdefault(sid, []).append(Confirmation(src, obs_id, checked, float(area)))
    rows = conn.execute(
        """
        SELECT DISTINCT ON (o.span_id)
               o.span_id, o.obs_id, o.layer, o.magnitude IS NOT NULL, coalesce(o.area_m2, 0),
               s.criticality, s.visit_cost_eur, s.next_free_pass_at,
               ST_X(ST_LineInterpolatePoint(s.geom, 0.5)), ST_Y(ST_LineInterpolatePoint(s.geom, 0.5)),
               s.water_share
        FROM observation o JOIN span s USING (span_id)
        WHERE o.source = %s AND NOT o.simulated
        ORDER BY o.span_id, o.t_end DESC, o.obs_id DESC
        """,
        (source,),
    ).fetchall()
    return [
        SpanInput(sid, obs_id, layer, checked, float(area), float(crit),
                  float(visit) if visit is not None else None, next_pass, float(x), float(y),
                  tuple(second.get(sid, ())), float(water) if water is not None else None)
        for sid, obs_id, layer, checked, area, crit, visit, next_pass, x, y, water in rows
    ]


def read_engine_events(conn: psycopg.Connection) -> dict[tuple[str, str], dict]:
    """The engine's own events (never the simulated seed rows), keyed by (span_id, layer)."""
    cur = conn.execute(
        """
        SELECT event_id, span_id, layer, obs_id, state, exp_id, explanation_rejected, p, score, queue, level,
               recommended_action, action_costs, wait_free_until, wait_delay_h, first_seen_at, last_pass_at,
               passes_agreeing
        FROM event WHERE NOT simulated ORDER BY event_id
        """
    )
    names = [d.name for d in cur.description]
    out: dict[tuple[str, str], dict] = {}
    for values in cur.fetchall():
        row = dict(zip(names, values))
        row["explanation_rejected"] = tuple(row["explanation_rejected"] or ())
        out.setdefault((row["span_id"], row["layer"]), row)
    return out


def write_events(conn: psycopg.Connection, plan: Plan) -> None:
    """Inserts the new events and updates the changed ones in place, in one transaction.

    Nothing is deleted: actions and field reports point at events, and every insert and update is
    chained in the ledger by the database's own trigger.
    """
    with conn.transaction(), conn.cursor() as cur:
        for e in plan.inserts:
            cur.execute(
                """
                INSERT INTO event (span_id, obs_id, layer, state, exp_id, explanation_rejected, p, score, queue,
                                   level, recommended_action, action_costs, wait_free_until, wait_delay_h,
                                   first_seen_at, last_pass_at, passes_agreeing, simulated)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, false)
                """,
                (e.span_id, e.obs_id, e.layer, e.state, e.exp_id, list(e.explanation_rejected), e.p, e.score,
                 e.queue, e.level, e.recommended_action,
                 Jsonb(e.action_costs) if e.action_costs is not None else None, e.wait_free_until, e.wait_delay_h,
                 e.first_seen_at, e.last_pass_at, e.passes_agreeing),
            )
        for event_id, e in plan.updates:
            cur.execute(
                """
                UPDATE event
                SET obs_id = %s, state = %s, exp_id = %s, explanation_rejected = %s, p = %s, score = %s, queue = %s,
                    level = %s, recommended_action = %s, action_costs = %s, wait_free_until = %s, wait_delay_h = %s,
                    first_seen_at = %s, last_pass_at = %s, passes_agreeing = %s
                WHERE event_id = %s AND NOT simulated
                """,
                (e.obs_id, e.state, e.exp_id, list(e.explanation_rejected), e.p, e.score, e.queue, e.level,
                 e.recommended_action,
                 Jsonb(e.action_costs) if e.action_costs is not None else None, e.wait_free_until, e.wait_delay_h,
                 e.first_seen_at, e.last_pass_at, e.passes_agreeing, event_id),
            )


def upsert_explainers(conn: psycopg.Connection, rows: list[Explainer]) -> dict[str, int]:
    """Writes the engine's explainers in place, keyed by `source`; returns {source: exp_id}.

    Nothing is deleted: events name their explainer, and a register row that has gone keeps its last state.
    """
    ids: dict[str, int] = {}
    with conn.transaction(), conn.cursor() as cur:
        existing = dict(cur.execute("SELECT source, exp_id FROM explainer WHERE source = ANY(%s)",
                                    ([e.source for e in rows],)).fetchall())
        for e in rows:
            values = (e.kind, e.geom.wkt, e.valid_from, e.valid_to, e.version, e.simulated)
            if e.source in existing:
                cur.execute(
                    """
                    UPDATE explainer SET kind = %s, geom = ST_GeomFromText(%s, 3067), valid_from = %s, valid_to = %s,
                                         version = %s, simulated = %s
                    WHERE exp_id = %s
                    """,
                    (*values, existing[e.source]),
                )
                ids[e.source] = existing[e.source]
            else:
                ids[e.source] = cur.execute(
                    """
                    INSERT INTO explainer (kind, geom, valid_from, valid_to, version, simulated, source)
                    VALUES (%s, ST_GeomFromText(%s, 3067), %s, %s, %s, %s, %s) RETURNING exp_id
                    """,
                    (*values, e.source),
                ).fetchone()[0]
    return ids


def read_explainers(conn: psycopg.Connection, prefixes: tuple[str, ...]) -> list[Explainer]:
    """The explainers the engine wrote (their `source` starts with one of `prefixes`), never the seed rows."""
    from shapely import wkt

    rows = conn.execute(
        """
        SELECT exp_id, kind, source, ST_AsText(geom), valid_from, valid_to, version, simulated
        FROM explainer WHERE geom IS NOT NULL AND source LIKE ANY(%s) ORDER BY exp_id
        """,
        ([f"{p}%" for p in prefixes],),
    ).fetchall()
    return [Explainer(kind, source, wkt.loads(geom), valid_from, valid_to, version, simulated, exp_id)
            for exp_id, kind, source, geom, valid_from, valid_to, version, simulated in rows]


def retire_unconfirmed(conn: psycopg.Connection, span_ids: list[str], old_source: str, new_source: str) -> list[str]:
    """Takes out of every queue the unexplained events raised by `old_source` whose span `new_source` has checked
    and found no lasting change in. The event is kept (it is never deleted) and the change is in the ledger.
    Returns the spans taken out."""
    if not span_ids:
        return []
    rows = conn.execute(
        """
        WITH checked AS (
            SELECT DISTINCT ON (span_id) span_id, magnitude, coalesce(area_m2, 0) AS area
            FROM observation WHERE source = %s AND NOT simulated ORDER BY span_id, obs_id DESC
        )
        UPDATE event e SET queue = 'none', recommended_action = NULL, action_costs = NULL,
                           wait_free_until = NULL, wait_delay_h = NULL
        FROM observation o, checked c
        WHERE e.obs_id = o.obs_id AND o.source = %s AND c.span_id = e.span_id
          AND c.magnitude IS NOT NULL AND c.area = 0
          AND e.span_id = ANY(%s) AND NOT e.simulated AND e.state = 'unexplained' AND e.queue <> 'none'
        RETURNING e.span_id
        """,
        (new_source, old_source, span_ids),
    ).fetchall()
    conn.commit()
    return sorted(r[0] for r in rows)


def retire_layer(conn: psycopg.Connection, layer: str, keep: set[str]) -> list[str]:
    """Takes out of every queue the engine's unexplained events of `layer` whose span this run no longer raises
    (kept, never deleted; the change is in the ledger). Returns the spans taken out."""
    rows = conn.execute(
        """
        UPDATE event SET queue = 'none', recommended_action = NULL, action_costs = NULL,
                         wait_free_until = NULL, wait_delay_h = NULL
        WHERE layer = %s AND NOT simulated AND state = 'unexplained' AND queue <> 'none' AND NOT (span_id = ANY(%s))
        RETURNING span_id
        """,
        (layer, sorted(keep)),
    ).fetchall()
    conn.commit()
    return sorted(r[0] for r in rows)


def read_watches(conn: psycopg.Connection, source: str) -> dict:
    """{span_id: Watch} from each span's newest real observation of a per-pass radar summary (overpass.py):
    an alarm spans t_start (the pass that began it) to t_end (the newest pass), magnitude the passes that agree."""
    from .events import Watch

    out = {}
    for sid, obs_id, t0, t1, mag, area in conn.execute(
        """
        SELECT DISTINCT ON (span_id) span_id, obs_id, t_start, t_end, magnitude, coalesce(area_m2, 0)
        FROM observation WHERE source = %s AND NOT simulated
        ORDER BY span_id, obs_id DESC
        """,
        (source,),
    ).fetchall():
        if mag is None:
            continue
        alarm = area > 0
        out[sid] = Watch(obs_id, alarm, t0 if alarm else None, t1, int(mag) if alarm else 0)
    return out


def read_changes(conn: psycopg.Connection, source: str) -> dict[str, tuple[str, object, object]]:
    """{span_id: (changed pixels WKT, t_start, t_end)} of each span's newest real observation with a change."""
    rows = conn.execute(
        """
        SELECT DISTINCT ON (span_id) span_id, ST_AsText(geom), t_start, t_end
        FROM observation WHERE source = %s AND NOT simulated
        ORDER BY span_id, t_end DESC, obs_id DESC
        """,
        (source,),
    ).fetchall()
    return {sid: (geom, t_start, t_end) for sid, geom, t_start, t_end in rows if geom is not None}
