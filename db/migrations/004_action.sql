-- What a person in the control room decided for an event (decision T36): add it to a planned
-- route, order an image, send a crew, or wait for the next free look. The API writes it
-- (POST /events/{id}/action); the field engineer's task list is the events whose latest action is
-- route or dispatch.
--
-- An action is a person's decision and evidence: it is never changed or removed. A changed mind is
-- a new action, and every action is chained in the ledger like a field report.

CREATE TABLE action (
    action_id   bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    event_id    bigint NOT NULL REFERENCES event,  -- no cascade: a decision outlives a rerun
    action      text NOT NULL CHECK (action IN ('route', 'order_image', 'dispatch', 'wait_free')),
    set_by      text NOT NULL CHECK (length(btrim(set_by)) > 0),
    set_at      timestamptz NOT NULL DEFAULT now(),
    reason      text,
    level       text NOT NULL CHECK (level IN ('normal', 'disturbance', 'exceptional')),  -- the readiness level it was decided under
    simulated   boolean NOT NULL DEFAULT false
);

CREATE INDEX action_event_idx ON action (event_id, set_at DESC);

CREATE FUNCTION action_refuse_change()
RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'an action is never changed: % refused; record a new action instead', TG_OP
        USING ERRCODE = 'insufficient_privilege';
END
$$;

CREATE TRIGGER action_append_only
    BEFORE UPDATE OR DELETE ON action
    FOR EACH ROW EXECUTE FUNCTION action_refuse_change();

-- The ledger gets its fifth kind.
ALTER TABLE ledger DROP CONSTRAINT ledger_kind_check;
ALTER TABLE ledger ADD CONSTRAINT ledger_kind_check
    CHECK (kind IN ('event', 'field_report', 'readiness', 'outbound', 'action'));

CREATE TRIGGER action_chain
    AFTER INSERT ON action
    FOR EACH ROW EXECUTE FUNCTION ledger_chain_row('action_id');
