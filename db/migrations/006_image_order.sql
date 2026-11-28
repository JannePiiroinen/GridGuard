-- Paid image orders (backlog P-18, decision T41): the control room orders an ICEYE image for an event and
-- follows the order's state. Until there is an agreement the order runs through a mock adapter in the API,
-- with ICEYE's state machine and the times of its tiers from architecture.md, accelerated for the demo and
-- marked simulated.
--
-- The row holds the plan; the state is read from it at the time asked (created, then active or rejected
-- after the approval, then fulfilled after the delivery), so nothing has to run in the background and an
-- isolated box keeps the same clock. Every order comes with an `order_image` action, which the ledger chains.

CREATE TABLE image_order (
    order_id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    event_id         bigint NOT NULL REFERENCES event,
    action_id        bigint NOT NULL REFERENCES action,
    tier             text NOT NULL CHECK (tier IN ('commercial', 'tactical_access')),
    provider         text NOT NULL DEFAULT 'iceye',
    target           geometry(Point, 3067) NOT NULL,  -- the span's middle; ICEYE takes a point and a radius
    radius_m         integer NOT NULL CHECK (radius_m > 0),
    created_at       timestamptz NOT NULL DEFAULT now(),
    speedup          double precision NOT NULL DEFAULT 1 CHECK (speedup >= 1),  -- 60: an hour of ICEYE's time is a minute
    approve_after_s  double precision NOT NULL CHECK (approve_after_s >= 0),    -- the planned times, already accelerated
    acquire_after_s  double precision CHECK (acquire_after_s >= approve_after_s),
    deliver_after_s  double precision CHECK (deliver_after_s >= acquire_after_s),
    window_start     timestamptz,  -- the imaging window as ICEYE would set it (not accelerated)
    window_end       timestamptz,
    outcome          text NOT NULL CHECK (outcome IN ('active', 'rejected')),
    rejected_reason  text,
    simulated        boolean NOT NULL DEFAULT true,
    CHECK (outcome <> 'rejected' OR rejected_reason IS NOT NULL),
    CHECK (outcome <> 'active' OR (acquire_after_s IS NOT NULL AND deliver_after_s IS NOT NULL))
);

CREATE INDEX image_order_event_idx ON image_order (event_id, created_at DESC);

-- An order is evidence like its action: never changed or removed.
CREATE TRIGGER image_order_append_only
    BEFORE UPDATE OR DELETE ON image_order
    FOR EACH ROW EXECUTE FUNCTION action_refuse_change();
