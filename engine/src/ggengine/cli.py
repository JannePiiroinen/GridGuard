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
