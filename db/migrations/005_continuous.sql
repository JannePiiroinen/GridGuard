-- Continuous monitoring (decision T40) and a person's dismissal (decision T38), 28.11.2026.
--
-- Every free overpass is compared as it arrives, and each pass updates the span's event in place. The event
-- says when the change was first seen, the latest pass that compared the span, and how many consecutive
-- passes agree that the change is there. Layers that are not compared per pass leave the three fields empty.
ALTER TABLE event
    ADD COLUMN first_seen_at   timestamptz,
    ADD COLUMN last_pass_at    timestamptz,
    ADD COLUMN passes_agreeing integer CHECK (passes_agreeing >= 0),
    ADD CONSTRAINT event_seen_order CHECK (first_seen_at IS NULL OR last_pass_at IS NULL OR first_seen_at <= last_pass_at);

-- A person may dismiss a finding ("nothing there"), always with a reason: the dismissals in the ledger are how
-- the false alarm rate is counted, measured rather than promised.
ALTER TABLE action DROP CONSTRAINT action_action_check;
ALTER TABLE action ADD CONSTRAINT action_action_check
    CHECK (action IN ('route', 'order_image', 'dispatch', 'wait_free', 'dismiss'));
ALTER TABLE action ADD CONSTRAINT action_dismiss_reason
    CHECK (action <> 'dismiss' OR length(btrim(coalesce(reason, ''))) > 0);

-- The control room's views of a change (P-15): the change itself, a shortwave-infrared false colour, the best
-- single clear scene, and MML's open orthophoto as the background, beside the summer true colour and the radar.
ALTER TABLE event_image DROP CONSTRAINT event_image_kind_check;
ALTER TABLE event_image ADD CONSTRAINT event_image_kind_check
    CHECK (kind IN ('true_colour', 'radar_vh', 'change', 'false_colour', 'scene_true_colour', 'orthophoto'));
