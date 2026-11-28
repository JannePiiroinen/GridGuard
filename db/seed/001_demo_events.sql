-- Seed rows for the UI before the engine has run (S-2, Janne's part).
--
-- Every row here is simulated = true and is shown as simulated wherever it appears. The rows sit on
-- the real spans of the demo line, so the line must be loaded first (Petri's gg-grid). Run with
-- db/seed.sh; a second run changes nothing. Prices and probabilities are illustrative, not measured.
--
-- action_costs, as the UI reads it: {"<action>": {"eur": <price>, "delay_h": <hours until known>}}
-- for each of wait_free, image and visit.

\set ON_ERROR_STOP on

SELECT count(*) = 0 AS no_spans FROM span \gset
\if :no_spans
    \echo 'seed: no spans in the database; load the line first (gg-grid), then run this again'
    \quit
\endif

SELECT EXISTS (SELECT 1 FROM explainer WHERE source LIKE 'seed:%') AS already_seeded \gset
\if :already_seeded
    \echo 'seed: already applied, nothing to do'
    \quit
\endif

BEGIN;

-- The readiness level a person has set. A readiness row has no simulated flag, so the reason says it.
INSERT INTO readiness (level, set_by, set_at, reason)
VALUES ('normal', 'seed', now() - interval '2 days',
        'Seed row (simulated): normal conditions for the UI before the engine has run');

-- What each seeded event is: the span, the layer, the change and how it ended.
-- Each case is keyed by its place on the original 131-span demo line (S-063 is the 63rd span); the
-- place is mapped onto whichever line is loaded, so the seeds follow a new demo area.
CREATE TEMP TABLE seed_case (
    case_key    text PRIMARY KEY,
    layer       text NOT NULL,
    source      text NOT NULL,
    days_ago    integer NOT NULL,   -- t_end of the observation
    area_m2     double precision NOT NULL,
    magnitude   double precision NOT NULL,
    exp_kind    text,               -- the explainer near it, if any
    exp_days    integer,            -- how many days before t_end the explainer became valid
    state       text NOT NULL,
    rejected    text[] NOT NULL DEFAULT '{}',
    p           double precision,
    queue       text NOT NULL,
    action      text,
    wait_h      double precision
) ON COMMIT DROP;

INSERT INTO seed_case VALUES
    -- explained: an open register or the operator's own list accounts for the change
    ('S-012', 'terrain', 'sentinel2_ndmi',   21, 14200, -0.21, 'forest_use_declaration', 240, 'explained',   '{}', 0.004, 'none', NULL, NULL),
    ('S-030', 'terrain', 'sentinel2_ndmi',   21,  6100, -0.15, 'field_parcel',           120, 'explained',   '{}', 0.020, 'none', NULL, NULL),
    ('S-047', 'terrain', 'sentinel1_mosaic', 14,  9800, -1.60, 'forest_use_declaration', 400, 'explained',   '{}', 0.011, 'none', NULL, NULL),
    ('S-071', 'terrain', 'sentinel2_ndmi',   21,  3900, -0.18, 'operator_worklist',       30, 'explained',   '{}', 0.009, 'none', NULL, NULL),
    ('S-088', 'terrain', 'sentinel1_mosaic', 14, 11300, -1.90, 'forest_use_declaration', 600, 'explained',   '{}', 0.006, 'none', NULL, NULL),
    -- unexplained: nothing explains it, or the explanation did not hold
    ('S-063', 'terrain', 'sentinel2_ndmi',   21,  8700, -0.24, 'forest_use_declaration',  90, 'unexplained', '{wider_than_declared}', 0.0015, 'hybrid', 'image', NULL),
    ('S-102', 'terrain', 'sentinel1_mosaic',  9,  2600, -2.40, NULL,                    NULL, 'unexplained', '{}', 0.0008, 'hybrid', 'visit', NULL),
    ('S-055', 'terrain', 'sentinel2_ndmi',   21,  1900, -0.14, 'forest_use_declaration',  -11, 'unexplained', '{before_declaration}', 0.030, 'maintenance', 'wait_free', 96),
    ('S-019', 'terrain', 'sentinel1_mosaic', 14,  1300, -1.10, NULL,                    NULL, 'unexplained', '{}', 0.045, 'maintenance', 'wait_free', 60),
    ('S-115', 'terrain', 'sentinel2_ndmi',   21,  2200, -0.13, NULL,                    NULL, 'unexplained', '{}', 0.060, 'maintenance', 'wait_free', 132),
    -- unchecked: the check could not run, which never reads as a pass
    ('S-040', 'terrain', 'sentinel1_mosaic', 14,  4100, -1.30, NULL,                    NULL, 'unchecked',   '{}', NULL,  'none', NULL, NULL),
    ('S-126', 'terrain', 'sentinel1_mosaic',  9,  5200, -2.10, 'weather',                  2, 'unchecked',   '{}', NULL,  'none', NULL, NULL);

ALTER TABLE seed_case ADD COLUMN span_id text;
WITH spans AS (
    SELECT span_id, row_number() OVER (ORDER BY line_id, span_id) AS rn, count(*) OVER () AS n FROM span
)
UPDATE seed_case c SET span_id = s.span_id
FROM spans s
WHERE s.rn = greatest(1, round(substring(c.case_key FROM '[0-9]+')::integer * s.n / 131.0));
DELETE FROM seed_case WHERE span_id IS NULL;

-- One observation per case: a round patch beside the middle of the span.
CREATE TEMP TABLE seed_obs ON COMMIT DROP AS
WITH ins AS (
    INSERT INTO observation (span_id, layer, source, t_start, t_end, magnitude, area_m2, geom, simulated)
    SELECT c.span_id, c.layer, c.source,
           now() - make_interval(days => c.days_ago + 12), now() - make_interval(days => c.days_ago),
           c.magnitude, c.area_m2,
           ST_Buffer(ST_Translate(ST_LineInterpolatePoint(s.geom, 0.5), 35, 0), sqrt(c.area_m2 / pi())),
           true
    FROM seed_case c JOIN span s USING (span_id)
    RETURNING obs_id, span_id
)
SELECT * FROM ins;

-- The explainers near the changes. A declaration that was too small or too late is still stored;
-- the event says why it did not explain.
CREATE TEMP TABLE seed_exp ON COMMIT DROP AS
WITH ins AS (
    INSERT INTO explainer (kind, geom, valid_from, valid_to, source, version, simulated)
    SELECT c.exp_kind,
           ST_Buffer(ST_Translate(ST_LineInterpolatePoint(s.geom, 0.5), 35, 0),
                     sqrt(c.area_m2 / pi()) * CASE WHEN 'wider_than_declared' = ANY (c.rejected) THEN 0.6 ELSE 1.3 END),
           now() - make_interval(days => c.days_ago + c.exp_days),
           CASE c.exp_kind
               WHEN 'forest_use_declaration' THEN now() - make_interval(days => c.days_ago + c.exp_days) + interval '3 years'
               WHEN 'weather' THEN now() - make_interval(days => c.days_ago + c.exp_days) + interval '4 days'
               ELSE now() + interval '1 year'
           END,
           'seed:' || c.exp_kind || ':' || c.span_id, 'seed-1', true
    FROM seed_case c JOIN span s USING (span_id)
    WHERE c.exp_kind IS NOT NULL
    RETURNING exp_id, source
)
SELECT exp_id, split_part(source, ':', 3) AS span_id FROM ins;

-- The events, under the readiness level above.
INSERT INTO event (span_id, obs_id, layer, state, exp_id, explanation_rejected, p, score, queue, level,
                   recommended_action, action_costs, wait_free_until, wait_delay_h, created_at, simulated)
SELECT c.span_id, o.obs_id, c.layer, c.state, e.exp_id, c.rejected,
       c.p, CASE WHEN c.p IS NULL THEN NULL ELSE round(ln(1 / c.p)::numeric, 2)::double precision END,
       c.queue, 'normal',
       c.action,
       CASE WHEN c.action IS NULL THEN NULL ELSE jsonb_build_object(
           'wait_free', jsonb_build_object('eur', 0, 'delay_h', coalesce(c.wait_h, 72)),
           'image',     jsonb_build_object('eur', 900, 'delay_h', 48),
           'visit',     jsonb_build_object('eur', coalesce(s.visit_cost_eur, 650), 'delay_h', 24)) END,
       CASE WHEN c.wait_h IS NULL THEN NULL ELSE now() + make_interval(hours => c.wait_h::integer) END,
       c.wait_h,
       now() - make_interval(days => c.days_ago) + interval '6 hours',
       true
FROM seed_case c
JOIN span s USING (span_id)
JOIN seed_obs o USING (span_id)
LEFT JOIN seed_exp e USING (span_id);

-- Two crews' answers on the hybrid queue's visit, kept side by side (several reports per event).
INSERT INTO field_report (client_id, event_id, tower_id, result, note, geom, position_source,
                          position_quality, reported_at, received_at, simulated)
SELECT r.client_id::uuid, ev.event_id, s.tower_b, r.result, r.note,
       ST_LineInterpolatePoint(s.geom, 1.0), r.position_source, r.position_quality::jsonb,
       now() - make_interval(hours => r.hours_ago), now() - make_interval(hours => r.hours_ago - r.offline_h),
       true
FROM (VALUES
    ('7b1e6a52-3c55-4f3e-9a11-5c2f0b6d0001', 'confirmed', 'Fresh ruts and a cleared patch beside the tower; no declaration posted.',
     'tower_number', '{"source": "tower_number", "accuracy_m": 15}', 20, 3),
    ('7b1e6a52-3c55-4f3e-9a11-5c2f0b6d0002', 'no_access', 'Road gate locked; viewed from 400 m.',
     'simulated', '{"source": "galileo", "accuracy_m": 4, "osnma": "unknown"}', 26, 0)
) AS r(client_id, result, note, position_source, position_quality, hours_ago, offline_h)
JOIN event ev ON ev.span_id = (SELECT span_id FROM seed_case WHERE case_key = 'S-102') AND ev.simulated
JOIN span s ON s.span_id = ev.span_id;

COMMIT;

SELECT state, queue, count(*) AS events FROM event WHERE simulated GROUP BY state, queue ORDER BY state, queue;
