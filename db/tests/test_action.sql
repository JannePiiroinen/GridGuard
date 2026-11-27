-- Database tests for the control room's actions (004_action.sql).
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

-- Fixtures: one span with one unexplained event.
INSERT INTO line (line_id, voltage_kv, geom)
VALUES ('L-ACT', 400, ST_Multi(ST_GeomFromText('LINESTRING(400000 6880000, 400000 6880400)', 3067)));
INSERT INTO tower (tower_id, line_id, number, geom) VALUES
    ('T-A1', 'L-ACT', '1', ST_SetSRID(ST_MakePoint(400000, 6880000), 3067)),
    ('T-A2', 'L-ACT', '2', ST_SetSRID(ST_MakePoint(400000, 6880400), 3067));
INSERT INTO span (span_id, line_id, tower_a, tower_b, geom, voltage_kv)
VALUES ('S-A1', 'L-ACT', 'T-A1', 'T-A2', ST_GeomFromText('LINESTRING(400000 6880000, 400000 6880400)', 3067), 400);
INSERT INTO event (span_id, layer, state, queue, level, recommended_action)
VALUES ('S-A1', 'terrain', 'unexplained', 'hybrid', 'normal', 'visit');

-- 1. An action is stored and chained.
INSERT INTO action (event_id, action, set_by, reason, level)
SELECT event_id, 'dispatch', 'planner', 'No register explains it', 'normal' FROM event WHERE span_id = 'S-A1';
SELECT pg_temp.check(
    (SELECT kind = 'action' AND payload -> 'row' ->> 'action' = 'dispatch' FROM ledger ORDER BY seq DESC LIMIT 1),
    'a dispatch is chained in the ledger as an action');

-- 2. Only the contract's actions, by a named person, under a real level.
SELECT pg_temp.expect_error(
    $$INSERT INTO action (event_id, action, set_by, level) SELECT event_id, 'ignore', 'planner', 'normal' FROM event WHERE span_id = 'S-A1'$$,
    '23514', 'an action outside the contract is refused');
SELECT pg_temp.expect_error(
    $$INSERT INTO action (event_id, action, set_by, level) SELECT event_id, 'dispatch', '  ', 'normal' FROM event WHERE span_id = 'S-A1'$$,
    '23514', 'an action without a person is refused');
SELECT pg_temp.expect_error(
    $$INSERT INTO action (event_id, action, set_by, level) VALUES (-1, 'dispatch', 'planner', 'normal')$$,
    '23503', 'an action on an unknown event is refused');

-- 3. A decision is never changed or removed; a changed mind is a new action.
SELECT pg_temp.expect_error($$UPDATE action SET action = 'wait_free'$$, '42501', 'an action cannot be changed');
SELECT pg_temp.expect_error($$DELETE FROM action$$, '42501', 'an action cannot be removed');
SELECT pg_temp.expect_error($$DELETE FROM event WHERE span_id = 'S-A1'$$, '23503', 'an event with an action cannot be deleted');
INSERT INTO action (event_id, action, set_by, reason, level, set_at)
SELECT event_id, 'wait_free', 'planner', 'Next free look in two days', 'normal', now() + interval '1 minute'
FROM event WHERE span_id = 'S-A1';
SELECT pg_temp.check(
    (SELECT action = 'wait_free' FROM action ORDER BY set_at DESC, action_id DESC LIMIT 1),
    'the latest action wins and the earlier one stays');
SELECT pg_temp.check((SELECT count(*) = 2 FROM action), 'both decisions are kept');

-- 4. The chain still verifies.
SELECT pg_temp.check((SELECT first_bad_seq IS NULL FROM ledger_verify()), 'the chain verifies with actions in it');

ROLLBACK;

\echo 'action tests: all passed'
