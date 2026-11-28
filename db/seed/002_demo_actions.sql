-- Seed actions (simulated): the control room has sent a crew to one span and ordered an image for
-- another, so the field engineer's phone has a task before anyone clicks. Run by db/seed.sh after
-- 001_demo_events.sql; a second run changes nothing.

\set ON_ERROR_STOP on

SELECT EXISTS (SELECT 1 FROM action WHERE set_by = 'seed') AS already_seeded \gset
\if :already_seeded
    \echo 'seed: actions already applied, nothing to do'
    \quit
\endif

-- The cases are found by what they are, not by span id, so the seeds follow any demo line: the crew
-- goes to the hybrid case recommended for a visit, the image is ordered for the one whose declaration
-- was narrower than the change.
INSERT INTO action (event_id, action, set_by, set_at, reason, level, simulated)
SELECT e.event_id, a.action, 'seed', now() - make_interval(hours => a.hours_ago), a.reason, 'normal', true
FROM (VALUES
    ('visit', '{}'::text[], 'dispatch', 'No register explains the change and the span is critical; a crew goes today.', 3),
    ('image', '{wider_than_declared}'::text[], 'order_image', 'The declaration is smaller than the change; an image settles it before a visit.', 2)
) AS a(recommended, rejected, action, reason, hours_ago)
JOIN event e ON e.simulated AND e.state = 'unexplained' AND e.queue = 'hybrid'
            AND e.recommended_action = a.recommended AND e.explanation_rejected = a.rejected;

SELECT action, count(*) AS actions FROM action WHERE set_by = 'seed' GROUP BY action ORDER BY action;
