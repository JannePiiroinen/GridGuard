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
    s1s = sub.add_parser("s1", help="Sentinel-1 season score per span from the fetched monthly mosaics, as observations")
    s1s.add_argument("--before", type=int, default=2025, help="the Sentinel-2 summers that show where change was seen")
    s1s.add_argument("--after", type=int, default=2026)
    s1s.add_argument("--baseline-until", default="2025-08", help="the last month of each pixel's own normal")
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

    if args.cmd == "s1":
        radar_main(url, zones, client, args.before, args.after, args.baseline_until)
        return

    if args.cmd == "s1-fetch":
        box, folder = mosaic_folder(zones)
        y, m = map(int, args.from_month.split("-"))
        y1, m1 = map(int, args.to_month.split("-"))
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

    results: list[layers.SpanChange] = []
    for chunk, arrays, tf in s2_tiles(zones, client, (args.before, args.after)):
        for z in chunk:
            results.append(layers.span_change(z, arrays[0], arrays[1], tf))

    t_start, t_end = f"{args.before}-06-01", f"{args.after}-08-31"
    rows = [(r.span_id, r.residual, r.changed_m2, r.geom_3067.wkt if r.geom_3067 else None) for r in results]
    # A second row per span: the part of the change that ended as bare ground, as its share of the change.
    bare = [(r.span_id, (r.bare_m2 / r.changed_m2 if r.changed_m2 else 0.0) if r.checked else None, r.bare_m2,
             r.bare_geom_3067.wkt if r.bare_geom_3067 else None) for r in results]
    with psycopg.connect(url) as conn:
        upsert_observations(conn, layers.S2_SOURCE, "terrain", t_start, t_end, rows)
        upsert_observations(conn, layers.S2_BARE_SOURCE, "terrain", t_start, t_end, bare)
    checked = [r for r in results if r.checked]
    print(json.dumps({
        "spans": len(results),
        "checked": len(checked),
        "unchecked": len(results) - len(checked),
        "spans_with_change": sum(1 for r in checked if r.changed_m2),
        "changed_ha_in_corridor": round(sum(r.changed_m2 or 0 for r in checked) / 10000, 2),
        "of_it_bare_ground_ha": round(sum(r.bare_m2 or 0 for r in checked) / 10000, 2),
        "spans_with_bare_ground": sum(1 for r in checked if r.bare_m2),
        "window": [t_start, t_end],
    }, indent=2))


def s2_tiles(zones, client, years):
    """Yields (spans, one array per year, transform): Sentinel-2 summer tiles of six consecutive spans,
    each tile the snapped bounds of its spans' zones, fetched once and cached."""
    import rasterio

    from . import sentinel

    for i in range(0, len(zones), 6):
        chunk = zones[i:i + 6]
        b = [z.zone.bounds for z in chunk]
        box = sentinel.Box.snapped(min(x[0] for x in b), min(x[1] for x in b), max(x[2] for x in b), max(x[3] for x in b))
        name = f"{int(box.minx)}_{int(box.miny)}_{box.width}x{box.height}.tif"
        arrays, tf = [], None
        for year in years:
            path = sentinel.fetch_s2_summer(client, box, year, RAW / "s2" / str(year) / name)
            with rasterio.open(path) as ds:
                arrays.append(ds.read())
                tf = ds.transform
        yield chunk, arrays, tf


def mosaic_folder(zones):
    """The box of the whole line's zones on the 20 m grid and the folder of its Sentinel-1 monthly mosaics."""
    from . import sentinel

    bounds = [z.zone.bounds for z in zones]
    box = sentinel.Box.snapped(min(b[0] for b in bounds), min(b[1] for b in bounds),
                               max(b[2] for b in bounds), max(b[3] for b in bounds))
    return box, RAW / "s1" / f"{int(box.minx)}_{int(box.miny)}_{box.width}x{box.height}"


def radar_main(url: str, zones, client, before: int, after: int, baseline_until: str) -> None:
    """gg-layers s1: each span's Sentinel-1 season score from the monthly mosaics, written as observations (P-2)."""
    import calendar

    import numpy as np
    import psycopg
    import rasterio
    from rasterio.features import geometry_mask

    from . import layers, radar, sentinel
    from .db import upsert_observations

    _, folder = mosaic_folder(zones)
    months, vv, vh, skipped, tf = [], [], [], [], None
    for path in sorted(folder.glob("*.tif")):
        with rasterio.open(path) as ds:
            bands, tf = ds.read(), ds.transform
        if np.isfinite(bands[1]).mean() < 0.5:
            skipped.append(path.stem)  # a month not published yet is an empty mosaic
            continue
        year, month = map(int, path.stem.split("-"))
        months.append((year, month))
        vv.append(bands[0])
        vh.append(bands[1])
    if not months:
        raise SystemExit("no Sentinel-1 mosaics under data/raw/s1; run gg-layers s1-fetch first")
    by, bm = map(int, baseline_until.split("-"))
    order = np.array([y * 12 + m for y, m in months])
    month_of = np.array([m for _, m in months])
    baseline = order <= by * 12 + bm
    evaluated = [months[i] for i in np.flatnonzero(~baseline)]
    if baseline.sum() < 24 or len(evaluated) < radar.MIN_MONTHS:
        raise SystemExit(f"too few months: {int(baseline.sum())} in the baseline, {len(evaluated)} after it")

    z = []
    for stack in (np.stack(vv), np.stack(vh)):
        normal, spread = radar.seasonal_normal(stack, month_of, baseline)
        z.append(radar.anomalies(stack[~baseline], month_of[~baseline], normal, spread))
    height, width = z[0].shape[1:]
    z = np.concatenate(z).reshape(2 * len(evaluated), -1)
    features = [f"{pol} {y}-{m:02d}" for pol in ("VV", "VH") for y, m in evaluated]

    # Where the Sentinel-2 summer rule saw change and where it saw unchanged vegetation, on the same 20 m grid.
    seen = np.zeros((height, width), dtype=bool)
    stable = np.zeros((height, width), dtype=bool)
    for _, arrays, t2 in s2_tiles(zones, client, (before, after)):
        ch, valid, _ = layers.changed_pixels(arrays[0], arrays[1])
        c0, r0 = int(round((t2.c - tf.c) / sentinel.GRID_M)), int(round((tf.f - t2.f) / sentinel.GRID_M))
        h2, w2 = ch.shape
        if c0 < 0 or r0 < 0 or r0 + h2 > height or c0 + w2 > width:
            raise SystemExit("a Sentinel-2 tile lies outside the Sentinel-1 mosaic; fetch both for the same line")
        seen[r0:r0 + h2, c0:c0 + w2] |= ch
        stable[r0:r0 + h2, c0:c0 + w2] |= valid & ~ch & (arrays[0][1] >= layers.NDVI_BEFORE_MIN)
    stable &= ~seen

    def flat(geom) -> np.ndarray:
        return np.flatnonzero(geometry_mask([geom], out_shape=(height, width), transform=tf, invert=True))

    zone_px = [flat(zn.zone) for zn in zones]
    corridor_px = [np.intersect1d(flat(zn.corridor), zone_px[i]) for i, zn in enumerate(zones)]
    beside_px = [np.setdiff1d(zone_px[i], corridor_px[i]) for i in range(len(zones))]

    def grid_of(px: np.ndarray) -> np.ndarray:
        out = np.zeros(height * width, dtype=bool)
        out[px] = True
        return out.reshape(height, width)

    changed = np.zeros((height, width), dtype=bool)  # the Sentinel-2 change as the patches its own rule keeps
    for px in zone_px:
        changed |= layers.drop_small_patches(seen, grid_of(px))

    kinds = {
        "corridor": radar.score_class(z, corridor_px, changed.ravel(), stable.ravel()),
        "beside": radar.score_class(z, beside_px, changed.ravel(), stable.ravel()),
    }

    rows, flagged_m2, s2_changed_spans = [], {}, set()
    for i, zn in enumerate(zones):
        score = np.full(height * width, np.nan)
        score[corridor_px[i]] = kinds["corridor"].scores[i]
        score[beside_px[i]] = kinds["beside"].scores[i]
        with np.errstate(invalid="ignore"):
            over = (score >= radar.SCORE_THRESHOLD).reshape(height, width)
        in_corridor = layers.drop_small_patches(over, grid_of(zone_px[i])) & grid_of(corridor_px[i])
        own = kinds["corridor"].scores[i]
        if changed.ravel()[corridor_px[i]].any():
            s2_changed_spans.add(zn.span_id)
        if len(own) == 0 or np.isfinite(own).mean() < radar.MIN_VALID_SHARE:
            rows.append((zn.span_id, None, None, None))
            continue
        geom = layers.pixels_geom(in_corridor, tf)
        flagged_m2[zn.span_id] = float(in_corridor.sum() * layers.PIXEL_M2)
        rows.append((zn.span_id, float(np.nanmedian(own)), flagged_m2[zn.span_id], geom.wkt if geom else None))

    (y0, m0), (y1, m1) = evaluated[0], evaluated[-1]
    t_start, t_end = f"{y0}-{m0:02d}-01", f"{y1}-{m1:02d}-{calendar.monthrange(y1, m1)[1]}"
    with psycopg.connect(url) as conn:
        upsert_observations(conn, radar.S1_SOURCE, "terrain", t_start, t_end, rows)

    def rates(k: radar.ClassScores) -> dict:
        return {
            "pixels_where_s2_saw_change": int(len(k.changed)),
            "pixels_where_s2_saw_none": int(len(k.unchanged)),
            "flagged_share_by_threshold": {
                str(th): {"s2_change": round(float((k.changed >= th).mean()), 3) if len(k.changed) else None,
                          "s2_none": round(float((k.unchanged >= th).mean()), 3) if len(k.unchanged) else None}
                for th in (2.0, radar.SCORE_THRESHOLD, 3.0)
            },
            "strongest_weights": {features[j]: round(float(k.weights[j]), 2)
                                  for j in np.argsort(-np.abs(k.weights))[:6] if k.weights[j] != 0},
        }

    checked = set(flagged_m2)
    with_flag = {s for s, a in flagged_m2.items() if a > 0}
    both, s2_only = with_flag & s2_changed_spans, (s2_changed_spans & checked) - with_flag
    s1_only = with_flag - s2_changed_spans
    print(json.dumps({
        "mosaics": len(months), "skipped_empty": skipped,
        "baseline_months": int(baseline.sum()), "evaluated": [f"{y}-{m:02d}" for y, m in evaluated],
        "window": [t_start, t_end],
        "spans": len(zones), "checked": len(checked), "unchecked": len(zones) - len(checked),
        "threshold": radar.SCORE_THRESHOLD,
        "spans_flagged_in_corridor": len(with_flag),
        "flagged_ha_in_corridor": round(sum(flagged_m2.values()) / 10000, 2),
        "against_sentinel2_per_span": {
            "s2_change_and_radar": len(both), "s2_change_radar_silent": len(s2_only),
            "radar_only": len(s1_only), "neither": len(checked - with_flag - s2_changed_spans),
        },
        "per_pixel_with_the_span_left_out": {name: rates(k) for name, k in kinds.items()},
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
    """gg-events: events from the observations and the explainers, written in place to DATABASE_URL (P-10, P-4)."""
    import argparse
    from dataclasses import replace
    from datetime import datetime, timezone

    import psycopg
    from shapely import STRtree, wkt

    from . import events, explainers, layers, radar
    from .db import (line_km, read_changes, read_engine_events, read_event_inputs, read_explainers, read_level,
                     upsert_cost_params, write_events)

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
        spans = read_event_inputs(conn, layers.S2_SOURCE, (radar.S1_SOURCE,))
        if not spans:
            raise SystemExit("no observations in the database; run gg-layers s2 first")
        changes = {sid: (wkt.loads(g), t0, t1) for sid, (g, t0, t1) in read_changes(conn, layers.S2_SOURCE).items()}
        bare = {sid: wkt.loads(g) for sid, (g, _, _) in read_changes(conn, layers.S2_BARE_SOURCE).items()}
        known = read_explainers(conn, ("metsakeskus:", "simulated:worklist:"))
        km = line_km(conn)

    # What the explainers say about each change: all of them decide the event; the subsets are for the rates.
    index = STRtree([e.geom for e in known]) if known else None

    def near(change) -> list:
        return [known[i] for i in index.query(change.buffer(explainers.TOLERANCE_M))] if index is not None else []

    subsets = {
        "all_explainers_with_the_simulated_work_list": lambda e: True,
        "open_data": lambda e: not e.simulated,
        "open_data_without_the_own_project": lambda e: not e.simulated and not e.own_project,
    }
    told, rate_events, rate_m2 = {}, dict.fromkeys(subsets, 0), dict.fromkeys(subsets, 0.0)
    for sid, (change, t0, t1) in changes.items():
        candidates = near(change)
        told[sid] = explainers.explain(change, t0, t1, candidates, bare.get(sid))
        for name, keep in subsets.items():
            subset = [e for e in candidates if keep(e)]
            rate_events[name] += explainers.explain(change, t0, t1, subset, bare.get(sid)).explained
            rate_m2[name] += explainers.area_explained([(change, t0, t1, bare.get(sid))], subset)
    spans = [replace(s, verdict=events.Verdict(told[s.span_id].explained,
                                               told[s.span_id].explainer.exp_id if told[s.span_id].explainer else None,
                                               told[s.span_id].rejected))
             if s.span_id in told and (told[s.span_id].explained or told[s.span_id].explainer is not None) else s
             for s in spans]

    desired = events.evaluate(spans, params, level, now)
    with psycopg.connect(url) as conn:
        plan = events.plan_writes(read_engine_events(conn), desired)
        if not args.dry_run:
            upsert_cost_params(conn, params)
            write_events(conn, plan)

    checked = sum(s.seen for s in spans)
    capacity = params.levels[level].capacity_hybrid
    taus = {k: events.threshold(checked, capacity, layers=k) for k in (1, 2)} if checked else {}
    unexplained = [e for e in desired if e.state == "unexplained"]
    explained = [e for e in desired if e.state == "explained"]
    by_span = {s.span_id: s for s in spans}
    second_checked = sum(any(c.checked for c in s.confirmations) for s in spans)
    confirmed = sorted(e.span_id for e in unexplained
                       if any(c.checked and c.changed_m2 > 0 for c in by_span[e.span_id].confirmations))
    waits = sorted({e.action_costs["wait_free"]["delay_h"] for e in desired
                    if e.action_costs and e.action_costs["wait_free"]["delay_h"] is not None})
    by_action: dict[str, int] = {}
    for e in desired:
        by_action[str(e.recommended_action)] = by_action.get(str(e.recommended_action), 0) + 1
    reasons: dict[str, int] = {}
    for e in unexplained:
        for r in e.explanation_rejected:
            reasons[r] = reasons.get(r, 0) + 1
    changed_m2 = sum(change.area for change, _, _ in changes.values())
    with_change = len(changes)

    def per_100_km_a_month(count: int) -> float | None:
        # The Sentinel-2 layer compares two summers a year apart, so its events are a year's.
        return round(count / km * 100 / 12, 2) if km else None

    print(json.dumps({
        "now": now.isoformat(timespec="minutes"),
        "level": level,
        "source": layers.S2_SOURCE,
        "confirming_source": radar.S1_SOURCE,
        "spans_observed": len(spans),
        "spans_checked": checked,
        "spans_checked_by_the_confirming_source": second_checked,
        "hybrid_threshold_tau": {f"{k}_source{'s' if k > 1 else ''}": round(t, 3)
                                 for k, t in taus.items() if t != float("inf")},
        "unexplained_confirmed_by_the_second_source": len(confirmed),
        "events": {
            "explained": len(explained),
            "unexplained_hybrid": sum(e.queue == "hybrid" for e in unexplained),
            "unexplained_maintenance": sum(e.queue == "maintenance" for e in unexplained),
            "unchecked": sum(e.state == "unchecked" for e in desired),
        },
        "hybrid": [{"span_id": e.span_id, "p": e.p, "score": e.score, "recommended": e.recommended_action}
                   for e in unexplained if e.queue == "hybrid"],
        "explanation": {
            "explainers_known": {
                "forest_use_declarations": sum(e.kind == explainers.DECLARATION for e in known),
                "of_them_the_own_project_purpose_code": sum(e.own_project for e in known),
                "simulated_work_list_rows": sum(e.simulated for e in known),
            },
            "spans_with_change": with_change,
            "changed_ha": round(changed_m2 / 10000, 2),
            "of_it_bare_ground_ha": round(sum(g.area for g in bare.values()) / 10000, 2),
            "explained_share_of_the_changed_area": {name: round(m2 / changed_m2, 3) if changed_m2 else None
                                                    for name, m2 in rate_m2.items()},
            "explained_share_of_the_spans_with_change": {name: round(n / with_change, 3) if with_change else None
                                                         for name, n in rate_events.items()},
            "explained_spans": rate_events,
            "claims_rejected": reasons,
        },
        "unexplained_per_100_km_a_month": {
            "as_written_with_the_simulated_work_list": per_100_km_a_month(len(unexplained)),
            "open_data_only": per_100_km_a_month(with_change - rate_events["open_data"]),
            "note": "an upper bound for false alarms: nobody has yet looked which of these are real",
        },
        "recommended_actions": by_action,
        "wait_free_delay_h": waits,
        "line_km": km,
        "written": None if args.dry_run else {
            "inserted": len(plan.inserts), "updated": len(plan.updates), "unchanged": plan.unchanged,
        },
        "would_write": {"insert": len(plan.inserts), "update": len(plan.updates), "unchanged": plan.unchanged}
        if args.dry_run else None,
        "not_observed_anymore": plan.not_observed,
    }, indent=2))


def explainers_main() -> None:
    """gg-explainers: the forest-use declarations near the line and the simulated work list, written in place (P-4)."""
    from datetime import date, datetime, timezone

    import psycopg
    from shapely import prepare, wkt
    from shapely.ops import unary_union

    from . import explainers, layers
    from .db import read_span_zones, upsert_explainers

    url = sources.env("DATABASE_URL")
    area = json.loads((ROOT / "data" / "demo_area.json").read_text())
    with psycopg.connect(url) as conn:
        zones = read_span_zones(conn, grid.REFERENCE_OUTER_M)
        first = conn.execute("SELECT min(t_start) FROM observation WHERE source = %s AND NOT simulated",
                             (layers.S2_SOURCE,)).fetchone()[0]
    if not zones:
        raise SystemExit("no spans in the database; run gg-grid first")
    valid_at = first or datetime(2025, 6, 1, tzinfo=timezone.utc)
    corridors = [(sid, wkt.loads(corridor)) for sid, corridor, _, _ in zones]
    slab = unary_union([wkt.loads(zone) for _, _, _, zone in zones]).buffer(explainers.TOLERANCE_M)
    prepare(slab)
    minx, miny, maxx, maxy = slab.bounds

    cache = RAW / "explainers" / f"forestusedeclaration_{int(minx)}_{int(miny)}_{date.today().isoformat()}.json"
    features = sources.fetch_wfs(sources.env("GG_METSAKESKUS_WFS_URL"), "v1:forestusedeclaration",
                                 (minx, miny, maxx, maxy),
                                 "FORESTUSEDECLARATIONNUMBER,STANDNUMBER,STANDNUMBEREXTENSION", cache)
    valid = explainers.declarations(features, valid_at)
    declared = [e for e in valid if slab.intersects(e.geom)]

    osm = sources.fetch_osm_ways([area["osm_line_way"], area["osm_parallel_way"]], RAW / "osm" / "demo_ways.json")
    parallel = LineString(sources.osm_way(osm, area["osm_parallel_way"])[0])
    work = []
    for section in json.loads((ROOT / "data" / "simulated_worklist.json").read_text())["sections"]:
        work += explainers.worklist(
            corridors, parallel, grid.CORRIDOR_PARALLEL_M, section["from_span"], section["to_span"],
            datetime.fromisoformat(section["valid_from"]).replace(tzinfo=timezone.utc),
            datetime.fromisoformat(section["valid_to"]).replace(tzinfo=timezone.utc),
        )

    with psycopg.connect(url) as conn:
        ids = upsert_explainers(conn, declared + work)

    in_corridor = unary_union([c for _, c in corridors]).buffer(explainers.TOLERANCE_M)
    prepare(in_corridor)
    print(json.dumps({
        "valid_at": valid_at.date().isoformat(),
        "declarations_in_the_box": len(features),
        "of_them_valid_at_the_window_or_later": len(valid),
        "of_them_within_150_m_of_the_line": len(declared),
        "of_them_touching_a_corridor": sum(in_corridor.intersects(e.geom) for e in declared),
        "of_them_the_own_project_purpose_code": sum(e.own_project for e in declared),
        "arrived_after_the_window_started": sum(e.valid_from > valid_at for e in declared),
        "simulated_work_list_rows": len(work),
        "simulated_work_list_ha": round(sum(e.geom.area for e in work) / 10000, 1),
        "explainers_written": len(ids),
        "cache": str(cache.relative_to(ROOT)),
    }, indent=2))


def terrain_main() -> None:
    """gg-terrain: each span's water, wet ground, walk from a car road and visit cost, written to the span (P-3)."""
    import statistics as st

    import psycopg
    from shapely import wkt

    from . import events, terrain
    from .db import read_span_lines, write_span_terrain

    url = sources.env("DATABASE_URL")
    area = json.loads((ROOT / "data" / "demo_area.json").read_text())
    config = json.loads((ROOT / "data" / "cost_params.json").read_text())
    walk = terrain.WalkParams.from_json(config["visit"])
    base_eur = events.Params.from_json(config).levels["normal"].visit_dedicated_eur

    with psycopg.connect(url) as conn:
        spans = [(sid, wkt.loads(line), wkt.loads(corridor)) for sid, line, corridor in read_span_lines(conn)
                 if corridor is not None]
    if not spans:
        raise SystemExit("no spans in the database; run gg-grid first")
    xs = [v for _, line, _ in spans for v in (line.bounds[0], line.bounds[2])]
    ys = [v for _, line, _ in spans for v in (line.bounds[1], line.bounds[3])]
    margin = walk.search_m + 200
    box = (min(xs) - margin, min(ys) - margin, max(xs) + margin, max(ys) + margin)

    water, wet, roads = [], [], []
    for sheet in area["mtk_sheets"]:
        path = sources.mtk_sheet(sheet, RAW / "mtk" / "2025")
        water += sources.mtk_features(path, "m", "p", terrain.WATER_CLASSES, box)
        wet += sources.mtk_features(path, "m", "p", terrain.WET_CLASSES, box)
        roads += sources.mtk_features(path, "l", "v", terrain.CAR_ROAD_CLASSES, box)
    if not roads:
        raise SystemExit("no car roads read from the map sheets; check GG_MTK_BASE_URL and data/raw/mtk")

    result = terrain.span_terrain(spans, water, wet, roads, base_eur, walk)
    with psycopg.connect(url) as conn:
        write_span_terrain(conn, [(r.span_id, r.water_share, r.wet_ground, r.walk.minutes, r.visit_cost_eur)
                                  for r in result])

    corridor_m2 = {sid: corridor.area for sid, _, corridor in spans}
    total = sum(corridor_m2.values())
    walks = [r.walk.minutes for r in result if r.walk.minutes is not None]
    metres = [r.walk.metres for r in result if r.walk.metres is not None]
    costs = [r.visit_cost_eur for r in result]
    print(json.dumps({
        "spans": len(result),
        "features_read": {"water": len(water), "wet": len(wet), "car_roads": len(roads)},
        "water_share_of_all_corridors": round(sum(r.water_share * corridor_m2[r.span_id] for r in result) / total, 4),
        "wet_share_of_all_corridors": round(sum(r.wet_share * corridor_m2[r.span_id] for r in result) / total, 4),
        "spans_mostly_water_unchecked": [r.span_id for r in result if r.water_share >= events.WATER_UNCHECKED_SHARE],
        "spans_with_some_water": sum(r.water_share > 0 for r in result),
        "spans_on_wet_ground": sum(r.wet_ground for r in result),
        "spans_across_water_or_without_a_road": [r.span_id for r in result if r.walk.minutes is None],
        "spans_whose_nearest_road_is_across_water": sum(r.walk.across_water for r in result),
        "walk_m": {"median": round(st.median(metres), 0), "max": round(max(metres), 0),
                   "within_500_m": sum(m <= 500 for m in metres)} if metres else None,
        "walk_min": {"median": round(st.median(walks), 1), "p90": round(sorted(walks)[int(0.9 * (len(walks) - 1))], 1),
                     "max": round(max(walks), 1)} if walks else None,
        "visit_cost_eur": {"base": base_eur, "min": min(costs), "median": st.median(costs), "max": max(costs)},
    }, indent=2))
