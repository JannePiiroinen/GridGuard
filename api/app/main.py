"""GridGuard API: the service the map and the field view read.

The routes follow the contract in docs/architecture.md. Geometries are stored in EPSG:3067 and
served as GeoJSON in EPSG:4326.
"""

import os
from datetime import datetime
from decimal import Decimal

import psycopg
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from psycopg.rows import dict_row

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


@app.get("/health")
def health() -> dict:
    # A plain def runs in the thread pool, so a slow database never blocks the event loop.
    return {"status": "online", "db": database_reachable()}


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
