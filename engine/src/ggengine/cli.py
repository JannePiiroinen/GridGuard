"""Command line entry points of the engine."""

from __future__ import annotations

import json
import os
import statistics
from pathlib import Path

from shapely.geometry import LineString

from . import grid, sources

ROOT = Path(__file__).resolve().parents[3]  # the repository root
RAW = ROOT / "data" / "raw"


def grid_main() -> None:
    """gg-grid: the demo line's towers and spans from MML and OSM, written to DATABASE_URL if set."""
    area = json.loads((ROOT / "data" / "demo_area.json").read_text())

    osm = sources.fetch_osm_ways(
        [area["osm_line_way"], area["osm_parallel_way"]], RAW / "osm" / "demo_ways.json"
    )
    line_coords, line_nodes, line_tags = sources.osm_way(osm, area["osm_line_way"])
    line = grid.orient(LineString(line_coords), area["chainage_from"])
    parallel_coords, _, _ = sources.osm_way(osm, area["osm_parallel_way"])
    parallel = LineString(parallel_coords)
    osm_towers = sources.osm_towers(osm, line_nodes)

    poles: list[tuple[float, float]] = []
    for sheet in area["mtk_sheets"]:
        poles += sources.mtk_hv_poles(sources.mtk_sheet(sheet, RAW / "mtk" / "2025"))

    towers = grid.match_towers(line, osm_towers, poles)
    spans = grid.build_spans(towers, parallel)

    lengths = [s.geom.length for s in spans]
    summary = {
        "line_id": area["line_id"],
        "osm_voltage": line_tags.get("voltage"),
        "osm_ref": line_tags.get("ref"),
        "line_km": round(line.length / 1000, 2),
        "towers": len(towers),
        "towers_from_mtk": sum(t.source == "mtk" for t in towers),
        "towers_from_osm": sum(t.source == "osm" for t in towers),
        "plate_numbers_from_osm": sum(t.number != str(t.ordinal) for t in towers),
        "mtk_hv_poles_read": len(poles),
        "spans": len(spans),
        "span_m_median": round(statistics.median(lengths), 1) if lengths else None,
        "span_m_max": round(max(lengths), 1) if lengths else None,
    }

    url = os.environ.get("DATABASE_URL")
    if url:
        import psycopg

        from .db import upsert_grid

        with psycopg.connect(url) as conn:
            upsert_grid(conn, area["line_id"], area["voltage_kv"], towers, spans)
        summary["written_to_database"] = True
    else:
        summary["written_to_database"] = False
    print(json.dumps(summary, indent=2))


def layers_main() -> None:
    """gg-layers s2 | s1-fetch: the change layers for the spans in DATABASE_URL."""
    import argparse

    import psycopg
    import rasterio

    from . import layers, sentinel
    from .db import read_span_zones, upsert_observations

    parser = argparse.ArgumentParser(prog="gg-layers")
    sub = parser.add_subparsers(dest="cmd", required=True)
    s2 = sub.add_parser("s2", help="Sentinel-2 summer change per span, written as observations")
    s2.add_argument("--before", type=int, default=2025)
    s2.add_argument("--after", type=int, default=2026)
    s1 = sub.add_parser("s1-fetch", help="Sentinel-1 monthly mosaics for the whole line")
    s1.add_argument("--from-month", default="2022-11")
    s1.add_argument("--to-month", default="2026-10")
    plans = sub.add_parser("s1-plans", help="each span's next free Sentinel-1 pass from ESA's published plans")
    plans.add_argument("--now", help="the reference time, ISO 8601 in UTC (default: now)")
    images = sub.add_parser("images", help="true-colour summer images before and after for every unexplained event")
    images.add_argument("--before", type=int, default=2025)
    images.add_argument("--after", type=int, default=2026)
    args = parser.parse_args()

    url = sources.env("DATABASE_URL")
    if args.cmd == "s1-plans":
        plans_main(url, args.now)
        return
    with psycopg.connect(url) as conn:
        zones = [layers.SpanZones.from_wkt_3067(*r) for r in read_span_zones(conn, grid.REFERENCE_OUTER_M)]
    if not zones:
        raise SystemExit("no spans in the database; run gg-grid first")
    client = sentinel.Cdse()

    if args.cmd == "images":
        images_main(url, client, args.before, args.after)
        return

    if args.cmd == "s1-fetch":
        bounds = [z.zone.bounds for z in zones]
        box = sentinel.Box.snapped(min(b[0] for b in bounds), min(b[1] for b in bounds),
                                   max(b[2] for b in bounds), max(b[3] for b in bounds))
        y, m = map(int, args.from_month.split("-"))
        y1, m1 = map(int, args.to_month.split("-"))
        folder = RAW / "s1" / f"{int(box.minx)}_{int(box.miny)}_{box.width}x{box.height}"
        months = {}
        while (y, m) <= (y1, m1):
            path = sentinel.fetch_s1_month(client, box, y, m, folder / f"{y}-{m:02d}.tif")
            with rasterio.open(path) as ds:
                vh = ds.read(2)
            months[f"{y}-{m:02d}"] = round(float(np_finite_share(vh)), 3)
            y, m = (y + 1, 1) if m == 12 else (y, m + 1)
        print(json.dumps({"box_px": [box.width, box.height], "folder": str(folder.relative_to(ROOT)),
                          "months": len(months), "valid_share_by_month": months}, indent=2))
        return

    # s2: tiles of six consecutive spans, each tile the snapped bounds of its spans' zones.
    results: list[layers.SpanChange] = []
    for i in range(0, len(zones), 6):
        chunk = zones[i:i + 6]
        b = [z.zone.bounds for z in chunk]
        box = sentinel.Box.snapped(min(x[0] for x in b), min(x[1] for x in b), max(x[2] for x in b), max(x[3] for x in b))
        name = f"{int(box.minx)}_{int(box.miny)}_{box.width}x{box.height}.tif"
        arrays, tf = [], None
        for year in (args.before, args.after):
            path = sentinel.fetch_s2_summer(client, box, year, RAW / "s2" / str(year) / name)
            with rasterio.open(path) as ds:
                arrays.append(ds.read())
                tf = ds.transform
        for z in chunk:
            results.append(layers.span_change(z, arrays[0], arrays[1], tf))

    t_start, t_end = f"{args.before}-06-01", f"{args.after}-08-31"
    rows = [(r.span_id, r.residual, r.changed_m2, r.geom_3067.wkt if r.geom_3067 else None) for r in results]
    with psycopg.connect(url) as conn:
        upsert_observations(conn, layers.S2_SOURCE, "terrain", t_start, t_end, rows)
    checked = [r for r in results if r.checked]
    print(json.dumps({
        "spans": len(results),
        "checked": len(checked),
        "unchecked": len(results) - len(checked),
        "spans_with_change": sum(1 for r in checked if r.changed_m2),
        "changed_ha_in_corridor": round(sum(r.changed_m2 or 0 for r in checked) / 10000, 2),
        "window": [t_start, t_end],
    }, indent=2))


def np_finite_share(a) -> float:
    import numpy as np

    return float(np.isfinite(a).mean()) if a.size else 0.0


def plans_main(url: str, now_text: str | None) -> None:
    """gg-layers s1-plans: each span's next free Sentinel-1 IW pass, written to the span table."""
    from datetime import datetime, timezone

    import psycopg
    from shapely import wkt

    from . import plans
    from .db import read_corridors, write_next_free_pass

    now = datetime.fromisoformat(now_text).replace(tzinfo=timezone.utc) if now_text else datetime.now(timezone.utc)
    with psycopg.connect(url) as conn:
        corridors = {sid: wkt.loads(g) for sid, g in read_corridors(conn)}
    if not corridors:
        raise SystemExit("no spans in the database; run gg-grid first")

    files = plans.current_files(plans.plan_files(plans.fetch_page()), now)
    if not files:
        raise SystemExit("the page lists no Sentinel-1 plan that runs after now")
    acquisitions = []
    for f in files:
        acquisitions += plans.parse_plan(plans.fetch_plan(f, RAW / "s1_plans").read_bytes())

    passes = plans.passes_over(corridors, acquisitions, now)
    nxt = plans.next_pass(passes, sorted(corridors))
    with psycopg.connect(url) as conn:
        write_next_free_pass(conn, [(sid, a.start if a else None, "S1" if a else None) for sid, a in nxt.items()])

    waits_h = [(a.start - now).total_seconds() / 3600 for a in nxt.values() if a]
    whole_line = [a for a, covered in passes if len(covered) == len(corridors)]
    gaps_h = [(b.start - a.start).total_seconds() / 3600 for a, b in zip(whole_line, whole_line[1:])]
    print(json.dumps({
        "now": now.isoformat(timespec="minutes"),
        "plan_files": [f.name for f in files],
        "plans_run_until": min(f.stop for f in files).isoformat(timespec="minutes"),
        "iw_acquisitions_read": sum(a.mode == "IW" for a in acquisitions),
        "passes_over_the_line": [
            {"start": a.start.isoformat(timespec="minutes"), "satellite": a.satellite,
             "orbit_relative": a.orbit_relative, "spans": len(covered)}
            for a, covered in passes
        ],
        "spans": len(corridors),
        "spans_with_a_next_pass": len(waits_h),
        "wait_h_min": round(min(waits_h), 1) if waits_h else None,
        "wait_h_median": round(statistics.median(waits_h), 1) if waits_h else None,
        "wait_h_max": round(max(waits_h), 1) if waits_h else None,
        "whole_line_passes": len(whole_line),
        "gap_h_median_between_whole_line_passes": round(statistics.median(gaps_h), 1) if gaps_h else None,
    }, indent=2))


IMAGE_MARGIN_M = 250.0  # how much ground around the span the control room sees
IMAGE_SOURCE = "sentinel-2-l2a:true-colour-summer-median"


def image_box(span_area_3067) -> "sentinel.Box":
    """The image's box in EPSG:32635 on the 20 m grid, around the span's buffered area."""
    from . import layers, sentinel

    return sentinel.Box.snapped(*layers._reproject(span_area_3067, layers._TO_UTM).bounds)


def images_main(url: str, client, before: int, after: int) -> None:
    """gg-layers images: the before and after summer images of every unexplained event (decision T36)."""
    import psycopg
    from shapely import wkt
    from shapely.geometry import box as shapely_box

    from . import layers, sentinel
    from .db import read_unexplained_events, write_event_images

    with psycopg.connect(url) as conn:
        events = read_unexplained_events(conn, IMAGE_MARGIN_M)
    rows, per_event = [], []
    for event_id, span_id, area in events:
        b = image_box(wkt.loads(area))
        bounds = layers._reproject(shapely_box(b.minx, b.miny, b.maxx, b.maxy), layers._TO_3067)
        name = f"{int(b.minx)}_{int(b.miny)}_{b.width}x{b.height}.png"
        sizes = []
        for role, year in (("before", before), ("after", after)):
            path = sentinel.fetch_s2_true_colour(client, b, year, RAW / "s2_rgb" / str(year) / name)
            png = path.read_bytes()
            w, h = sentinel.png_size(png)
            sizes.append(len(png))
            rows.append({
                "event_id": event_id, "kind": "true_colour", "role": role, "source": IMAGE_SOURCE,
                "taken_from": f"{year}-06-01", "taken_to": f"{year}-08-31", "bounds": bounds.wkt,
                "width_px": w, "height_px": h, "png": png,
                "attribution": f"Contains modified Copernicus Sentinel data {year}",
            })
        per_event.append({"event_id": event_id, "span_id": span_id, "px": [w, h], "png_bytes": sizes})
    with psycopg.connect(url) as conn:
        write_event_images(conn, rows)
    print(json.dumps({"unexplained_events": len(events), "images_written": len(rows),
                      "summers": [before, after], "requests": client.requests,
                      "processing_units_spent": round(client.pu_spent, 2), "events": per_event}, indent=2))


def events_main() -> None:
    """gg-events: events from the observations, written in place to DATABASE_URL (P-10)."""
    import argparse
    from datetime import datetime, timezone

    import psycopg

    from . import events, layers
    from .db import read_engine_events, read_event_inputs, read_level, upsert_cost_params, write_events

    parser = argparse.ArgumentParser(prog="gg-events")
    parser.add_argument("--now", help="the reference time, ISO 8601 in UTC (default: now)")
    parser.add_argument("--dry-run", action="store_true", help="print what would be written and write nothing")
    args = parser.parse_args()

    url = sources.env("DATABASE_URL")
    now = (datetime.fromisoformat(args.now).replace(tzinfo=timezone.utc) if args.now
           else datetime.now(timezone.utc).replace(microsecond=0))
    params = events.Params.from_json(json.loads((ROOT / "data" / "cost_params.json").read_text()))

    with psycopg.connect(url) as conn:
        level = read_level(conn)
        spans = read_event_inputs(conn, layers.S2_SOURCE)
        if not spans:
            raise SystemExit("no observations in the database; run gg-layers s2 first")
        desired = events.evaluate(spans, params, level, now)
        plan = events.plan_writes(read_engine_events(conn), desired)
        km = None
        if not args.dry_run:
            km = upsert_cost_params(conn, params)
            write_events(conn, plan)

    checked = sum(s.checked for s in spans)
    tau = events.threshold(checked, params.levels[level].capacity_hybrid) if checked else float("inf")
    unexplained = [e for e in desired if e.state == "unexplained"]
    waits = sorted({e.action_costs["wait_free"]["delay_h"] for e in desired
                    if e.action_costs["wait_free"]["delay_h"] is not None})
    by_action: dict[str, int] = {}
    for e in desired:
        by_action[str(e.recommended_action)] = by_action.get(str(e.recommended_action), 0) + 1
    print(json.dumps({
        "now": now.isoformat(timespec="minutes"),
        "level": level,
        "source": layers.S2_SOURCE,
        "spans_observed": len(spans),
        "spans_checked": checked,
        "hybrid_threshold_tau": round(tau, 3) if tau != float("inf") else None,
        "events": {
            "unexplained_hybrid": sum(e.queue == "hybrid" for e in unexplained),
            "unexplained_maintenance": sum(e.queue == "maintenance" for e in unexplained),
            "unchecked": sum(e.state == "unchecked" for e in desired),
        },
        "hybrid": [{"span_id": e.span_id, "p": e.p, "score": e.score, "recommended": e.recommended_action}
                   for e in unexplained if e.queue == "hybrid"],
        "recommended_actions": by_action,
        "wait_free_delay_h": waits,
        "line_km": km,
        "written": None if args.dry_run else {
            "inserted": len(plan.inserts), "updated": len(plan.updates), "unchanged": plan.unchanged,
        },
        "would_write": {"insert": len(plan.inserts), "update": len(plan.updates), "unchanged": plan.unchanged}
        if args.dry_run else None,
        "kept_explained": plan.kept_explained,
        "not_observed_anymore": plan.not_observed,
    }, indent=2))
