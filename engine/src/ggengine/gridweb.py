"""gg-gridweb: Fingrid's whole grid and its measured revisit, for the control room's closing view (decision T59).

Reads what gg-coverage already fetched and measured (no new request): the grid as OpenStreetMap tags it
(`data/raw/coverage/fingrid_lines_osm.json`, ODbL) and the newest coverage result (`coverage_now.json`, from ESA's
published Sentinel-1 acquisition plans). Writes two small files the web serves as they are:

- `web/data/grid.geojson`: every line simplified to SIMPLIFY_DEG for drawing at country scale, with its voltage;
- `web/data/coverage.json`: the numbers the closing caption says, each with how it was measured.

    uv run python -m ggengine.gridweb
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
RAW = ROOT / "data" / "raw" / "coverage"
OUT = ROOT / "web" / "data"
SIMPLIFY_DEG = 0.0006  # about 40 m north-south: invisible at the zoom that shows all of Finland


def grid_features(osm: dict) -> list[dict]:
    """One LineString feature per OSM way of the grid, simplified, with its voltage in kV (the highest it lists)."""
    from shapely.geometry import LineString, mapping

    out = []
    for e in osm.get("elements", []):
        if e.get("type") != "way" or len(e.get("geometry") or []) < 2:
            continue
        line = LineString([(p["lon"], p["lat"]) for p in e["geometry"]]).simplify(SIMPLIFY_DEG, preserve_topology=False)
        volts = [int(v) for v in str(e.get("tags", {}).get("voltage", "")).split(";") if v.strip().isdigit()]
        coords = [[round(x, 4), round(y, 4)] for x, y in mapping(line)["coordinates"]]
        out.append({"type": "Feature", "geometry": {"type": "LineString", "coordinates": coords},
                    "properties": {"kv": max(volts) // 1000 if volts else None}})
    return out


def coverage_summary(cov: dict) -> dict:
    """The closing caption's numbers from gg-coverage's result, with what they are."""
    g = cov["grid"]
    return {
        "what": "How often a free Sentinel-1 pass covers Fingrid's grid, from ESA's published acquisition plans",
        "measured_at": cov["now"], "window_days": cov["window_days"],
        "grid_km": g["km"], "gap_h_median": g["gap_h"]["median"], "gap_h_mean": g["gap_h"]["mean"],
        "gap_h_p95": g["gap_h"]["p95"], "gap_h_max": g["gap_h"]["max"],
        "grid_source": "Fingrid's lines as OpenStreetMap tags them (110, 220 and 400 kV); Fingrid reports about "
                       "14,000-15,000 km",
        "attribution": "© OpenStreetMap contributors (ODbL); acquisition plans published by ESA",
    }


def main() -> None:
    osm = json.loads((RAW / "fingrid_lines_osm.json").read_text())
    cov = json.loads((RAW / "coverage_now.json").read_text())
    OUT.mkdir(parents=True, exist_ok=True)
    feats = grid_features(osm)
    (OUT / "grid.geojson").write_text(json.dumps(
        {"type": "FeatureCollection", "attribution": "© OpenStreetMap contributors (ODbL)", "features": feats},
        separators=(",", ":")))
    (OUT / "coverage.json").write_text(json.dumps(coverage_summary(cov), indent=1) + "\n")
    print(json.dumps({"ways": len(feats), "points": sum(len(f["geometry"]["coordinates"]) for f in feats),
                      "grid_bytes": (OUT / "grid.geojson").stat().st_size, **coverage_summary(cov)}, indent=1))


if __name__ == "__main__":
    main()
