-- Database tests for the engine's run log (007_engine_run.sql, decision T46).
-- Run by db/test.sh against a fresh database with the migrations applied; rolled back at the end.

\set ON_ERROR_STOP on
SET client_min_messages = notice;

BEGIN;

CREATE FUNCTION pg_temp.check(p_ok boolean, p_label text)
RETURNS void
LANGUAGE plpgsql AS $$
BEGIN
    IF p_ok IS NOT TRUE THEN
        RAISE EXCEPTION 'FAIL: %', p_label;
    END IF;
    RAISE NOTICE 'ok: %', p_label;
END
$$;

CREATE FUNCTION pg_temp.expect_error(p_sql text, p_state text, p_label text)
RETURNS void
LANGUAGE plpgsql AS $$
BEGIN
    BEGIN
        EXECUTE p_sql;
    EXCEPTION WHEN OTHERS THEN
        IF SQLSTATE = p_state THEN
            RAISE NOTICE 'ok: %', p_label;
            RETURN;
        END IF;
        RAISE EXCEPTION 'FAIL: % (expected %, got %: %)', p_label, p_state, SQLSTATE, SQLERRM;
    END;
    RAISE EXCEPTION 'FAIL: % (the statement succeeded, expected %)', p_label, p_state;
END
$$;

INSERT INTO engine_run (command, version, started_at, finished_at)
VALUES ('gg-events', '#54 8e97637', '2026-11-28 13:00+02', '2026-11-28 13:01+02'),
       ('gg-events', '#55 1a2b3c4-dirty', '2026-11-28 14:00+02', '2026-11-28 14:02+02'),
       ('gg-layers row-watch', '#55 1a2b3c4', '2026-11-28 14:05+02', '2026-11-28 14:06+02');

SELECT pg_temp.check(
    (SELECT version FROM engine_run WHERE command = 'gg-events' ORDER BY finished_at DESC LIMIT 1) = '#55 1a2b3c4-dirty',
    'the newest gg-events run is found by command and time');
SELECT pg_temp.check(
    (SELECT NOT simulated FROM engine_run LIMIT 1),
    'a run is real unless marked simulated');
SELECT pg_temp.expect_error(
    $$INSERT INTO engine_run (command, version, started_at, finished_at)
      VALUES ('gg-events', 'x', '2026-11-28 14:00+02', '2026-11-28 13:00+02')$$,
    '23514', 'a run cannot finish before it started');
SELECT pg_temp.expect_error(
    $$INSERT INTO engine_run (command, version, started_at) VALUES ('rm -rf', 'x', now())$$,
    '23514', 'a command is a gg- command');
SELECT pg_temp.expect_error(
    $$INSERT INTO engine_run (command, version, started_at) VALUES ('gg-events', NULL, now())$$,
    '23502', 'a run always names its version');

ROLLBACK;
