"""Seed images (simulated): a before and after pair for every simulated unexplained event, so the
control room's comparison slider works before the engine writes real Sentinel-2 images (decision
T36). Run by db/seed.sh inside the api container (it has psycopg and DATABASE_URL); a second run
changes nothing.

Each image is 40 x 40 pixels of 10 m, the size of a Sentinel-2 pixel, over a 400 m square around the
observed change: forest, the line's cleared corridor, and in the after image bare ground where the
change was observed. No satellite data is used; every row is marked simulated.
"""

import os
import random
import struct
import zlib

import psycopg

PX = 10.0  # metres per pixel
SIDE = 40  # pixels
SOURCE = "simulated:sentinel-2-true-colour"
ATTRIBUTION = "Simulated image for the demo; no satellite data"


def png(rows: list[list[tuple[int, int, int]]]) -> bytes:
    """An 8-bit RGB PNG from rows of (r, g, b)."""
    height, width = len(rows), len(rows[0])
    raw = b"".join(b"\x00" + bytes(c for px in row for c in px) for row in rows)

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def clamp(v: float) -> int:
    return max(0, min(255, int(round(v))))


def paint(cell: dict, after: bool, rnd: random.Random) -> tuple[int, int, int]:
    n = rnd.gauss(0, 1)
    if after and cell["change"]:
        return clamp(138 + 10 * n), clamp(116 + 8 * n), clamp(88 + 7 * n)  # bare soil
    if cell["line"]:
        return clamp(150 + 6 * n), clamp(152 + 6 * n), clamp(140 + 6 * n)  # the conductors and tower bases
    if cell["corridor"]:
        return clamp(96 + 8 * n), clamp(116 + 8 * n), clamp(70 + 6 * n)  # the cleared right-of-way
    return clamp(34 + 5 * n), clamp(62 + 7 * n), clamp(40 + 5 * n)  # forest


def main() -> None:
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        events = conn.execute(
            """
            SELECT e.event_id, ST_X(c) AS cx, ST_Y(c) AS cy
            FROM event e
            JOIN observation o ON o.obs_id = e.obs_id,
                 LATERAL (SELECT ST_Centroid(o.geom) AS c) cc
            WHERE e.simulated AND e.state = 'unexplained'
              AND NOT EXISTS (SELECT 1 FROM event_image i WHERE i.event_id = e.event_id)
            ORDER BY e.event_id
            """
        ).fetchall()
        if not events:
            print("seed: images already applied, nothing to do")
            return
        for event_id, cx, cy in events:
            x0, y1 = cx - SIDE * PX / 2, cy + SIDE * PX / 2
            cells = conn.execute(
                """
                SELECT j, i,
                       ST_Contains(o.geom, pt.c) AS change,
                       coalesce(ST_Contains(s.corridor_geom, pt.c), ST_DWithin(s.geom, pt.c, 30)) AS corridor,
                       ST_DWithin(s.geom, pt.c, 6) AS line
                FROM event e
                JOIN observation o ON o.obs_id = e.obs_id
                JOIN span s ON s.span_id = e.span_id,
                     generate_series(0, %(n)s - 1) AS j, generate_series(0, %(n)s - 1) AS i,
                     LATERAL (SELECT ST_SetSRID(ST_MakePoint(%(x0)s + (i + 0.5) * %(px)s,
                                                             %(y1)s - (j + 0.5) * %(px)s), 3067) AS c) pt
                WHERE e.event_id = %(id)s
                """,
                {"n": SIDE, "x0": x0, "y1": y1, "px": PX, "id": event_id},
            ).fetchall()
            grid = {(j, i): {"change": ch, "corridor": co, "line": li} for j, i, ch, co, li in cells}
            for role, after, years in (("before", False, ("2025-06-01", "2025-08-31")),
                                       ("after", True, ("2026-06-01", "2026-08-31"))):
                rnd = random.Random(event_id * 2 + after)
                rows = [[paint(grid[(j, i)], after, rnd) for i in range(SIDE)] for j in range(SIDE)]
                conn.execute(
                    """
                    INSERT INTO event_image (event_id, kind, role, source, taken_from, taken_to, bounds,
                                             width_px, height_px, png, attribution, simulated)
                    VALUES (%(id)s, 'true_colour', %(role)s, %(source)s, %(f)s, %(t)s,
                            ST_MakeEnvelope(%(x0)s, %(y0)s, %(x1)s, %(y1)s, 3067), %(n)s, %(n)s, %(png)s,
                            %(attr)s, true)
                    ON CONFLICT (event_id, kind, role) DO NOTHING
                    """,
                    {"id": event_id, "role": role, "source": SOURCE, "f": years[0], "t": years[1],
                     "x0": x0, "y0": y1 - SIDE * PX, "x1": x0 + SIDE * PX, "y1": y1, "n": SIDE,
                     "png": png(rows), "attr": ATTRIBUTION},
                )
        print(f"seed: before and after images for {len(events)} events (simulated)")


main()
