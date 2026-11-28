-- Which engine code wrote the data the control room shows, and when (decision T46).
-- The engine appends one row when a command finishes; GET /health returns the newest gg-events run, so the
-- control room shows the data's version beside the code's. Applied on an existing database with:
--   docker compose exec -T db sh -c 'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"' < db/migrations/007_engine_run.sql

CREATE TABLE IF NOT EXISTS engine_run (
    run_id      bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    command     text NOT NULL,          -- e.g. 'gg-events', 'gg-layers row-watch'
    version     text NOT NULL,          -- scripts/gg-version of the checkout that ran it, 'unknown' if git failed
    started_at  timestamptz NOT NULL,
    finished_at timestamptz NOT NULL DEFAULT now(),
    simulated   boolean NOT NULL DEFAULT false,
    CONSTRAINT engine_run_order CHECK (finished_at >= started_at),
    CONSTRAINT engine_run_command CHECK (command ~ '^gg-[a-z0-9 -]+$')
);

CREATE INDEX IF NOT EXISTS engine_run_newest ON engine_run (command, finished_at DESC);
