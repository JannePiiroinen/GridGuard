-- Database tests for continuous monitoring and dismissal (005_continuous.sql).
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

INSERT INTO line (line_id, voltage_kv, geom)
VALUES ('L-CON', 400, ST_Multi(ST_GeomFromText('LINESTRING(410000 6880000, 410000 6880400)', 3067)));
INSERT INTO tower (tower_id, line_id, number, geom) VALUES
    ('T-C1', 'L-CON', '1', ST_SetSRID(ST_MakePoint(410000, 6880000), 3067)),
    ('T-C2', 'L-CON', '2', ST_SetSRID(ST_MakePoint(410000, 6880400), 3067));
INSERT INTO span (span_id, line_id, tower_a, tower_b, geom, voltage_kv)
VALUES ('S-C1', 'L-CON', 'T-C1', 'T-C2', ST_GeomFromText('LINESTRING(410000 6880000, 410000 6880400)', 3067), 400);

-- 1. An event carries when the change was first seen, the latest pass and the passes that agree.
INSERT INTO event (span_id, layer, state, queue, level, recommended_action, first_seen_at, last_pass_at, passes_agreeing)
VALUES ('S-C1', 'terrain', 'unexplained', 'maintenance', 'normal', 'wait_free',
        '2026-11-20 04:45+00', '2026-11-27 15:55+00', 3);
SELECT pg_temp.check((SELECT passes_agreeing = 3 FROM event WHERE span_id = 'S-C1'), 'the passes that agree are stored');
SELECT pg_temp.check(
    (SELECT payload -> 'row' ->> 'passes_agreeing' = '3' FROM ledger WHERE kind = 'event' ORDER BY seq DESC LIMIT 1),
    'the per-pass fields are in the ledger');
SELECT pg_temp.expect_error($$UPDATE event SET passes_agreeing = -1 WHERE span_id = 'S-C1'$$, '23514',
    'a negative count of passes is refused');
SELECT pg_temp.expect_error($$UPDATE event SET last_pass_at = '2026-11-01 00:00+00' WHERE span_id = 'S-C1'$$, '23514',
    'the latest pass cannot be before the first sighting');
UPDATE event SET last_pass_at = '2026-11-29 04:37+00', passes_agreeing = 4 WHERE span_id = 'S-C1';
SELECT pg_temp.check((SELECT passes_agreeing = 4 FROM event WHERE span_id = 'S-C1'), 'a new pass updates the event in place');

-- 2. A dismissal needs a reason.
SELECT pg_temp.expect_error(
    $$INSERT INTO action (event_id, action, set_by, level) SELECT event_id, 'dismiss', 'planner', 'normal' FROM event WHERE span_id = 'S-C1'$$,
    '23514', 'a dismissal without a reason is refused');
SELECT pg_temp.expect_error(
    $$INSERT INTO action (event_id, action, set_by, reason, level) SELECT event_id, 'dismiss', 'planner', '   ', 'normal' FROM event WHERE span_id = 'S-C1'$$,
    '23514', 'a dismissal with a blank reason is refused');
INSERT INTO action (event_id, action, set_by, reason, level)
SELECT event_id, 'dismiss', 'planner', 'Shadow of the tower in the scene; nothing on the ground', 'normal' FROM event WHERE span_id = 'S-C1';
SELECT pg_temp.check(
    (SELECT kind = 'action' AND payload -> 'row' ->> 'action' = 'dismiss' FROM ledger ORDER BY seq DESC LIMIT 1),
    'a dismissal with a reason is chained in the ledger');

-- 3. The new image views are accepted, others refused.
INSERT INTO event_image (event_id, kind, role, source, taken_from, taken_to, bounds, width_px, height_px, png, attribution)
SELECT event_id, k, 'after', 'test', '2026-06-01', '2026-08-31',
       ST_GeomFromText('POLYGON((410000 6880000, 410100 6880000, 410100 6880100, 410000 6880100, 410000 6880000))', 3067),
       1, 1, '\x89504e470d0a1a0a'::bytea, 'test'
FROM event, unnest(ARRAY['change', 'false_colour', 'scene_true_colour', 'orthophoto']) AS k WHERE span_id = 'S-C1';
SELECT pg_temp.check((SELECT count(*) = 4 FROM event_image), 'the four new image views are accepted');
SELECT pg_temp.expect_error(
    $$INSERT INTO event_image (event_id, kind, role, source, taken_from, taken_to, bounds, width_px, height_px, png, attribution)
      SELECT event_id, 'super_resolution', 'after', 'test', '2026-06-01', '2026-08-31',
             ST_GeomFromText('POLYGON((410000 6880000, 410100 6880000, 410100 6880100, 410000 6880100, 410000 6880000))', 3067),
             1, 1, '\x89504e470d0a1a0a'::bytea, 'test' FROM event WHERE span_id = 'S-C1'$$,
    '23514', 'an image kind outside the contract is refused');

SELECT pg_temp.check((SELECT first_bad_seq IS NULL FROM ledger_verify()), 'the chain verifies');

ROLLBACK;

\echo 'continuous tests: all passed'
