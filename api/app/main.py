"""GridGuard API: the service the map and the field view read.

Only the health check exists so far; the routes of the contract in docs/architecture.md follow.
"""

import os

import psycopg
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

DATABASE_URL = os.environ["DATABASE_URL"]
CORS_ORIGINS = [o.strip() for o in os.environ.get("CORS_ORIGINS", "").split(",") if o.strip()]

app = FastAPI(title="GridGuard API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)


def database_reachable() -> bool:
    """True when the database answers a trivial query within two seconds."""
    try:
        with psycopg.connect(DATABASE_URL, connect_timeout=2) as conn:
            conn.execute("SELECT 1")
        return True
    except psycopg.Error:
        return False


@app.get("/health")
def health() -> dict:
    # A plain def runs in the thread pool, so a slow database never blocks the event loop.
    return {"status": "online", "db": database_reachable()}
