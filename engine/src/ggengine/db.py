"""Writing the grid into the database of db/migrations (the contract of docs/architecture.md)."""

from __future__ import annotations

import psycopg
from shapely.geometry import LineString, MultiLineString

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


def replace_observations(
    conn: psycopg.Connection,
    source: str,
    layer: str,
    t_start: str,
    t_end: str,
    rows: list[tuple[str, float | None, float | None, str | None]],
) -> None:
    """Replaces this source's observations for the window: (span_id, magnitude, area_m2, geom WKT or None)."""
    with conn.transaction():
        conn.execute(
            "DELETE FROM observation WHERE source = %s AND t_start = %s AND t_end = %s",
            (source, t_start, t_end),
        )
        with conn.cursor() as cur:
            cur.executemany(
                """
                INSERT INTO observation (span_id, layer, source, t_start, t_end, magnitude, area_m2, geom)
                VALUES (%s, %s, %s, %s, %s, %s, %s, ST_GeomFromText(%s, 3067))
                """,
                [(sid, layer, source, t_start, t_end, mag, area, geom) for sid, mag, area, geom in rows],
            )
