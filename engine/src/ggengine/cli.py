"""Command line entry points of the engine."""

from __future__ import annotations

import json
import os
import statistics
from pathlib import Path

from shapely.geometry import LineString

from . import grid, sources
from .runlog import recorded

ROOT = Path(__file__).resolve().parents[3]  # the repository root
RAW = ROOT / "data" / "raw"


def demo_area() -> dict:
    """The demo area (GG_DEMO_AREA, default data/demo_area.json) with its lines in one shape: an area of one
    line written the earlier way (osm_line_way, osm_parallel_way) becomes a list of one line without a code."""
    path = Path(os.environ.get("GG_DEMO_AREA") or (ROOT / "data" / "demo_area.json"))
    area = json.loads(path.read_text())
    if "lines" not in area:
        area = {**area, "simulated_worklist": area.get("simulated_worklist", True), "lines": [{
            "line_id": area["line_id"], "code": "", "voltage_kv": area["voltage_kv"],
            "osm_ways": [area["osm_line_way"]], "osm_parallel_way": area.get("osm_parallel_way"),
            "chainage_from": area["chainage_from"],
        }]}
    return area


def operator_opening(area: dict, names: list[str]):
    """The union of the operator's right-of-way areas of these names, or None when the file is not here."""
    from shapely.geometry import shape
    from shapely.ops import unary_union

    rel = area.get("operator_areas")
    if not rel or not names:
        return None
    path = ROOT / rel
    if not path.exists():
        return None
    feats = json.loads(path.read_text())["features"]
    geoms = [shape(f["geometry"]) for f in feats if f["properties"]["name"] in names]
    return unary_union(geoms) if geoms else None


def merged_line(osm: dict, way_ids: list[int]) -> tuple[LineString, list[int], dict]:
    """The ways of one line joined end to end (they share their end nodes), its node ids and the first way's tags."""
    from shapely.ops import linemerge

    parts, nodes, tags = [], [], {}
    for wid in way_ids:
        coords, way_nodes, way_tags = sources.osm_way(osm, wid)
        parts.append(LineString(coords))
        nodes += [n for n in way_nodes if n not in nodes]
        tags = tags or way_tags
    merged = linemerge(parts) if len(parts) > 1 else parts[0]
    if merged.geom_type != "LineString":
        raise SystemExit(f"OSM ways {way_ids} do not join into one line; list them so they share end nodes")
    return merged, nodes, tags


@recorded("gg-grid")
def grid_main() -> None:
    """gg-grid: the demo area's lines, towers and spans from MML and OSM, written to DATABASE_URL if set."""
    area = demo_area()
    way_ids = sorted({w for ln in area["lines"] for w in ln["osm_ways"]}
                     | {ln["osm_parallel_way"] for ln in area["lines"] if ln.get("osm_parallel_way")})
    cache = RAW / "osm" / ("demo_ways.json" if way_ids == [33691045, 33691046] else
                           "demo_ways_" + "_".join(str(w) for w in way_ids) + ".json")
    osm = sources.fetch_osm_ways(way_ids, cache)

    poles: list[tuple[float, float]] = []
    for sheet in area["mtk_sheets"]:
        poles += sources.mtk_hv_poles(sources.mtk_sheet(sheet, RAW / "mtk" / "2025"))

    url = os.environ.get("DATABASE_URL")
    summaries = []
    for ln in area["lines"]:
        merged, nodes, tags = merged_line(osm, ln["osm_ways"])
        line = grid.orient(merged, ln["chainage_from"])
        parallel = LineString(sources.osm_way(osm, ln["osm_parallel_way"])[0]) if ln.get("osm_parallel_way") else None
        opening = operator_opening(area, ln.get("operator_right_of_way", []))
        osm_towers = sources.osm_towers(osm, nodes)
        towers = grid.match_towers(line, grid.towers_from_poles(line, osm_towers, poles), poles, code=ln["code"])
        spans = grid.build_spans(towers, parallel, code=ln["code"], opening=opening,
                                 corridor_m=grid.CORRIDOR_400_M if ln["voltage_kv"] >= 400 else grid.CORRIDOR_PARALLEL_M)
        lengths = [s.geom.length for s in spans]
        corridor_ha = sum(s.corridor.area for s in spans) / 10000
        summaries.append({
            "line_id": ln["line_id"],
            "osm_voltage": tags.get("voltage"),
            "osm_ref": tags.get("ref"),
            "line_km": round(line.length / 1000, 2),
            "towers": len(towers),
            "towers_from_mtk": sum(t.source == "mtk" for t in towers),
            "towers_from_osm": sum(t.source == "osm" for t in towers),
            "plate_numbers_from_osm": sum(t.number != str(t.ordinal) for t in towers),
            "spans": len(spans),
            "span_m_median": round(statistics.median(lengths), 1) if lengths else None,
            "span_m_max": round(max(lengths), 1) if lengths else None,
            "corridor": "the operator's right-of-way" if opening is not None else "a buffer",
            "corridor_ha": round(corridor_ha, 1),
        })
        if url:
            import psycopg

            from .db import upsert_grid

            with psycopg.connect(url) as conn:
                upsert_grid(conn, ln["line_id"], ln["voltage_kv"], towers, spans)
    print(json.dumps({"mtk_hv_poles_read": len(poles), "lines": summaries,
                      "written_to_database": bool(url)}, indent=2))


@recorded("gg-layers")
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
    pf = sub.add_parser("s1-pass-fetch", help="every Sentinel-1 pass over the line at 10 m, per relative orbit, with its weather")
    pf.add_argument("--from-day", default="2022-09-01", help="the first day of the passes, the start of each pixel's normal")
    pf.add_argument("--to-day", help="the day after the last pass (default: tomorrow, UTC)")
    pf.add_argument("--workers", type=int, default=4)
    sf = sub.add_parser("s2-scene-fetch", help="every Sentinel-2 day of each snow-free season over the line, clear-ground NDMI")
    sf.add_argument("--from-year", type=int, default=2019)
    sf.add_argument("--to-year", type=int, default=2026)
    sf.add_argument("--workers", type=int, default=4)
    rw = sub.add_parser("row-watch", help="every pass: persistent metal in the right-of-way against its accepted state")
    rw.add_argument("--year", type=int, default=2026)
    rs = sub.add_parser("row-state", help="bare ground inside the operator's right-of-way in the newest summer (P-17)")
    rs.add_argument("--year", type=int, default=2026)
    sc_ = sub.add_parser("s2-scene", help="Sentinel-2 per clear scene against each pixel's own earlier summers, as observations")
    sc_.add_argument("--dry-run", action="store_true", help="measure and print, write nothing")
    sc_.add_argument("--season", type=int, help="write this season's result instead of the newest (a replay)")
    pa = sub.add_parser("s1-pass", help="the per-pass radar: every pass compared, the evidence per span, as observations")
    pa.add_argument("--from-day", default="2022-09-01")
    pa.add_argument("--evaluate-from", default="2025-09-01", help="passes before it are each pixel's normal")
    pa.add_argument("--dry-run", action="store_true", help="measure and print, write nothing")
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

    if args.cmd == "row-watch":
        row_watch_main(url, zones, args.year)
        return

    if args.cmd == "row-state":
        row_state_main(url, zones, client, args.year)
        return

    if args.cmd == "s2-scene":
        scene_main(url, zones, args.dry_run, args.season)
        return

    if args.cmd == "s2-scene-fetch":
        scene_fetch_main(zones, args.from_year, args.to_year, args.workers)
        return

    if args.cmd == "s1-pass":
        pass_main(url, zones, args.from_day, args.evaluate_from, args.dry_run)
        return

    if args.cmd == "s1-pass-fetch":
        pass_fetch_main(zones, args.from_day, args.to_day, args.workers)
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

    for chunk in chunks_of_six(zones):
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


PASS_RAW = RAW / "s1_pass"


def pass_tiles(zones):
    """The tiles of the per-pass radar: the same six-span boxes as the Sentinel-2 tiles, fetched at 10 m."""
    from . import sentinel

    out = []
    for chunk in chunks_of_six(zones):
        b = [z.zone.bounds for z in chunk]
        out.append((chunk, sentinel.Box.snapped(min(x[0] for x in b), min(x[1] for x in b),
                                                max(x[2] for x in b), max(x[3] for x in b))))
    return out


def chunks_of_six(zones):
    """Consecutive spans six at a time, never across two lines, so a tile stays a narrow box along one line."""
    out, cur = [], []
    for z in zones:
        if cur and (len(cur) == 6 or grid.line_code(cur[-1].span_id) != grid.line_code(z.span_id)):
            out.append(cur)
            cur = []
        cur.append(z)
    if cur:
        out.append(cur)
    return out


def line_polygon_ll(zones) -> str:
    """The line's bounding box in longitude and latitude as WKT, for the catalogue."""
    from pyproj import Transformer

    to_ll = Transformer.from_crs("EPSG:3067", "EPSG:4326", always_xy=True)
    xs = [v for z in zones for v in (z.zone.bounds[0], z.zone.bounds[2])]
    ys = [v for z in zones for v in (z.zone.bounds[1], z.zone.bounds[3])]
    pts = [to_ll.transform(x, y) for x, y in ((min(xs), min(ys)), (max(xs), min(ys)), (max(xs), max(ys)), (min(xs), max(ys)))]
    lon0, lon1 = min(p[0] for p in pts) - 0.01, max(p[0] for p in pts) + 0.01
    lat0, lat1 = min(p[1] for p in pts) - 0.01, max(p[1] for p in pts) + 0.01
    return f"POLYGON(({lon0:.4f} {lat0:.4f},{lon1:.4f} {lat0:.4f},{lon1:.4f} {lat1:.4f},{lon0:.4f} {lat1:.4f},{lon0:.4f} {lat0:.4f}))"


# The Petajavesi line's caches were written before areas had keys; they keep their names.
LEGACY_AREA = "bdf7d5b6a5"  # area_key of the Petajavesi line


def catalogue_name(polygon: str, a, b) -> str:
    k = area_key(polygon)
    return f"{a}_{b}.json" if k == LEGACY_AREA else f"{k}_{a}_{b}.json"


def weather_name(polygon: str, t0, t1) -> str:
    k = area_key(polygon)
    return f"{t0}_{t1}.json" if k == LEGACY_AREA else f"{k}_{t0}_{t1}.json"


def area_key(polygon: str) -> str:
    """A short stable name for an area's caches, so two demo areas never share a catalogue or a weather file."""
    import hashlib

    return hashlib.sha256(polygon.encode()).hexdigest()[:10]


def read_passes(from_day: str, to_day: str | None, polygon: str):
    """All unambiguous passes over the line from the catalogue (cached per year; the current year per day)."""
    from datetime import date, datetime, timedelta, timezone

    from . import overpass_fetch as of

    t0 = date.fromisoformat(from_day)
    t_end = date.fromisoformat(to_day) if to_day else datetime.now(timezone.utc).date() + timedelta(days=1)
    products, y = [], t0.year
    while date(y, 1, 1) < t_end:
        a, b = max(t0, date(y, 1, 1)), min(t_end, date(y + 1, 1, 1))
        products += of.fetch_catalogue(polygon, a, b, PASS_RAW / "catalogue" / catalogue_name(polygon, a, b))
        y += 1
    keep, dropped = of.unambiguous(of.parse_catalogue(products))
    return keep, dropped, t0, t_end


def pass_fetch_main(zones, from_day: str, to_day: str | None, workers: int) -> None:
    """gg-layers s1-pass-fetch: every pass's 10 m image per tile, relative orbit and year, and the weather (T40)."""
    from collections import defaultdict
    from concurrent.futures import ThreadPoolExecutor
    from datetime import timedelta

    from . import overpass_fetch as of
    from . import sentinel

    polygon = line_polygon_ll(zones)
    passes, dropped, t0, t_end = read_passes(from_day, to_day, polygon)
    groups = defaultdict(list)  # (orbit, direction, year) -> days
    for q in passes:
        groups[(q.orbit, q.direction, q.start.year)].append(q.day)
    tiles = pass_tiles(zones)
    jobs = [(box, o, d, y, sorted(days)) for _, box in tiles for (o, d, y), days in sorted(groups.items())]
    clients = [sentinel.Cdse() for _ in range(max(1, workers))]

    def run(i_job):
        i, (box, o, d, y, days) = i_job
        tag = f"{int(box.minx)}_{int(box.miny)}_{box.width}x{box.height}_o{o}_{y}_{len(days)}"
        _, got = of.fetch_passes(clients[i % len(clients)], box, d, days, PASS_RAW / "img", tag)
        return len(got)

    with ThreadPoolExecutor(max_workers=len(clients)) as pool:
        got = list(pool.map(run, enumerate(jobs)))
    from pyproj import Transformer

    cx = sum((z.zone.bounds[0] + z.zone.bounds[2]) / 2 for z in zones) / len(zones)
    cy = sum((z.zone.bounds[1] + z.zone.bounds[3]) / 2 for z in zones) / len(zones)
    lon, lat = Transformer.from_crs("EPSG:3067", "EPSG:4326", always_xy=True).transform(cx, cy)
    weather = of.fetch_weather(round(lat, 3), round(lon, 3), t0 - timedelta(days=7), t_end,
                               PASS_RAW / "weather" / weather_name(polygon, t0, t_end))
    print(json.dumps({
        "passes": len(passes), "dropped_same_direction_same_day": len(dropped),
        "orbits": sorted({q.orbit for q in passes}), "last_pass": passes[-1].start.isoformat(timespec="minutes") if passes else None,
        "tiles": len(tiles), "requests": len(jobs), "samples_received": sum(got),
        "requests_sent_now": sum(c.requests for c in clients),
        "processing_units_spent_now": round(sum(c.pu_spent for c in clients), 1),
        "weather_days": len(weather), "weather_point": [round(lat, 3), round(lon, 3)],
    }, indent=2))


SCENE_RAW = RAW / "s2_scene"
SEASON = ((5, 1), (10, 31))  # the snow-free season in which Sentinel-2 can compare the ground


def s2_scene_tiles(zones):
    """The Sentinel-2 tiles (the same six-span boxes as the summer tiles, on the 20 m grid)."""
    return pass_tiles(zones)


def scene_days(polygon: str, year: int) -> list[str]:
    from datetime import date

    from . import overpass_fetch as of

    t0, t1 = date(year, *SEASON[0]), date(year, SEASON[1][0], SEASON[1][1])
    from datetime import datetime, timedelta, timezone

    today = datetime.now(timezone.utc).date()
    t1 = min(t1 + timedelta(days=1), today + timedelta(days=1))
    key = f"{t0}_{t1}" if t1 <= today - timedelta(days=30) else f"{t0}_{t1}_{today}"
    name = f"{key}.json" if area_key(polygon) == LEGACY_AREA else f"{area_key(polygon)}_{key}.json"
    return of.parse_s2_catalogue(of.fetch_s2_catalogue(polygon, t0, t1, SCENE_RAW / "catalogue" / name))


def row_watch_main(url: str, zones, year: int) -> None:
    """gg-layers row-watch: on every Sentinel-1 pass of `year`, the persistent metal in each span's right-of-way
    (towers left out) against its accepted state: the summer, or the 30 days after a person's latest decision on
    the span's right-of-way finding. Growth seen by two orbits at their newest pass raises the site again."""
    from datetime import date, datetime, timedelta, timezone

    import numpy as np
    import psycopg
    import rasterio
    from rasterio.features import geometry_mask
    from shapely import wkt
    from shapely.ops import unary_union

    from . import layers, overpass_fetch as of, rowstate
    from .db import upsert_observations

    with psycopg.connect(url) as conn:
        towers = unary_union([wkt.loads(g).buffer(rowstate.TOWER_M)
                              for (g,) in conn.execute("SELECT ST_AsText(geom) FROM tower").fetchall()])
        # Fields are left out: a ploughed field turns bright in autumn radar, and farming under a line is allowed.
        fields = unary_union([wkt.loads(g) for (g,) in conn.execute(
            """SELECT ST_AsText(geom) FROM explainer WHERE kind = 'field_parcel' AND NOT simulated
               AND valid_from <= %s AND valid_to >= %s""", (f"{year}-12-31", f"{year}-01-01")).fetchall()])
        decided = dict(conn.execute(
            """SELECT e.span_id, max(a.set_at) FROM action a JOIN event e USING (event_id)
               WHERE e.layer = %s AND NOT e.simulated GROUP BY e.span_id""", (rowstate.LAYER,)).fetchall())
    summer = (date(year, 6, 1), date(year, 8, 31))

    def accepted_window(sid: str) -> tuple[date, date]:
        if sid in decided:
            d0 = decided[sid].date()
            return d0, d0 + timedelta(days=30)
        return summer

    orbits = sorted({int(p.name.split("_o")[1].split("_")[0]) for p in (PASS_RAW / "img").glob(f"*_{year}_*.tif")})
    per_span: dict[str, list[dict]] = {}
    for orbit in orbits:
        tiles = []
        for chunk, box in pass_tiles(zones):
            files = sorted((PASS_RAW / "img").glob(f"{int(box.minx)}_{int(box.miny)}_{box.width}x{box.height}_o{orbit}_{year}_*.tif"))
            if not files:
                continue
            days = json.loads(files[0].with_suffix(".json").read_text())["days"]
            if len(days) < rowstate.PERSIST_WINDOW:
                continue
            with rasterio.open(files[0]) as ds:
                a, tf = of.decode_db(ds.read()), ds.transform
            order = np.argsort(days)
            vv = np.stack([a[2 * i] for i in order])
            masks = []
            for z in chunk:
                part = z.corridor.difference(towers).difference(fields)
                if part.is_empty or part.area < 300:
                    continue
                masks.append((z.span_id, geometry_mask([layers._reproject(part, layers._TO_UTM)], out_shape=vv.shape[1:],
                                                       transform=tf, invert=True)))
            tiles.append(([days[i] for i in order], vv, tf, masks))
        if not tiles:
            continue
        all_days = sorted({d for t in tiles for d in t[0]})
        # The line's own level on each pass: the median of every tile's corridor pixels that day.
        ref = {}
        for d in all_days:
            vals = [t[1][t[0].index(d)][m] for t in tiles if d in t[0] for _, m in t[3]]
            vals = [v[np.isfinite(v)] for v in vals]
            vals = [v for v in vals if v.size]
            ref[d] = float(np.median(np.concatenate(vals))) if vals else np.nan
        for days, vv, tf, masks in tiles:
            r = np.array([ref[d] for d in days])
            for sid, m in masks:
                bright = rowstate.bright_stack(vv, m, r)
                metal = rowstate.persistent(bright, np.isfinite(vv) & m[None])
                counts = [int(x.sum()) for x in metal]
                w0, w1 = accepted_window(sid)
                acc_idx = [i for i, d in enumerate(days) if w0 <= date.fromisoformat(d) <= w1]
                if len(acc_idx) < 2:
                    continue
                accepted = float(np.median([counts[i] for i in acc_idx]))
                after = [i for i, d in enumerate(days) if date.fromisoformat(d) > w1]
                grown = rowstate.orbit_growth([counts[i] for i in after], accepted) if after else []
                run = 0
                for g in reversed(grown):
                    if not g:
                        break
                    run += 1
                since = days[after[len(after) - run]] if run else None
                accepted_any = metal[acc_idx].any(axis=0)
                new_px = (metal[-1] & ~accepted_any) if run else np.zeros_like(metal[-1])
                per_span.setdefault(sid, []).append({
                    "orbit": orbit, "accepted": accepted, "newest": counts[-1], "newest_day": days[-1],
                    "grown": bool(grown and grown[-1]), "since": since, "run": run,
                    "new_geom": layers.pixels_geom(new_px, tf) if new_px.any() else None,
                })
    rows, raised = [], []
    newest_any = max((o["newest_day"] for obs in per_span.values() for o in obs), default=None)
    for z in zones:
        obs = per_span.get(z.span_id)
        if not obs:
            # Nothing to watch here this run (fields only, or too few passes): a fresh row that says so, so an
            # older run's alarm never stands in for this one.
            rows.append((z.span_id, accepted_window(z.span_id)[1].isoformat(), newest_any, None, None, None))
            continue
        grown = [o for o in obs if o["grown"]]
        newest = max(o["newest_day"] for o in obs)
        watch = rowstate.Watch(z.span_id, float(np.mean([o["accepted"] for o in obs])),
                               float(np.mean([o["newest"] for o in obs])), len(grown),
                               min((o["since"] for o in grown), default=None), sum(o["run"] for o in grown))
        geom = unary_union([o["new_geom"] for o in grown if o["new_geom"] is not None]) if grown else None
        growth = round(watch.newest_px - watch.accepted_px, 2)
        if watch.raised:
            raised.append((z.span_id, round(watch.accepted_px, 1), round(watch.newest_px, 1), watch.orbits_grown,
                           watch.since, watch.passes))
        t0 = watch.since if watch.raised else accepted_window(z.span_id)[1].isoformat()
        rows.append((z.span_id, t0, newest, float(watch.passes) if watch.raised else 0.0,
                     float(max(growth, 0) * 100.0) if watch.raised else 0.0,
                     geom.wkt if watch.raised and geom is not None and not geom.is_empty else None))
    with psycopg.connect(url) as conn:
        for sid, t0, t1, mag, area, geom in rows:
            if t0 is None or t1 is None:
                continue
            upsert_observations(conn, rowstate.WATCH_SOURCE, rowstate.LAYER, str(t0), str(t1), [(sid, mag, area, geom)])
    print(json.dumps({"year": year, "orbits": orbits, "spans_watched": len(per_span),
                      "decided_spans": sorted(decided), "rule": {"bright_db": rowstate.BRIGHT_DB,
                      "persist": f"{rowstate.PERSIST_NEED} of the latest {rowstate.PERSIST_WINDOW} passes",
                      "min_new_px": rowstate.MIN_NEW_PX, "min_orbits": rowstate.MIN_WATCH_ORBITS},
                      "raised": raised,
                      "accepted_vs_newest": {z: [(o["orbit"], o["accepted"], o["newest"]) for o in per_span[z]]
                                             for z in ("S-HN-012", "S-HN-068", "S-NR-041") if z in per_span}},
                     indent=2, default=str))


def row_state_main(url: str, zones, client, year: int) -> None:
    """gg-layers row-state: each span's bare ground inside its corridor (the operator's right-of-way) in the summer
    median of `year`, fields left out, written as observations of layer structure (P-17)."""
    import numpy as np
    import psycopg
    from rasterio.features import geometry_mask
    from shapely import wkt

    from . import layers, rowstate
    from .db import upsert_observations

    with psycopg.connect(url) as conn:
        fields = [wkt.loads(g) for (g,) in conn.execute(
            """SELECT ST_AsText(geom) FROM explainer WHERE kind = 'field_parcel' AND NOT simulated
               AND valid_from <= %s AND valid_to >= %s""", (f"{year}-08-31", f"{year}-06-01")).fetchall()]
    states = []
    for chunk, arrays, tf in s2_tiles(zones, client, (year,)):
        ndmi, ndvi, count = arrays[0]
        shape_ = ndvi.shape
        near = [f for f in fields if f.intersects(chunk[0].zone.union(chunk[-1].zone).envelope)] if fields else []
        field_mask = (geometry_mask(near, out_shape=shape_, transform=tf, invert=True) if near
                      else np.zeros(shape_, dtype=bool))
        for z in chunk:
            corridor = geometry_mask([z.corridor], out_shape=shape_, transform=tf, invert=True)
            st = rowstate.row_state(z.span_id, ndvi, count, corridor, field_mask)
            geom = layers.pixels_geom(st.bare, tf) if st.bare_px else None
            states.append((st, geom))
    rows = [(st.span_id, round(st.share, 4) if st.clear_px else None, float(st.bare_px * layers.PIXEL_M2),
             geom.wkt if geom is not None and st.raised else None) for st, geom in states]
    with psycopg.connect(url) as conn:
        upsert_observations(conn, rowstate.SOURCE, rowstate.LAYER, f"{year}-06-01", f"{year}-08-31", rows)
    raised = sorted((st.span_id, round(st.share, 2), st.bare_px) for st, _ in states if st.raised)

    # Metal in the opening: Sentinel-1's summer passes per orbit, from the per-pass images already cached.
    import rasterio
    from shapely.ops import unary_union

    from . import overpass_fetch as of

    with psycopg.connect(url) as conn:
        towers = unary_union([wkt.loads(g).buffer(rowstate.TOWER_M)
                              for (g,) in conn.execute("SELECT ST_AsText(geom) FROM tower").fetchall()])
    summer = (f"{year}-06", f"{year}-07", f"{year}-08", f"{year}-09")
    per_span: dict[str, list[int]] = {}
    orbits = sorted({int(p.name.split("_o")[1].split("_")[0]) for p in (PASS_RAW / "img").glob(f"*_{year}_*.tif")})
    for orbit in orbits:
        medians, values = [], []
        for chunk, box in pass_tiles(zones):
            files = sorted((PASS_RAW / "img").glob(f"{int(box.minx)}_{int(box.miny)}_{box.width}x{box.height}_o{orbit}_{year}_*.tif"))
            if not files:
                continue
            days = json.loads(files[0].with_suffix(".json").read_text())["days"]
            idx = [i for i, d in enumerate(days) if d[:7] in summer]
            if len(idx) < 3:
                continue
            with rasterio.open(files[0]) as ds:
                a, tf = of.decode_db(ds.read()), ds.transform
            vv = np.nanmedian(np.stack([a[2 * i] for i in idx]), axis=0)
            for z in chunk:
                part = z.corridor.difference(towers)
                if part.is_empty:
                    continue
                m = geometry_mask([layers._reproject(part, layers._TO_UTM)], out_shape=vv.shape, transform=tf, invert=True)
                if (m & np.isfinite(vv)).sum() >= 5:
                    medians.append((z.span_id, vv, m))
                    values.append(vv[m & np.isfinite(vv)])
        if not values:
            continue
        ref = float(np.nanmedian(np.concatenate(values)))
        for sid, vv, m in medians:
            per_span.setdefault(sid, []).append(rowstate.bright_pixels(vv, m, ref))
    bright_rows, bright_raised = [], []
    for z in zones:
        px = per_span.get(z.span_id)
        if px is None:
            bright_rows.append((z.span_id, None, None, None))
            continue
        mean_px, up = rowstate.bright_raised(px)
        bright_rows.append((z.span_id, round(mean_px, 2), float(mean_px * 100.0), z.corridor.wkt if up else None))
        if up:
            bright_raised.append((z.span_id, round(mean_px, 1)))
    with psycopg.connect(url) as conn:
        upsert_observations(conn, rowstate.BRIGHT_SOURCE, rowstate.LAYER, f"{year}-06-01", f"{year}-09-30", bright_rows)
    print(json.dumps({"year": year, "spans": len(states), "field_parcels_left_out": len(fields),
                      "rule": {"bare_ndvi_max": rowstate.BARE_NDVI_MAX, "min_share": rowstate.MIN_SHARE,
                               "min_px": rowstate.MIN_PX},
                      "raised": raised,
                      "bright_objects": {"orbits": orbits, "bright_db": rowstate.BRIGHT_DB,
                                         "min_px": rowstate.MIN_BRIGHT_PX, "raised": bright_raised}}, indent=2))


def scene_main(url: str, zones, dry_run: bool, season: int | None = None) -> None:
    """gg-layers s2-scene: every clear Sentinel-2 observation of each season against the pixel's own earlier
    summers, measured per summer and written as observations for the newest one (T40, P-14)."""
    from datetime import date, datetime, timezone

    import numpy as np
    import psycopg
    import rasterio
    from rasterio.features import geometry_mask

    from . import layers
    from . import overpass_fetch as of
    from . import scenes as sc
    from .db import line_km, upsert_observations

    tiles = s2_scene_tiles(zones)
    per_tile = []  # (chunk, transform, {day: array})
    all_days: set[date] = set()
    for chunk, box in tiles:
        prefix = f"{int(box.minx)}_{int(box.miny)}_{box.width}x{box.height}_"
        files = sorted((SCENE_RAW / "img").glob(prefix + "*.tif"))
        by_day, tf = {}, None
        for f in files:
            got = json.loads(f.with_suffix(".json").read_text())["days"]
            with rasterio.open(f) as ds:
                a, tf = of.decode_ndmi(ds.read()), ds.transform
            for i, d in enumerate(got):
                by_day[date.fromisoformat(d)] = a[i]
        if not by_day:
            raise SystemExit(f"no Sentinel-2 scenes for tile {prefix}; run gg-layers s2-scene-fetch first")
        per_tile.append((chunk, tf, by_day))
        all_days |= set(by_day)
    days = sorted(d for d in all_days if sc.half_month(d) is not None)
    years = sorted({d.year for d in days})
    day_pos = {d: i for i, d in enumerate(days)}

    stacks, classes, masks = [], [], []
    for chunk, tf, by_day in per_tile:
        shape = next(iter(by_day.values())).shape
        st = np.full((len(days),) + shape, np.nan, dtype=np.float32)
        for d, a in by_day.items():
            if d in day_pos:
                st[day_pos[d]] = a
        cl = np.full(shape, -1, dtype=int)
        parts = []
        for z in chunk:
            zone = geometry_mask([z.zone], out_shape=shape, transform=tf, invert=True)
            corr = geometry_mask([z.corridor], out_shape=shape, transform=tf, invert=True) & zone
            cl[zone & ~corr & (cl < 0)] = 1
            cl[corr] = 0
            parts.append((z.span_id, zone, corr, zone & ~corr))
        stacks.append(st)
        classes.append(cl)
        masks.append(parts)

    devs = []
    for st in stacks:
        norm = sc.own_normals(sc.bin_medians(st, days, years), years)
        devs.append(sc.deviations(st, days, norm, years))
    levels = sc.day_levels(devs, classes, 2)
    devs = [sc.subtract_levels(d, c, levels) for d, c in zip(devs, classes)]
    judged_years = [y for y in years if any(np.isfinite(d[[i for i, x in enumerate(days) if x.year == y]]).any()
                                            for d in devs)]

    with psycopg.connect(url) as conn:
        km = float(line_km(conn))

    def judge(year: int, k: float = sc.K_SPREADS, min_drop: float = sc.MIN_DROP):
        rows = [i for i, d in enumerate(days) if d.year == year]
        out = {}
        for dev, parts in zip(devs, masks):
            spread = sc.spreads(dev, days, judged=year)
            first = sc.lasting_change(dev, spread, rows, k=k, min_drop=min_drop)
            for sid, zone, corr, beside in parts:
                for name, part in (("corridor", corr), ("beside", beside)):
                    clear_any = np.isfinite(dev[:, part]).any(axis=1) if part.any() else np.zeros(len(days), bool)
                    out[(sid, name)] = sc.part_change(first, part, zone, clear_any, rows)
        return out

    grid_rows = []
    for k, md in ((3.0, 0.08), (3.0, 0.12), (4.0, 0.12)):
        row = {"k_spreads": k, "min_drop": md}
        for y in judged_years:
            r = judge(y, k, md)
            row[str(y)] = {p: sum(1 for (sid, pp), x in r.items() if pp == p and x.first_seen_idx is not None)
                           for p in ("corridor", "beside")}
            row[f"{y}_corridor_spans"] = sorted(sid for (sid, pp), x in r.items()
                                               if pp == "corridor" and x.first_seen_idx is not None)
        grid_rows.append(row)

    per_year, newest = {}, None
    for y in judged_years:
        res = judge(y)
        if season is not None and y == season:
            chosen_season = (y, res)
        per_year[y] = {
            part: {"spans_raised": sum(1 for (sid, p), r in res.items() if p == part and r.first_seen_idx is not None),
                   "changed_ha": round(sum(float(r.changed_px.sum()) for (sid, p), r in res.items() if p == part)
                                       * layers.PIXEL_M2 / 10000, 2)}
            for part in ("corridor", "beside")
        }
        for part in ("corridor", "beside"):
            per_year[y][part]["per_100_km_a_year"] = round(per_year[y][part]["spans_raised"] / km * 100, 1)
        newest = (y, res)
    if season is not None:
        if season not in judged_years:
            raise SystemExit(f"season {season} has no normal; judged seasons: {judged_years}")
        newest = chosen_season

    written = None
    if not dry_run and newest is not None:
        y, res = newest
        tf_of = {sid: tf for (chunk, tf, _), parts in zip(per_tile, masks) for sid, *_ in parts}
        rows = {sc.SOURCE: [], sc.SOURCE_BESIDE: []}
        for (sid, part), r in res.items():
            src = sc.SOURCE if part == "corridor" else sc.SOURCE_BESIDE
            if r.last_clear_idx is None:
                rows[src].append((sid, date(y, 5, 1), date(y, 10, 31), None, None, None))
            elif r.first_seen_idx is not None:
                geom = layers.pixels_geom(r.changed_px, tf_of[sid])
                rows[src].append((sid, days[r.first_seen_idx], days[r.last_clear_idx], float(r.changed_px.sum()),
                                  float(r.changed_px.sum() * layers.PIXEL_M2), geom.wkt if geom else None))
            else:
                rows[src].append((sid, date(y, 5, 1), days[r.last_clear_idx], 0.0, 0.0, None))
        with psycopg.connect(url) as conn:
            for src, rs in rows.items():
                for sid, t0, t1, mag, area, geom in rs:
                    upsert_observations(conn, src, "terrain", t0.isoformat(), t1.isoformat(), [(sid, mag, area, geom)])
        written = {src: {"rows": len(rs), "with_change": sum(1 for r in rs if r[4])} for src, rs in rows.items()}

    print(json.dumps({
        "days": len(days), "years": years, "days_per_year": {y: sum(1 for d in days if d.year == y) for y in years},
        "rule": {"k_spreads": sc.K_SPREADS, "min_drop": sc.MIN_DROP, "min_earlier_years": sc.MIN_EARLIER_YEARS,
                 "lasting": "the later clear observations of the season confirm the drop", "min_patch_px": sc.MIN_PATCH_PX},
        "line_km": round(km, 2),
        "raised_per_summer": per_year,
        "spans_raised_by_rule": grid_rows,
        "newest_summer_raised_corridor": sorted(sid for (sid, p), r in (newest[1].items() if newest else [])
                                                if p == "corridor" and r.first_seen_idx is not None),
        "written": written,
    }, indent=2, default=str))


def scene_fetch_main(zones, from_year: int, to_year: int, workers: int) -> None:
    """gg-layers s2-scene-fetch: each tile's clear-ground NDMI for every Sentinel-2 day of each season (T40, P-14)."""
    from concurrent.futures import ThreadPoolExecutor

    from . import overpass_fetch as of
    from . import sentinel

    polygon = line_polygon_ll(zones)
    days_by_year = {y: scene_days(polygon, y) for y in range(from_year, to_year + 1)}
    tiles = s2_scene_tiles(zones)
    jobs = [(box, y, days) for _, box in tiles for y, days in days_by_year.items() if days]
    clients = [sentinel.Cdse() for _ in range(max(1, workers))]

    def run(i_job):
        i, (box, y, days) = i_job
        tag = f"{int(box.minx)}_{int(box.miny)}_{box.width}x{box.height}_{y}_{len(days)}"
        _, got = of.fetch_scenes(clients[i % len(clients)], box, days, SCENE_RAW / "img", tag)
        return len(got)

    with ThreadPoolExecutor(max_workers=len(clients)) as pool:
        got = list(pool.map(run, enumerate(jobs)))
    print(json.dumps({
        "days_per_year": {y: len(d) for y, d in days_by_year.items()},
        "tiles": len(tiles), "requests": len(jobs), "samples_received": sum(got),
        "requests_sent_now": sum(c.requests for c in clients),
        "processing_units_spent_now": round(sum(c.pu_spent for c in clients), 1),
    }, indent=2))


def pass_main(url: str, zones, from_day: str, evaluate_from: str, dry_run: bool) -> None:
    """gg-layers s1-pass: every Sentinel-1 pass compared against each pixel's own normal, the evidence per span
    after each pass, measured against the Sentinel-2 summer change, and written as observations (T40, P-2)."""
    from collections import defaultdict
    from datetime import date, datetime, timezone

    import numpy as np
    import psycopg
    import rasterio
    from rasterio.features import geometry_mask

    from . import layers, overpass as op, overpass_fetch as of
    from .db import line_km, read_event_inputs, upsert_observations

    polygon = line_polygon_ll(zones)
    passes, dropped, t0, t_end = read_passes(from_day, None, polygon)
    k = area_key(polygon)
    weather_files = sorted((PASS_RAW / "weather").glob("*.json" if k == LEGACY_AREA else f"{k}_*.json"))
    if k != LEGACY_AREA:
        weather_files = [f for f in weather_files if f.name.startswith(k)]
    else:
        weather_files = [f for f in weather_files if f.name[:4].isdigit()]
    if not weather_files:
        raise SystemExit("no weather for this area; run gg-layers s1-pass-fetch first")
    weather = {d: tuple(v) for d, v in json.loads(weather_files[-1].read_text()).items()}
    eval_start = datetime.fromisoformat(evaluate_from).replace(tzinfo=timezone.utc)
    by_orbit = defaultdict(list)
    for q in passes:
        by_orbit[q.orbit].append(q)
    tiles = pass_tiles(zones)
    span_index = {z.span_id: j for j, z in enumerate(zones)}
    n_spans = len(zones)

    evidence, per_orbit, rhos = [], {}, {}
    for orbit, qs in sorted(by_orbit.items()):
        qs.sort(key=lambda q: q.start)
        day_pos = {q.day: i for i, q in enumerate(qs)}
        cols_vv, cols_vh, span_of = [], [], []
        for chunk, box in tiles:
            prefix = f"{int(box.minx)}_{int(box.miny)}_{box.width}x{box.height}_o{orbit}_"
            files = sorted((PASS_RAW / "img").glob(prefix + "*.tif"))
            if not files:
                continue
            stack_vv = stack_vh = None
            tf = None
            for f in files:
                days = json.loads(f.with_suffix(".json").read_text())["days"]
                with rasterio.open(f) as ds:
                    a, tf = of.decode_db(ds.read()), ds.transform
                if stack_vv is None:
                    stack_vv = np.full((len(qs),) + a.shape[1:], np.nan, dtype=np.float32)
                    stack_vh = np.full_like(stack_vv, np.nan)
                for i, d in enumerate(days):
                    if d in day_pos:
                        stack_vv[day_pos[d]], stack_vh[day_pos[d]] = a[2 * i], a[2 * i + 1]
            if stack_vv is None:
                continue
            fvv, fvh = op.box_filter_db(stack_vv), op.box_filter_db(stack_vh)
            h, w = fvv.shape[1:]
            for z in chunk:
                corr = geometry_mask([layers._reproject(z.corridor, layers._TO_UTM)], out_shape=(h, w), transform=tf,
                                     invert=True).ravel()
                zone = geometry_mask([layers._reproject(z.zone, layers._TO_UTM)], out_shape=(h, w), transform=tf,
                                     invert=True).ravel()
                for unit, mask in ((span_index[z.span_id], corr), (n_spans + span_index[z.span_id], zone & ~corr)):
                    cols_vv.append(fvv.reshape(len(qs), -1)[:, mask])
                    cols_vh.append(fvh.reshape(len(qs), -1)[:, mask])
                    span_of.append(np.full(int(mask.sum()), unit))
        if not cols_vv:
            continue
        span_of = np.concatenate(span_of)
        states = np.array([op.ground_state(q.start, weather) or "unknown" for q in qs])
        times = [q.start for q in qs]
        baseline = np.array([t < eval_start for t in times])
        evaluated = ~baseline
        classes = (span_of >= n_spans).astype(int)  # the right-of-way with the right-of-way, the strip with the strip
        gaps = op.gap_classes(times)
        all_key = np.array(["all"] * len(times))
        z_span = {}
        for pol, cols in (("VV", np.concatenate(cols_vv, axis=1)), ("VH", np.concatenate(cols_vh, axis=1))):
            res = op.subtract_reference(cols, classes)
            d = op.year_ago(res, times, states)
            z = op.standardise(d, all_key, op.pooled_normal(d, baseline, op.MIN_SPREAD_DB))
            s_mean = op.span_means(z, span_of, 2 * n_spans)
            zs = op.standardise(s_mean, all_key, op.pooled_normal(s_mean, baseline, op.MIN_SPAN_SPREAD))
            rho = {g: op.lag1(zs, baseline & (gaps == g)) for g in (1, 2)}
            rhos[f"{orbit} {pol}"] = {("6 d" if g == 1 else "12 d"): round(r, 2) for g, r in rho.items()}
            z_span[pol] = op.prewhiten(zs, gaps, rho)
        per_orbit[orbit] = {"z": z_span, "times": times, "evaluated": evaluated,
                            "baseline_passes": int(baseline.sum()), "evaluated_passes": int(evaluated.sum()),
                            "states": {s: int((states[evaluated] == s).sum()) for s in (*op.STATES, "unknown")}}

    with psycopg.connect(url) as conn:
        km = float(line_km(conn))
    from . import sentinel

    labels = {}  # (pair, part) -> spans with Sentinel-2 change; plus the spans it could check
    checked_s2 = set()
    client = sentinel.Cdse()
    for pair in ((2024, 2025), (2025, 2026)):
        for chunk, arrays, t2 in s2_tiles(zones, client, pair):
            ch, valid, _ = layers.changed_pixels(arrays[0], arrays[1])
            hh, ww = ch.shape
            for z in chunk:
                zone_m = geometry_mask([z.zone], out_shape=(hh, ww), transform=t2, invert=True)
                corr_m = geometry_mask([z.corridor], out_shape=(hh, ww), transform=t2, invert=True) & zone_m
                kept = layers.drop_small_patches(ch, zone_m)
                if (valid & corr_m).sum() >= layers.MIN_VALID_SHARE * max(1, corr_m.sum()):
                    checked_s2.add((pair, z.span_id))
                for part, m in (("corridor", corr_m), ("beside", zone_m & ~corr_m)):
                    if (kept & m).sum() > 0:
                        labels.setdefault((pair, part), set()).add(z.span_id)
    unit_ids = [z.span_id for z in zones] * 2
    unit_part = ["corridor"] * n_spans + ["beside"] * n_spans
    both_pairs = {sid for sid in unit_ids if ((2024, 2025), sid) in checked_s2 and ((2025, 2026), sid) in checked_s2}

    def label(u: int) -> str:
        sid, part = unit_ids[u], unit_part[u]
        if sid not in both_pairs:
            return "unchecked"
        if sid in labels.get(((2025, 2026), part), set()):
            return "changed"
        if sid in labels.get(((2024, 2025), part), set()):
            return "changed_year_before"
        return "quiet"
    last_pass = max(t for o in per_orbit.values() for t in o["times"])
    years = op.years_between(eval_start.date(), last_pass.date())

    def run(threshold: float, min_orbits: int, trail=None, drift: float = op.DRIFT):
        ev = [op.orbit_evidence(o, v["times"], v["z"], v["evaluated"], threshold=threshold, drift=drift)
              for o, v in sorted(per_orbit.items())]
        return op.combine(ev, 2 * n_spans, min_orbits, trail)

    grid_rows = []
    for dr, th, mo in [(dr, th, mo) for dr in (0.5, 1.0) for th in (6.0, 8.0, 10.0, 12.0) for mo in (2, 3)]:
        if True:
            verdicts = run(th, mo, drift=dr)
            row = {"drift": dr, "threshold": th, "min_orbits": mo}
            for part in ("corridor", "beside"):
                units = [v for v in verdicts if unit_part[v.span] == part]
                for lab in ("changed", "changed_year_before", "quiet"):
                    of_lab = [v for v in units if label(v.span) == lab]
                    hit = sum(v.ever_alarm_at is not None for v in of_lab)
                    row[f"{part}_{lab}"] = f"{hit}/{len(of_lab)}"
                quiet_hits = sum(v.ever_alarm_at is not None for v in units if label(v.span) == "quiet")
                row[f"{part}_quiet_raised_per_100_km_a_year"] = round(quiet_hits / km * 100 / years, 1) if years else None
            grid_rows.append(row)
    all_verdicts = run(op.THRESHOLD, op.MIN_ORBITS)
    verdicts = all_verdicts
    chosen = [r for r in grid_rows if r["threshold"] == op.THRESHOLD and r["min_orbits"] == op.MIN_ORBITS
              and r["drift"] == op.DRIFT][0]
    verdicts = verdicts[:n_spans]  # the corridor decides the span's observation; the strip is measured beside it

    written = None
    if not dry_run:
        # One row per span and part: an alarm runs from the pass that began it (t_start) to the newest pass
        # (t_end) with the passes that agree as its magnitude; a quiet part runs from the evaluated period's
        # start with magnitude 0; a part no pass could compare has no magnitude.
        rows = {op.SOURCE: [], op.SOURCE_BESIDE: []}
        for v in all_verdicts:
            z = zones[v.span % n_spans]
            beside = v.span >= n_spans
            geom = z.zone.difference(z.corridor) if beside else z.corridor
            src = op.SOURCE_BESIDE if beside else op.SOURCE
            if not v.checked:
                rows[src].append((z.span_id, eval_start, last_pass, None, None, None))
            elif v.alarm:
                rows[src].append((z.span_id, v.first_seen_at, v.last_pass_at, float(v.passes_agreeing),
                                  float(geom.area), geom.wkt))
            else:
                rows[src].append((z.span_id, eval_start, v.last_pass_at, 0.0, 0.0, None))
        with psycopg.connect(url) as conn:
            for src, rs in rows.items():
                for sid, t_a, t_b, mag, area, geom in rs:
                    upsert_observations(conn, src, "terrain", t_a.isoformat(), t_b.isoformat(), [(sid, mag, area, geom)])
        written = {src: {"rows": len(rs), "in_alarm": sum(1 for r in rs if r[4])} for src, rs in rows.items()}

    print(json.dumps({
        "passes": len(passes), "dropped_same_direction_same_day": len(dropped),
        "first_pass": passes[0].start.isoformat(timespec="minutes"), "newest_pass": last_pass.isoformat(timespec="minutes"),
        "evaluated_from": evaluate_from, "evaluated_years": round(years, 2), "line_km": km,
        "orbits": {o: {k: v[k] for k in ("baseline_passes", "evaluated_passes", "states")} for o, v in per_orbit.items()},
        "rule": {"filter_px": op.FILTER_PX, "drift": op.DRIFT, "threshold": op.THRESHOLD, "min_orbits": op.MIN_ORBITS,
                 "compared_with": "the same pixel, orbit and ground state a year earlier"},
        "lag1_correlation_on_the_baseline": rhos,
        "against_sentinel2_summer_change": chosen,
        "threshold_grid": grid_rows,
        "in_alarm_now_corridor": sorted(zones[v.span].span_id for v in all_verdicts[:n_spans] if v.alarm),
        "in_alarm_now_beside": sorted(zones[v.span - n_spans].span_id for v in all_verdicts[n_spans:] if v.alarm),
        "raised": [{"span_id": zones[v.span % n_spans].span_id, "part": unit_part[v.span], "s2": label(v.span),
                    "first_alarm": v.ever_alarm_at.isoformat(timespec="minutes"), "now": v.alarm,
                    "orbits_now": v.orbits_in_alarm}
                   for v in all_verdicts if v.ever_alarm_at is not None],
        "written": written,
    }, indent=2, default=str))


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


@recorded("gg-events")
def events_main() -> None:
    """gg-events: events from the observations and the explainers, written in place to DATABASE_URL (P-10, P-4)."""
    import argparse
    import math
    from dataclasses import replace
    from datetime import datetime, timezone

    import psycopg
    from shapely import STRtree, wkt

    from . import events, explainers, grid, layers, overpass, radar, scenes
    from .db import (line_km, read_changes, read_engine_events, read_event_inputs, read_explainers, read_level,
                     read_span_zones, read_watches, retire_layer, retire_unconfirmed, upsert_cost_params, write_events)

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
        # The alarm comes from Sentinel-2 per clear scene when it has run (T40); the summer pair stays the
        # measure of the explanation rate below.
        has_scenes = conn.execute("SELECT EXISTS (SELECT 1 FROM observation WHERE source = %s AND NOT simulated)",
                                  (scenes.SOURCE,)).fetchone()[0]
        primary = scenes.SOURCE if has_scenes else layers.S2_SOURCE
        spans = read_event_inputs(conn, primary, (radar.S1_SOURCE,))
        if not spans:
            raise SystemExit("no observations in the database; run gg-layers s2 first")
        changes = {sid: (wkt.loads(g), t0, t1) for sid, (g, t0, t1) in read_changes(conn, layers.S2_SOURCE).items()}
        primary_changes = ({sid: (wkt.loads(g), t0, t0) for sid, (g, t0, t1) in read_changes(conn, primary).items()}
                           if has_scenes else changes)
        bare = {sid: wkt.loads(g) for sid, (g, _, _) in read_changes(conn, layers.S2_BARE_SOURCE).items()}
        known = read_explainers(conn, ("metsakeskus:", "ruokavirasto:", "ryhti:", "syke:", "simulated:worklist:"))
        km = line_km(conn)
        watch_corridor = read_watches(conn, overpass.SOURCE)
        watch_beside = read_watches(conn, overpass.SOURCE_BESIDE)
        span_zones = [layers.SpanZones.from_wkt_3067(*r) for r in read_span_zones(conn, grid.REFERENCE_OUTER_M)]
        strips = {z.span_id: z.zone.difference(z.corridor) for z in span_zones}
        corridor_geoms = {z.span_id: z.corridor for z in span_zones}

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
    # A change seen per scene is judged at the day it was first seen: a declaration that arrived later is late.
    for sid, (change, t0, t1) in primary_changes.items():
        told[sid] = explainers.explain(change, t0, t1, near(change), bare.get(sid))
    for sid, (change, t0, t1) in changes.items():
        candidates = near(change)
        for name, keep in subsets.items():
            subset = [e for e in candidates if keep(e)]
            rate_events[name] += explainers.explain(change, t0, t1, subset, bare.get(sid)).explained
            rate_m2[name] += explainers.area_explained([(change, t0, t1, bare.get(sid))], subset)
    spans = [replace(s, verdict=events.Verdict(told[s.span_id].explained,
                                               told[s.span_id].explainer.exp_id if told[s.span_id].explainer else None,
                                               told[s.span_id].rejected))
             if s.span_id in told and (told[s.span_id].explained or told[s.span_id].explainer is not None) else s
             for s in spans]

    # The per-pass radar (T40): every span's newest free pass, and an alarm it raises alone beside the line.
    corridors = {sid: g for sid, g in corridor_geoms.items()}

    def radar_verdict(sid: str):
        wb, wc = watch_beside.get(sid), watch_corridor.get(sid)
        w, area = (wb, strips.get(sid)) if wb is not None and wb.alarm else (wc, corridors.get(sid))
        if w is None or not w.alarm or area is None:
            return None
        told_strip = explainers.explain_strip(area, w.first_seen_at, near(area))
        if not told_strip.explained and told_strip.explainer is None:
            return None
        return events.Verdict(told_strip.explained, told_strip.explainer.exp_id if told_strip.explainer else None,
                              told_strip.rejected)

    # The strip beside the corridor (Sentinel-2 per scene): its lasting change, judged by the same explainers.
    with psycopg.connect(url) as conn:
        beside_rows = conn.execute(
            """
            SELECT DISTINCT ON (span_id) span_id, obs_id, coalesce(area_m2, 0), t_start, ST_AsText(geom)
            FROM observation WHERE source = %s AND NOT simulated ORDER BY span_id, t_end DESC, obs_id DESC
            """, (scenes.SOURCE_BESIDE,)).fetchall() if has_scenes else []
    beside_change, beside_told = {}, {}
    for sid, obs_id, area, t0, g in beside_rows:
        if area and g:
            beside_change[sid] = (obs_id, float(area), t0)
            change = wkt.loads(g)
            told_b = explainers.explain(change, t0, t0, near(change))
            if told_b.explained or told_b.explainer is not None:
                beside_told[sid] = events.Verdict(told_b.explained,
                                                  told_b.explainer.exp_id if told_b.explainer else None, told_b.rejected)

    spans = [replace(s, corridor_watch=watch_corridor.get(s.span_id), beside_watch=watch_beside.get(s.span_id),
                     radar_verdict=radar_verdict(s.span_id),
                     seen_at=primary_changes[s.span_id][1] if has_scenes and s.span_id in primary_changes else None,
                     beside_change=beside_change.get(s.span_id), beside_verdict=beside_told.get(s.span_id))
             for s in spans]
    desired = events.evaluate(spans, params, level, now, radar_rate=overpass.QUIET_ALARMS_PER_SPAN_YEAR,
                              beside_rate=scenes.BESIDE_LASTING_PER_STRIP_YEAR if has_scenes else None)
    # The state of the right-of-way (P-17): bare ground in the operator's opening, never explained by a permit.
    from . import rowstate

    state_by_span: dict[str, tuple] = {}
    # The site watch first (metal grown since the accepted state, every pass), then metal, then bare ground.
    for src in (rowstate.WATCH_SOURCE, rowstate.BRIGHT_SOURCE, rowstate.SOURCE):
        with psycopg.connect(url) as conn:
            src_rows = conn.execute(
                """
                SELECT DISTINCT ON (o.span_id) o.span_id, o.obs_id, o.magnitude, coalesce(o.area_m2, 0),
                       o.geom IS NOT NULL OR (o.source = %s AND coalesce(o.area_m2, 0) > 0),
                       s.visit_cost_eur, o.t_start, o.t_end
                FROM observation o JOIN span s USING (span_id)
                WHERE o.source = %s AND NOT o.simulated ORDER BY o.span_id, o.obs_id DESC
                """, (rowstate.WATCH_SOURCE, src)).fetchall()
        watch = src == rowstate.WATCH_SOURCE
        values = [float(a if watch else m) for _, _, m, a, _, _, _, _ in src_rows if m is not None]
        for sid, obs_id, value, area, raised, visit, t0, t1 in src_rows:
            if raised and value is not None and sid not in state_by_span:
                p = rowstate.rarity(values, float(area if watch else value))
                state_by_span[sid] = (obs_id, p, visit, (t0, t1, int(value)) if watch else None)
    next_pass = {s.span_id: s.next_free_pass_at for s in spans}
    for sid, (obs_id, p, visit, watched) in sorted(state_by_span.items()):
        lv = params.levels[level]
        visit_eur = float(visit) if visit is not None else lv.visit_dedicated_eur
        # The next free look in hours on every finding (T40), though a visit is what tells what the metal is.
        _, wait_h = events.free_look(next_pass.get(sid), now, params)
        costs = {"wait_free": {"eur": 0.0, "delay_h": wait_h}, **events.image_costs(lv, params),
                 "visit": {"eur": visit_eur, "delay_h": params.visit_delay_h}}
        first, last, agreeing = watched if watched else (None, None, None)
        desired.append(events.Event(sid, obs_id, rowstate.LAYER, "unexplained", round(p, 6), round(math.log(1 / p), 4),
                                    "maintenance", level, "visit", costs, None, None,
                                    first_seen_at=first, last_pass_at=last, passes_agreeing=agreeing))

    with psycopg.connect(url) as conn:
        plan = events.plan_writes(read_engine_events(conn), desired)
        retired = []
        if not args.dry_run:
            upsert_cost_params(conn, params)
            write_events(conn, plan)
            if has_scenes:
                # The summer pair raised these; every clear day of the season found no lasting change.
                retired = retire_unconfirmed(conn, plan.not_observed, layers.S2_SOURCE, scenes.SOURCE)
            # The right-of-way's state this run: a finding no longer raised leaves the queues.
            retired += retire_layer(conn, rowstate.LAYER, {e.span_id for e in desired if e.layer == rowstate.LAYER})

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

    def per_100_km_a_year(count: int) -> float | None:
        # The Sentinel-2 summer pair is a year's change; the per-pass radar's alarms are counted per year too.
        return round(count / km * 100, 1) if km else None

    radar_obs = {w.obs_id for w in [*watch_beside.values(), *watch_corridor.values()]}
    radar_raised = [e for e in desired if e.obs_id in radar_obs]

    print(json.dumps({
        "now": now.isoformat(timespec="minutes"),
        "level": level,
        "source": primary,
        "explanation_rate_measured_on": layers.S2_SOURCE,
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
        "unexplained_per_100_km_a_year": {
            "as_written_with_the_simulated_work_list": per_100_km_a_year(len(unexplained)),
            "open_data_only_sentinel2": per_100_km_a_year(with_change - rate_events["open_data"]),
            "note": "an upper bound for false alarms: nobody has yet looked which of these are real",
        },
        "per_pass_radar": {
            "spans_watched": len(set(watch_corridor) | set(watch_beside)),
            "newest_pass": str(max((w.last_pass_at for w in [*watch_corridor.values(), *watch_beside.values()]
                                    if w.last_pass_at), default=None)),
            "raised_alone": len(radar_raised),
            "of_them_explained": sum(e.state == "explained" for e in radar_raised),
            "events_the_radar_agrees_with_now": sum(1 for e in desired if e.passes_agreeing),
            "p_of_an_alarm_raised_alone": overpass.QUIET_ALARMS_PER_SPAN_YEAR,
        },
        "right_of_way_state": sorted(e.span_id for e in desired if e.layer == "structure"),
        "right_of_way_grown_since_accepted": sorted(e.span_id for e in desired
                                                    if e.layer == "structure" and e.passes_agreeing),
        "beside_the_corridor_per_scene": {
            "strips_with_a_lasting_change": len(beside_change),
            "explained": sum(1 for v in beside_told.values() if v.explained),
            "events_raised_by_it": sum(1 for e in desired if e.obs_id in {c[0] for c in beside_change.values()}),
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
        "taken_out_of_the_queues_no_lasting_change": retired,
        "per_scene_alarm_open_data_only": ({
            "spans_with_a_lasting_change": len(primary_changes),
            "explained_by_open_data": sum(explainers.explain(c, t0, t1, [e for e in near(c) if not e.simulated],
                                                             bare.get(sid)).explained
                                          for sid, (c, t0, t1) in primary_changes.items()),
        } if has_scenes else None),
    }, indent=2))


@recorded("gg-explainers")
def explainers_main() -> None:
    """gg-explainers: the forest-use declarations near the line and the simulated work list, written in place (P-4)."""
    from datetime import date, datetime, timezone

    import psycopg
    from shapely import prepare, wkt
    from shapely.ops import unary_union

    from . import explainers, layers
    from .db import read_span_zones, upsert_explainers

    url = sources.env("DATABASE_URL")
    area = demo_area()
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
    # Fields (Ruokavirasto's open parcels): farming explains a change on a field (P-4).
    parcels = []
    if os.environ.get("GG_RUOKAVIRASTO_WFS_URL"):
        for year in (valid_at.year - 1, valid_at.year):
            pcache = RAW / "explainers" / f"fieldparcel_{year}_{int(minx)}_{int(miny)}.json"
            parcels += explainers.field_parcels(sources.fetch_wfs(
                sources.env("GG_RUOKAVIRASTO_WFS_URL"),
                f"inspire:LandUse.ExistingLandUse.GSAAAgriculturalParcel.{year}", (minx, miny, maxx, maxy),
                "PERUSLOHKOTUNNUS,LOHKONUMERO",
                pcache))
        parcels = [e for e in parcels if slab.intersects(e.geom)]
    # Building permits (SYKE Ryhti) and soil extraction permits (SYKE), every one near the line, ended ones too:
    # an ended permit explains nothing after its end, and the control room shows it as nearby.
    permits = []
    from pyproj import Transformer

    to_ll = Transformer.from_crs("EPSG:3067", "EPSG:4326", always_xy=True)
    lon0, lat0 = to_ll.transform(minx - 200, miny - 200)
    lon1, lat1 = to_ll.transform(maxx + 200, maxy + 200)
    if os.environ.get("GG_RYHTI_BUILDINGS_URL"):
        permits += explainers.building_permits(sources.fetch_ogc_features(
            sources.env("GG_RYHTI_BUILDINGS_URL"), (lon0, lat0, lon1, lat1),
            RAW / "explainers" / f"ryhti_{int(minx)}_{int(miny)}_{date.today().isoformat()}.json"))
    if os.environ.get("GG_SYKE_EXTRACTION_WFS_URL"):
        for layer in ("sorahiekka_kaikki", "kalliokivi_kaikki", "muu_kaikki"):
            permits += explainers.extraction_permits(sources.fetch_wfs(
                sources.env("GG_SYKE_EXTRACTION_WFS_URL"), f"syke_maa_ainestenottoluvat:Maa_ainestenottoluvat_{layer}",
                (minx - 300, miny - 300, maxx + 300, maxy + 300), "lupa_id",
                RAW / "explainers" / f"extraction_{layer}_{int(minx)}_{int(miny)}.json"))
    permits = [e for e in permits if slab.intersects(e.geom)]

    work = []
    sections = json.loads((ROOT / "data" / "simulated_worklist.json").read_text())["sections"] \
        if area.get("simulated_worklist") else []
    if sections:
        ln = area["lines"][0]
        osm = sources.fetch_osm_ways([ln["osm_ways"][0], ln["osm_parallel_way"]], RAW / "osm" / "demo_ways.json")
        parallel = LineString(sources.osm_way(osm, ln["osm_parallel_way"])[0])
    for section in sections:
        work += explainers.worklist(
            corridors, parallel, grid.CORRIDOR_PARALLEL_M, section["from_span"], section["to_span"],
            datetime.fromisoformat(section["valid_from"]).replace(tzinfo=timezone.utc),
            datetime.fromisoformat(section["valid_to"]).replace(tzinfo=timezone.utc),
        )

    with psycopg.connect(url) as conn:
        ids = upsert_explainers(conn, declared + parcels + permits + work)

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
        "field_parcels_within_150_m": len(parcels),
        "field_parcels_touching_a_corridor": sum(in_corridor.intersects(e.geom) for e in parcels),
        "building_permits_near": sum(e.kind == explainers.BUILDING_PERMIT for e in permits),
        "building_permits_valid_from_2025": sum(e.kind == explainers.BUILDING_PERMIT and e.valid_to.year >= 2025
                                                for e in permits),
        "extraction_permits_near": sum(e.kind == explainers.SOIL_EXTRACTION for e in permits),
        "extraction_permits_valid_from_2025": sum(e.kind == explainers.SOIL_EXTRACTION and e.valid_to.year >= 2025
                                                  for e in permits),
        "simulated_work_list_rows": len(work),
        "simulated_work_list_ha": round(sum(e.geom.area for e in work) / 10000, 1),
        "explainers_written": len(ids),
        "cache": str(cache.relative_to(ROOT)),
    }, indent=2))


@recorded("gg-terrain")
def terrain_main() -> None:
    """gg-terrain: each span's water, wet ground, walk from a car road and visit cost, written to the span (P-3)."""
    import statistics as st

    import psycopg
    from shapely import wkt

    from . import events, terrain
    from .db import read_span_lines, write_span_terrain

    url = sources.env("DATABASE_URL")
    area = demo_area()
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
