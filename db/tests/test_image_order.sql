-- Database tests for the paid image orders (006_image_order.sql). Rolled back at the end.

\set ON_ERROR_STOP on
SET client_min_messages = notice;

BEGIN;

CREATE FUNCTION pg_temp.check(p_ok boolean, p_label text) RETURNS void LANGUAGE plpgsql AS $$
BEGIN
    IF p_ok IS NOT TRUE THEN RAISE EXCEPTION 'FAIL: %', p_label; END IF;
    RAISE NOTICE 'ok: %', p_label;
END $$;

CREATE FUNCTION pg_temp.expect_error(p_sql text, p_state text, p_label text) RETURNS void LANGUAGE plpgsql AS $$
BEGIN
    BEGIN
        EXECUTE p_sql;
    EXCEPTION WHEN OTHERS THEN
        IF SQLSTATE = p_state THEN RAISE NOTICE 'ok: %', p_label; RETURN; END IF;
        RAISE EXCEPTION 'FAIL: % (expected %, got %: %)', p_label, p_state, SQLSTATE, SQLERRM;
    END;
    RAISE EXCEPTION 'FAIL: % (the statement succeeded, expected %)', p_label, p_state;
END $$;

INSERT INTO line (line_id, voltage_kv, geom)
VALUES ('L-IO', 110, ST_Multi(ST_GeomFromText('LINESTRING(400000 6880000, 400000 6880400)', 3067)));
INSERT INTO tower (tower_id, line_id, number, geom) VALUES
    ('T-IO1', 'L-IO', '1', ST_SetSRID(ST_MakePoint(400000, 6880000), 3067)),
    ('T-IO2', 'L-IO', '2', ST_SetSRID(ST_MakePoint(400000, 6880400), 3067));
INSERT INTO span (span_id, line_id, tower_a, tower_b, geom, voltage_kv)
VALUES ('S-IO1', 'L-IO', 'T-IO1', 'T-IO2', ST_GeomFromText('LINESTRING(400000 6880000, 400000 6880400)', 3067), 110);
INSERT INTO event (span_id, layer, state, queue, level, recommended_action)
VALUES ('S-IO1', 'terrain', 'unexplained', 'hybrid', 'normal', 'image');
INSERT INTO action (event_id, action, set_by, level) SELECT event_id, 'order_image', 'planner', 'normal' FROM event WHERE span_id = 'S-IO1';

-- 1. An active order with its plan, and a rejected one with its reason.
INSERT INTO image_order (event_id, action_id, tier, target, radius_m, speedup, approve_after_s, acquire_after_s, deliver_after_s, outcome)
SELECT e.event_id, a.action_id, 'commercial', ST_SetSRID(ST_MakePoint(400000, 6880200), 3067), 300, 60, 20, 1440, 1620, 'active'
FROM event e JOIN action a USING (event_id) WHERE e.span_id = 'S-IO1';
INSERT INTO image_order (event_id, action_id, tier, target, radius_m, speedup, approve_after_s, outcome, rejected_reason)
SELECT e.event_id, a.action_id, 'tactical_access', ST_SetSRID(ST_MakePoint(400000, 6880200), 3067), 300, 60, 20, 'rejected', 'no subscription'
FROM event e JOIN action a USING (event_id) WHERE e.span_id = 'S-IO1';
SELECT pg_temp.check((SELECT count(*) = 2 FROM image_order), 'an active and a rejected order are stored');

-- 2. The plan must hold together.
SELECT pg_temp.expect_error($$INSERT INTO image_order (event_id, action_id, tier, target, radius_m, approve_after_s, outcome)
    SELECT e.event_id, a.action_id, 'commercial', ST_SetSRID(ST_MakePoint(400000, 6880200), 3067), 300, 20, 'rejected'
    FROM event e JOIN action a USING (event_id) WHERE e.span_id = 'S-IO1'$$, '23514', 'a rejection needs its reason');
SELECT pg_temp.expect_error($$INSERT INTO image_order (event_id, action_id, tier, target, radius_m, approve_after_s, outcome)
    SELECT e.event_id, a.action_id, 'commercial', ST_SetSRID(ST_MakePoint(400000, 6880200), 3067), 300, 20, 'active'
    FROM event e JOIN action a USING (event_id) WHERE e.span_id = 'S-IO1'$$, '23514', 'an active order needs its acquisition and delivery');
SELECT pg_temp.expect_error($$INSERT INTO image_order (event_id, action_id, tier, target, radius_m, approve_after_s, acquire_after_s, deliver_after_s, outcome)
    SELECT e.event_id, a.action_id, 'commercial', ST_SetSRID(ST_MakePoint(400000, 6880200), 3067), 300, 20, 10, 30, 'active'
    FROM event e JOIN action a USING (event_id) WHERE e.span_id = 'S-IO1'$$, '23514', 'the acquisition comes after the approval');
SELECT pg_temp.expect_error($$INSERT INTO image_order (event_id, action_id, tier, target, radius_m, approve_after_s, outcome, rejected_reason)
    SELECT e.event_id, a.action_id, 'drone', ST_SetSRID(ST_MakePoint(400000, 6880200), 3067), 300, 20, 'rejected', 'x'
    FROM event e JOIN action a USING (event_id) WHERE e.span_id = 'S-IO1'$$, '23514', 'only the two ICEYE tiers');

-- 3. An order is never changed or removed.
SELECT pg_temp.expect_error($$UPDATE image_order SET outcome = 'rejected'$$, '42501', 'an order cannot be changed');
SELECT pg_temp.expect_error($$DELETE FROM image_order$$, '42501', 'an order cannot be removed');

ROLLBACK;

\echo 'image order tests: all passed'
