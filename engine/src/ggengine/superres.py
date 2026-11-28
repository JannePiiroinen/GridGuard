"""gg-superres: the experimental "super-resolution" view of every unexplained event (decision T58).

A super-resolution model such as SEN2SR sharpens Sentinel-2 to 2.5 m pixels. The team tested SEN2SR and LDSR-S2
against MML's 0.5 m orthophoto in the night of 26.-27.11. (T28): they came no closer to the ground than bicubic
interpolation, every label change the orthophoto could check was wrong, and lake shores got false rims. So the view
stands in for such a model with what the test found it equals: the event's clearest Sentinel-2 scene (the "after"
of `scene_true_colour`, else the summer true colour), interpolated bicubically to 2.5 m pixels.

The row is always `simulated` (no model ran) and its source says what it is and what the test found. No learned
model is in the decision path (T28); this is a view for a person, marked experimental where it is shown.

    uv run python -m ggengine.superres [--dry-run]       (DATABASE_URL from the environment)
"""

from __future__ import annotations

import argparse
import io
import json
import os

KIND = "superres_sim"
TARGET_M = 2.5  # SEN2SR's output pixel
SOURCE_M = 10.0  # Sentinel-2's visible bands
SOURCES = ("scene_true_colour", "true_colour")  # the clearest single scene first, the summer median else
SOURCE_TEXT = ("simulated super-resolution: {src} ({taken}) interpolated bicubically from 10 m to 2.5 m pixels, "
               "standing in for a model such as SEN2SR; the team's test of 27.11. found such models no closer to "
               "the ground than this interpolation, with invented edges (decision T28); experimental, open to "
               "interpretation, never a basis for a decision alone")


def upsample(png: bytes, factor: int) -> tuple[bytes, int, int]:
    """The PNG enlarged `factor` times with bicubic interpolation; transparency kept."""
    from PIL import Image

    with Image.open(io.BytesIO(png)) as im:
        im = im.convert("RGBA")
        out = im.resize((im.width * factor, im.height * factor), Image.Resampling.BICUBIC)
        buf = io.BytesIO()
        out.save(buf, format="PNG", optimize=True)
        return buf.getvalue(), out.width, out.height


def main() -> None:
    import psycopg

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dry-run", action="store_true", help="make the views and print, write nothing")
    args = parser.parse_args()
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise SystemExit("DATABASE_URL is not set")
    factor = round(SOURCE_M / TARGET_M)
    made, skipped = [], []
    with psycopg.connect(url) as conn:
        events = [r[0] for r in conn.execute(
            "SELECT event_id FROM event WHERE state = 'unexplained' AND NOT simulated ORDER BY event_id").fetchall()]
        for event_id in events:
            row = None
            for src in SOURCES:
                row = conn.execute(
                    """SELECT kind, source, taken_from, taken_to, ST_AsText(bounds), png, attribution
                       FROM event_image WHERE event_id = %s AND kind = %s AND role = 'after'""",
                    (event_id, src)).fetchone()
                if row:
                    break
            if not row:
                skipped.append(event_id)
                continue
            kind, source, t0, t1, bounds, png, attribution = row
            big, w, h = upsample(bytes(png), factor)
            taken = t0.isoformat() if t0 == t1 else f"{t0.isoformat()} to {t1.isoformat()}"
            made.append({"event_id": event_id, "kind": KIND, "role": "after",
                         "source": SOURCE_TEXT.format(src=source, taken=taken), "taken_from": t0, "taken_to": t1,
                         "bounds": bounds, "width_px": w, "height_px": h, "png": big,
                         "attribution": f"{attribution} (simulated view)"})
        if made and not args.dry_run:
            with conn.transaction(), conn.cursor() as cur:
                cur.executemany(
                    """
                    INSERT INTO event_image (event_id, kind, role, source, taken_from, taken_to, bounds,
                                             width_px, height_px, png, attribution, simulated)
                    VALUES (%(event_id)s, %(kind)s, %(role)s, %(source)s, %(taken_from)s, %(taken_to)s,
                            ST_GeomFromText(%(bounds)s, 3067), %(width_px)s, %(height_px)s, %(png)s,
                            %(attribution)s, true)
                    ON CONFLICT (event_id, kind, role) DO UPDATE
                        SET source = EXCLUDED.source, taken_from = EXCLUDED.taken_from, taken_to = EXCLUDED.taken_to,
                            bounds = EXCLUDED.bounds, width_px = EXCLUDED.width_px, height_px = EXCLUDED.height_px,
                            png = EXCLUDED.png, attribution = EXCLUDED.attribution, simulated = true,
                            created_at = now()
                    """,
                    made,
                )
    print(json.dumps({"unexplained_events": len(events), "written" if not args.dry_run else "made_not_written":
                      len(made), "skipped_no_scene": skipped,
                      "px": [[m["event_id"], m["width_px"], m["height_px"], len(m["png"])] for m in made]}, indent=2))


if __name__ == "__main__":
    main()
