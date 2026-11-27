-- GridGuard schema: the data contract of docs/architecture.md (decision T35).
--
-- Geometries are stored in EPSG:3067 and served in EPSG:4326 by the API.
-- Every data table carries `simulated`, and the UI marks a simulated row wherever it is shown.
-- Enum values are English text with CHECK constraints, so a new value is one ALTER, not a type change.
-- The tamper-evident chain (`ledger`) is filled by triggers defined in 002_ledger.sql.

CREATE EXTENSION IF NOT EXISTS postgis;
CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- The grid ------------------------------------------------------------------------------------

CREATE TABLE line (
    line_id     text PRIMARY KEY,
    voltage_kv  integer NOT NULL CHECK (voltage_kv > 0),
    geom        geometry(MultiLineString, 3067) NOT NULL,
    simulated   boolean NOT NULL DEFAULT false
);

CREATE TABLE tower (
    tower_id    text PRIMARY KEY,
    line_id     text NOT NULL REFERENCES line,
    number      text NOT NULL,  -- the number on the tower plate, the field crew's primary location
    geom        geometry(Point, 3067) NOT NULL,
    simulated   boolean NOT NULL DEFAULT false,
    UNIQUE (line_id, number)
);

-- Span ids (S-014) and tower ids (T-147) are built by the engine from the line and the tower
-- numbers, so a rerun gives the same ids and field reports stay attached to their spans.
CREATE TABLE span (
    span_id                 text PRIMARY KEY,
    line_id                 text NOT NULL REFERENCES line,
    tower_a                 text NOT NULL REFERENCES tower,
    tower_b                 text NOT NULL REFERENCES tower,
    geom                    geometry(LineString, 3067) NOT NULL,
    voltage_kv              integer NOT NULL CHECK (voltage_kv > 0),
    -- The operator's own weight for how far a fault on the span would spread (decision T15).
    -- Simulated in the demo, so it carries its own flag beside the span's real geometry.
    criticality             double precision NOT NULL DEFAULT 1.0 CHECK (criticality > 0),
    criticality_simulated   boolean NOT NULL DEFAULT true,
    corridor_geom           geometry(MultiPolygon, 3067),
    reference_geom          geometry(MultiPolygon, 3067),
    -- Terrain (decision P2) and the next free look (decision P5).
    water_share             double precision CHECK (water_share BETWEEN 0 AND 1),
    wet_ground              boolean,
    radar_visible           boolean,
    walk_min_from_road      double precision CHECK (walk_min_from_road >= 0),
    visit_cost_eur          numeric(10, 2) CHECK (visit_cost_eur >= 0),
    next_free_pass_at       timestamptz,
    next_free_pass_mission  text CHECK (next_free_pass_mission IN ('S1', 'S2')),
    simulated               boolean NOT NULL DEFAULT false,
    CHECK (tower_a <> tower_b)
);

-- What the satellites and the other layers saw -------------------------------------------------

CREATE TABLE observation (
    obs_id      bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    span_id     text NOT NULL REFERENCES span,
    layer       text NOT NULL CHECK (layer IN ('terrain', 'structure', 'signal', 'grid')),
    source      text NOT NULL,
    t_start     timestamptz NOT NULL,
    t_end       timestamptz NOT NULL,  -- data age is computed from this in the query, never stored
    magnitude   double precision,
    area_m2     double precision CHECK (area_m2 >= 0),
    geom        geometry(Geometry, 3067),
    simulated   boolean NOT NULL DEFAULT false,
    CHECK (t_end >= t_start)
);

-- What explains a change -------------------------------------------------------------------------

CREATE TABLE explainer (
    exp_id      bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    kind        text NOT NULL CHECK (kind IN (
                    'forest_use_declaration', 'completion_declaration', 'field_parcel',
                    'building_permit', 'soil_extraction', 'peat_production', 'road_work',
                    'weather', 'lightning', 'planned_outage', 'radd', 'operator_worklist')),
    geom        geometry(Geometry, 3067),
    valid_from  timestamptz,
    valid_to    timestamptz,
    source      text NOT NULL,  -- the register and its own id, for example metsakeskus:12345
    version     text,
    simulated   boolean NOT NULL DEFAULT false,
    CHECK (valid_to IS NULL OR valid_from IS NULL OR valid_to >= valid_from)
);

-- The readiness level and the prices ----------------------------------------------------------

CREATE TABLE readiness (
    readiness_id  bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    level         text NOT NULL CHECK (level IN ('normal', 'disturbance', 'exceptional')),
    set_by        text NOT NULL,
    set_at        timestamptz NOT NULL DEFAULT now(),
    reason        text NOT NULL CHECK (length(btrim(reason)) > 0)  -- a person always says why
);

CREATE TABLE cost_params (
    level                 text PRIMARY KEY CHECK (level IN ('normal', 'disturbance', 'exceptional')),
    visit_dedicated_eur   numeric(10, 2) NOT NULL CHECK (visit_dedicated_eur >= 0),
    visit_piggyback_eur   numeric(10, 2) NOT NULL CHECK (visit_piggyback_eur >= 0),
    image_eur             numeric(10, 2) NOT NULL CHECK (image_eur >= 0),
    miss_eur              numeric(12, 2) NOT NULL CHECK (miss_eur >= 0),
    explainer_trust       double precision NOT NULL CHECK (explainer_trust BETWEEN 0 AND 1),
    capacity_maintenance  integer NOT NULL CHECK (capacity_maintenance >= 0),
    capacity_hybrid       integer NOT NULL CHECK (capacity_hybrid >= 0),
    km                    numeric(10, 2) NOT NULL CHECK (km > 0)
);

-- The decision -----------------------------------------------------------------------------------

CREATE TABLE event (
    event_id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    span_id               text NOT NULL REFERENCES span,
    obs_id                bigint REFERENCES observation,
    layer                 text NOT NULL CHECK (layer IN ('terrain', 'structure', 'signal', 'grid')),
    state                 text NOT NULL CHECK (state IN ('explained', 'unexplained', 'unchecked')),
    exp_id                bigint REFERENCES explainer,
    -- An explainer does not vouch for itself (decision P4): why an explanation was rejected.
    explanation_rejected  text[] NOT NULL DEFAULT '{}' CHECK (explanation_rejected <@
                              ARRAY['wider_than_declared', 'before_declaration', 'different_kind']::text[]),
    p                     double precision CHECK (p BETWEEN 0 AND 1),
    score                 double precision,
    queue                 text NOT NULL DEFAULT 'none' CHECK (queue IN ('maintenance', 'hybrid', 'none')),
    level                 text NOT NULL CHECK (level IN ('normal', 'disturbance', 'exceptional')),
    recommended_action    text CHECK (recommended_action IN ('wait_free', 'image', 'visit')),
    action_costs          jsonb CHECK (action_costs IS NULL OR jsonb_typeof(action_costs) = 'object'),
    wait_free_until       timestamptz,
    wait_delay_h          double precision CHECK (wait_delay_h >= 0),
    created_at            timestamptz NOT NULL DEFAULT now(),
    simulated             boolean NOT NULL DEFAULT false,
    -- An explained event always names its explainer, and a rejected explanation never explains.
    CHECK (state <> 'explained' OR exp_id IS NOT NULL),
    CHECK (state <> 'explained' OR cardinality(explanation_rejected) = 0)
);

-- The field ------------------------------------------------------------------------------------

CREATE TABLE field_report (
    report_id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    client_id         uuid NOT NULL UNIQUE,  -- made on the phone, so an offline sync never stores a report twice
    event_id          bigint NOT NULL REFERENCES event,
    tower_id          text REFERENCES tower,
    result            text NOT NULL CHECK (result IN ('confirmed', 'rejected', 'no_access')),
    note              text,
    geom              geometry(Point, 3067),
    position_source   text NOT NULL CHECK (position_source IN ('tower_number', 'galileo', 'gnss', 'simulated')),
    position_quality  jsonb CHECK (
                          position_quality IS NULL
                          OR (jsonb_typeof(position_quality) = 'object'
                              AND (NOT (position_quality ? 'osnma')
                                   OR position_quality ->> 'osnma' IN ('verified', 'failed', 'unknown')))),
    reported_at       timestamptz NOT NULL,  -- on the device
    received_at       timestamptz NOT NULL DEFAULT now(),  -- on the server
    simulated         boolean NOT NULL DEFAULT false
);

-- The tamper-evident chain and the way out -----------------------------------------------------

CREATE TABLE ledger (
    seq         bigint PRIMARY KEY CHECK (seq > 0),
    kind        text NOT NULL CHECK (kind IN ('event', 'field_report', 'readiness', 'outbound')),
    ref_id      text NOT NULL,
    payload     jsonb NOT NULL,
    prev_hash   text NOT NULL CHECK (prev_hash ~ '^[0-9a-f]{64}$'),
    hash        text NOT NULL UNIQUE CHECK (hash ~ '^[0-9a-f]{64}$'),
    created_at  timestamptz NOT NULL
);

CREATE TABLE outbound (
    out_id       bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    ledger_seq   bigint NOT NULL REFERENCES ledger (seq),  -- the ledger head the alert anchors
    channel      text NOT NULL CHECK (channel IN ('kineis')),
    payload_hex  text NOT NULL CHECK (payload_hex ~ '^([0-9a-f]{2}){1,16}$'),  -- at most 16 bytes
    sent_at      timestamptz,
    status       text NOT NULL DEFAULT 'queued' CHECK (status IN ('queued', 'sent', 'failed')),
    simulated    boolean NOT NULL DEFAULT false,
    CHECK (status <> 'sent' OR sent_at IS NOT NULL)
);

-- Indexes ----------------------------------------------------------------------------------------

CREATE INDEX line_geom_idx ON line USING gist (geom);
CREATE INDEX tower_geom_idx ON tower USING gist (geom);
CREATE INDEX span_geom_idx ON span USING gist (geom);
CREATE INDEX span_corridor_idx ON span USING gist (corridor_geom);
CREATE INDEX observation_span_idx ON observation (span_id, t_end);
CREATE INDEX observation_geom_idx ON observation USING gist (geom);
CREATE INDEX explainer_geom_idx ON explainer USING gist (geom);
CREATE INDEX explainer_kind_idx ON explainer (kind, valid_from, valid_to);
CREATE INDEX event_span_idx ON event (span_id, created_at);
CREATE INDEX event_state_queue_idx ON event (state, queue);
CREATE INDEX field_report_event_idx ON field_report (event_id);
