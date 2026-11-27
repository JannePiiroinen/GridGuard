-- Seed actions (simulated): the control room has sent a crew to one span and ordered an image for
-- another, so the field engineer's phone has a task before anyone clicks. Run by db/seed.sh after
-- 001_demo_events.sql; a second run changes nothing.

\set ON_ERROR_STOP on

SELECT EXISTS (SELECT 1 FROM action WHERE set_by = 'seed') AS already_seeded \gset
\if :already_seeded
    \echo 'seed: actions already applied, nothing to do'
    \quit
\endif

INSERT INTO action (event_id, action, set_by, set_at, reason, level, simulated)
SELECT e.event_id, a.action, 'seed', now() - make_interval(hours => a.hours_ago), a.reason, 'normal', true
FROM (VALUES
    ('S-102', 'dispatch', 'No register explains the change and the span is critical; a crew goes today.', 3),
    ('S-063', 'order_image', 'The declaration is smaller than the change; an image settles it before a visit.', 2)
) AS a(span_id, action, reason, hours_ago)
JOIN event e ON e.span_id = a.span_id AND e.simulated;

SELECT action, count(*) AS actions FROM action WHERE set_by = 'seed' GROUP BY action ORDER BY action;
