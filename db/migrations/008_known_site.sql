-- A known site and an experimental view (decisions T56, T58), 28.11.2026.
--
-- "No action: known site" (`accept`): a person accepts what is there as the site's normal. The finding leaves the
-- queue and is not a false alarm (a dismissal, "nothing there", is: T38). It comes back when the engine's site
-- watch sees the change begin again after the decision, exactly as a dismissal does.
ALTER TABLE action DROP CONSTRAINT action_action_check;
ALTER TABLE action ADD CONSTRAINT action_action_check
    CHECK (action IN ('route', 'order_image', 'dispatch', 'wait_free', 'dismiss', 'accept'));

-- A simulated, experimental super-resolution view: what a model such as SEN2SR could show at 2.5 m at best, stood
-- in for by MML's orthophoto resampled to 2.5 m. Always simulated = true, and the control room says so.
ALTER TABLE event_image DROP CONSTRAINT event_image_kind_check;
ALTER TABLE event_image ADD CONSTRAINT event_image_kind_check
    CHECK (kind IN ('true_colour', 'radar_vh', 'change', 'false_colour', 'scene_true_colour', 'orthophoto',
                    'superres_sim'));
ALTER TABLE event_image ADD CONSTRAINT event_image_superres_simulated
    CHECK (kind <> 'superres_sim' OR simulated);
