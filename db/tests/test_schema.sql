-- Database tests: the contract's rules and the tamper-evident chain.
-- Run by db/test.sh against a fresh database with the migrations applied.
-- Everything runs in one transaction that is rolled back at the end.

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

-- Runs a statement that must fail with the given SQLSTATE; its effects are rolled back.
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

-- Fixtures: one line, two towers, one span.
INSERT INTO line (line_id, voltage_kv, geom)
VALUES ('L-TEST', 400, ST_Multi(ST_GeomFromText('LINESTRING(400000 6880000, 400000 6880400)', 3067)));
INSERT INTO tower (tower_id, line_id, number, geom) VALUES
    ('T-001', 'L-TEST', '1', ST_SetSRID(ST_MakePoint(400000, 6880000), 3067)),
    ('T-002', 'L-TEST', '2', ST_SetSRID(ST_MakePoint(400000, 6880400), 3067));
INSERT INTO span (span_id, line_id, tower_a, tower_b, geom, voltage_kv)
VALUES ('S-001', 'L-TEST', 'T-001', 'T-002',
        ST_GeomFromText('LINESTRING(400000 6880000, 400000 6880400)', 3067), 400);
INSERT INTO explainer (kind, source, valid_from)
VALUES ('forest_use_declaration', 'metsakeskus:test-1', '2026-01-01');

-- 1. Every evidence row is chained automatically, in order.
INSERT INTO readiness (level, set_by, reason) VALUES ('normal', 'test', 'baseline');
INSERT INTO event (span_id, layer, state, level) VALUES ('S-001', 'terrain', 'unexplained', 'normal');
INSERT INTO field_report (client_id, event_id, tower_id, result, position_source, reported_at)
SELECT '00000000-0000-0000-0000-000000000001', event_id, 'T-001', 'confirmed', 'tower_number', now()
FROM event WHERE span_id = 'S-001';

SELECT pg_temp.check((SELECT count(*) FROM ledger) = 3, 'three evidence rows give three links');
SELECT pg_temp.check(
    (SELECT array_agg(kind ORDER BY seq) FROM ledger) = ARRAY['readiness', 'event', 'field_report'],
    'links are in insertion order with the right kinds');
SELECT pg_temp.check(
    (SELECT prev_hash FROM ledger WHERE seq = 1) = repeat('0', 64),
    'the first link starts from the zero hash');
SELECT pg_temp.check(
    (SELECT bool_and(l.prev_hash = p.hash) FROM ledger l JOIN ledger p ON p.seq = l.seq - 1),
    'each link points to the hash before it');

-- 2. The chain verifies, and verification does not depend on the session's time zone.
SELECT pg_temp.check(
    (SELECT checked = 3 AND first_bad_seq IS NULL AND head = (SELECT hash FROM ledger WHERE seq = 3)
     FROM ledger_verify()),
    'ledger_verify accepts an intact chain and returns its head');
SET LOCAL TimeZone = 'America/New_York';
SELECT pg_temp.check((SELECT first_bad_seq IS NULL FROM ledger_verify()), 'verification is time-zone independent');
SET LOCAL TimeZone = 'Europe/Helsinki';

-- 3. The ledger is append-only.
SELECT pg_temp.expect_error($$UPDATE ledger SET ref_id = 'x' WHERE seq = 1$$, '42501', 'ledger update is refused');
SELECT pg_temp.expect_error($$DELETE FROM ledger WHERE seq = 1$$, '42501', 'ledger delete is refused');
SELECT pg_temp.expect_error($$TRUNCATE ledger CASCADE$$, '42501', 'ledger truncate is refused');

-- 4. Tampering is detected, even with the append-only trigger switched off.
SAVEPOINT before_tamper;
ALTER TABLE ledger DISABLE TRIGGER ledger_append_only;
UPDATE ledger SET payload = payload || '{"tampered": true}' WHERE seq = 2;
ALTER TABLE ledger ENABLE TRIGGER ledger_append_only;
SELECT pg_temp.check(
    (SELECT checked = 1 AND first_bad_seq = 2 FROM ledger_verify()),
    'a changed payload breaks the chain at that link');
ROLLBACK TO SAVEPOINT before_tamper;
SELECT pg_temp.check((SELECT first_bad_seq IS NULL FROM ledger_verify()), 'the chain is intact again after rollback');

-- 5. Updates and deletes of evidence are chained too.
UPDATE event SET queue = 'maintenance' WHERE span_id = 'S-001';
SELECT pg_temp.check(
    (SELECT kind = 'event' AND payload ->> 'op' = 'update' AND payload -> 'row' ->> 'queue' = 'maintenance'
     FROM ledger ORDER BY seq DESC LIMIT 1),
    'an event update is chained with its new row');
INSERT INTO event (span_id, layer, state, level) VALUES ('S-001', 'terrain', 'unchecked', 'normal');
DELETE FROM event WHERE state = 'unchecked';
SELECT pg_temp.check(
    (SELECT kind = 'event' AND payload ->> 'op' = 'delete' FROM ledger ORDER BY seq DESC LIMIT 1),
    'an event delete is chained with the removed row');
SELECT pg_temp.check((SELECT first_bad_seq IS NULL FROM ledger_verify()), 'the chain still verifies');

-- 6. The decision rules the schema enforces.
SELECT pg_temp.expect_error(
    $$INSERT INTO event (span_id, layer, state, level) VALUES ('S-001', 'terrain', 'explained', 'normal')$$,
    '23514', 'an explained event must name its explainer');
SELECT pg_temp.expect_error(
    $$INSERT INTO event (span_id, layer, state, level, exp_id, explanation_rejected)
      SELECT 'S-001', 'terrain', 'explained', 'normal', exp_id, ARRAY['before_declaration'] FROM explainer$$,
    '23514', 'a rejected explanation never explains');
SELECT pg_temp.expect_error(
    $$INSERT INTO event (span_id, layer, state, level, explanation_rejected)
      VALUES ('S-001', 'terrain', 'unexplained', 'normal', ARRAY['looks_odd'])$$,
    '23514', 'only the three rejection reasons are accepted');
SELECT pg_temp.expect_error(
    $$INSERT INTO event (span_id, layer, state, level) VALUES ('S-001', 'terrain', 'selitetty', 'normal')$$,
    '23514', 'state values are English');
SELECT pg_temp.expect_error(
    $$INSERT INTO event (span_id, layer, state, level) VALUES ('S-001', 'terrain', 'unexplained', 'hairio')$$,
    '23514', 'readiness levels are English');
SELECT pg_temp.expect_error(
    $$INSERT INTO readiness (level, set_by, reason) VALUES ('disturbance', 'test', '  ')$$,
    '23514', 'a readiness change needs a reason');
INSERT INTO event (span_id, layer, state, level, explanation_rejected)
VALUES ('S-001', 'terrain', 'unexplained', 'normal', ARRAY['wider_than_declared', 'before_declaration']);
SELECT pg_temp.check(true, 'an unexplained event can carry several rejection reasons');

-- 7. Field reports: idempotent by client id, OSNMA state checked.
SELECT pg_temp.expect_error(
    $$INSERT INTO field_report (client_id, event_id, result, position_source, reported_at)
      SELECT '00000000-0000-0000-0000-000000000001', min(event_id), 'rejected', 'gnss', now() FROM event$$,
    '23505', 'the same client id is stored only once');
INSERT INTO field_report (client_id, event_id, result, position_source, reported_at)
SELECT '00000000-0000-0000-0000-000000000001', min(event_id), 'rejected', 'gnss', now() FROM event
ON CONFLICT (client_id) DO NOTHING;
SELECT pg_temp.check((SELECT count(*) FROM field_report) = 1, 'a repeated sync inserts nothing');
SELECT pg_temp.expect_error(
    $$INSERT INTO field_report (client_id, event_id, result, position_source, position_quality, reported_at)
      SELECT gen_random_uuid(), min(event_id), 'confirmed', 'galileo', '{"osnma": "maybe"}', now() FROM event$$,
    '23514', 'the OSNMA state is verified, failed or unknown');
INSERT INTO field_report (client_id, event_id, result, position_source, position_quality, reported_at)
SELECT gen_random_uuid(), min(event_id), 'confirmed', 'galileo',
       '{"source": "galileo", "accuracy_m": 3.2, "osnma": "verified"}', now() FROM event;
SELECT pg_temp.check(true, 'a Galileo report with a verified OSNMA state is accepted');

-- 8. The way out: at most 16 bytes, and a sent alert has a time.
SELECT pg_temp.expect_error(
    $$INSERT INTO outbound (ledger_seq, channel, payload_hex) VALUES (1, 'kineis', repeat('ab', 17))$$,
    '23514', 'an alert longer than 16 bytes is refused');
SELECT pg_temp.expect_error(
    $$INSERT INTO outbound (ledger_seq, channel, payload_hex, status) VALUES (1, 'kineis', 'ab', 'sent')$$,
    '23514', 'a sent alert must have its sending time');
INSERT INTO outbound (ledger_seq, channel, payload_hex, simulated) VALUES (1, 'kineis', repeat('ab', 16), true);
SELECT pg_temp.check(
    (SELECT kind = 'outbound' FROM ledger ORDER BY seq DESC LIMIT 1),
    'a queued alert is chained');

-- 9. The span's simulated criticality is flagged on its own.
SELECT pg_temp.check(
    (SELECT criticality_simulated AND NOT simulated FROM span WHERE span_id = 'S-001'),
    'a real span carries a simulated criticality by default');

-- 10. An event's before and after images (decision T36).
INSERT INTO event (span_id, layer, state, level) VALUES ('S-001', 'terrain', 'unexplained', 'normal');
CREATE TEMP TABLE img_event AS SELECT max(event_id) AS event_id FROM event;
INSERT INTO event_image (event_id, kind, role, source, taken_from, taken_to, bounds, width_px, height_px,
                         png, attribution)
SELECT event_id, 'true_colour', 'before', 'sentinel-2-l2a:true-colour-summer-median', '2025-06-01', '2025-08-31',
       ST_MakeEnvelope(399900, 6879900, 400100, 6880500, 3067), 20, 60,
       '\x89504e470d0a1a0a0000'::bytea, 'Contains modified Copernicus Sentinel data 2026'
FROM img_event;
SELECT pg_temp.check(
    (SELECT png_sha256 = encode(sha256('\x89504e470d0a1a0a0000'::bytea), 'hex') FROM event_image),
    'the database computes the image hash');
SELECT pg_temp.expect_error(
    $$INSERT INTO event_image (event_id, kind, role, source, taken_from, taken_to, bounds, width_px, height_px,
                               png, attribution)
      SELECT event_id, 'true_colour', 'after', 's', '2026-06-01', '2026-08-31',
             ST_MakeEnvelope(0, 0, 1, 1, 3067), 1, 1, '\x47494638'::bytea, 'a' FROM img_event$$,
    '23514', 'an image that is not a PNG is refused');
SELECT pg_temp.expect_error(
    $$INSERT INTO event_image (event_id, kind, role, source, taken_from, taken_to, bounds, width_px, height_px,
                               png, attribution)
      SELECT event_id, 'true_colour', 'during', 's', '2026-06-01', '2026-08-31',
             ST_MakeEnvelope(0, 0, 1, 1, 3067), 1, 1, '\x89504e470d0a1a0a'::bytea, 'a' FROM img_event$$,
    '23514', 'an image is before or after');
SELECT pg_temp.expect_error(
    $$INSERT INTO event_image (event_id, kind, role, source, taken_from, taken_to, bounds, width_px, height_px,
                               png, attribution)
      SELECT event_id, 'true_colour', 'after', 's', '2026-08-31', '2026-06-01',
             ST_MakeEnvelope(0, 0, 1, 1, 3067), 1, 1, '\x89504e470d0a1a0a'::bytea, 'a' FROM img_event$$,
    '23514', 'an image period does not end before it starts');
SELECT pg_temp.expect_error(
    $$INSERT INTO event_image (event_id, kind, role, source, taken_from, taken_to, bounds, width_px, height_px,
                               png, attribution)
      SELECT event_id, 'true_colour', 'before', 's', '2025-06-01', '2025-08-31',
             ST_MakeEnvelope(0, 0, 1, 1, 3067), 1, 1, '\x89504e470d0a1a0a'::bytea, 'a' FROM img_event$$,
    '23505', 'an event has one before image of each kind');
DELETE FROM event WHERE event_id = (SELECT event_id FROM img_event);
SELECT pg_temp.check((SELECT count(*) = 0 FROM event_image), 'an event''s images go with the event');

SELECT pg_temp.check((SELECT first_bad_seq IS NULL FROM ledger_verify()), 'the whole chain verifies at the end');

ROLLBACK;

\echo 'db tests: all passed'
