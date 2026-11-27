-- The before and after images of an event (decision T36). The control room compares them by
-- dragging a line across them before it orders an image or a visit. They are stored in the
-- database, so the view works on the isolated machine too. The engine writes them; the API reads
-- them.
--
-- The images are not chained in the ledger (the ledger carries whole rows, and a PNG would bloat
-- it); each row carries the SHA-256 of its PNG instead, computed by the database.

CREATE TABLE event_image (
    event_id     bigint NOT NULL REFERENCES event ON DELETE CASCADE,
    kind         text NOT NULL CHECK (kind IN ('true_colour', 'radar_vh')),
    role         text NOT NULL CHECK (role IN ('before', 'after')),
    source       text NOT NULL,  -- for example 'sentinel-2-l2a:true-colour-summer-median'
    taken_from   date NOT NULL,  -- the period the image is made from
    taken_to     date NOT NULL,
    bounds       geometry(Polygon, 3067) NOT NULL,  -- the image's footprint
    width_px     integer NOT NULL CHECK (width_px BETWEEN 1 AND 4096),
    height_px    integer NOT NULL CHECK (height_px BETWEEN 1 AND 4096),
    png          bytea NOT NULL CHECK (
                     substring(png FROM 1 FOR 8) = '\x89504e470d0a1a0a'::bytea  -- the PNG signature
                     AND octet_length(png) <= 2097152),
    png_sha256   text GENERATED ALWAYS AS (encode(sha256(png), 'hex')) STORED,
    attribution  text NOT NULL,  -- for example 'Contains modified Copernicus Sentinel data 2026'
    created_at   timestamptz NOT NULL DEFAULT now(),
    simulated    boolean NOT NULL DEFAULT false,
    PRIMARY KEY (event_id, kind, role),
    CHECK (taken_to >= taken_from)
);

CREATE INDEX event_image_bounds_gist ON event_image USING gist (bounds);
