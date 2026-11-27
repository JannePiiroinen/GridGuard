-- The tamper-evident chain (decision T35).
--
-- One chain for the whole database. Every insert, update and delete on event, field_report,
-- readiness and outbound is appended automatically by a trigger through ledger_append, so the
-- engine and the API never compute a hash themselves and never reach into each other's code.
-- The ledger is append-only. ledger_verify() walks it; GET /log/verify calls it.
--
-- Each link is sha256(prev_hash || material), where material is the canonical JSON text of
-- (seq, kind, ref_id, created_at in UTC, payload). jsonb's text form is normalised (key order and
-- spacing), and the time is written in UTC, so the hash does not depend on the session's settings.
-- A cut at the end of the chain cannot be seen from inside: that is what the external anchor
-- (the ledger head sent out through Kinéis) is for.

CREATE FUNCTION ledger_material(p_seq bigint, p_kind text, p_ref_id text,
                                p_created_at timestamptz, p_payload jsonb)
RETURNS text
LANGUAGE sql STABLE AS $$
    SELECT jsonb_build_object(
        'seq', p_seq,
        'kind', p_kind,
        'ref_id', p_ref_id,
        'created_at', to_char(p_created_at AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.US"Z"'),
        'payload', p_payload
    )::text
$$;

CREATE FUNCTION ledger_hash(p_prev_hash text, p_material text)
RETURNS text
LANGUAGE sql IMMUTABLE AS $$
    SELECT encode(digest(p_prev_hash || p_material, 'sha256'), 'hex')
$$;

CREATE FUNCTION ledger_append(p_kind text, p_ref_id text, p_payload jsonb)
RETURNS ledger
LANGUAGE plpgsql AS $$
DECLARE
    v_last ledger%ROWTYPE;
    v_new  ledger%ROWTYPE;
BEGIN
    -- One writer at a time; the lock is held to the end of the caller's transaction, so the
    -- sequence has no gaps and every link sees the hash before it.
    PERFORM pg_advisory_xact_lock(hashtext('gridguard.ledger'));
    SELECT * INTO v_last FROM ledger ORDER BY seq DESC LIMIT 1;

    v_new.seq        := COALESCE(v_last.seq, 0) + 1;
    v_new.kind       := p_kind;
    v_new.ref_id     := p_ref_id;
    v_new.payload    := p_payload;
    v_new.prev_hash  := COALESCE(v_last.hash, repeat('0', 64));
    v_new.created_at := clock_timestamp();
    v_new.hash       := ledger_hash(v_new.prev_hash,
                            ledger_material(v_new.seq, p_kind, p_ref_id, v_new.created_at, p_payload));

    INSERT INTO ledger (seq, kind, ref_id, payload, prev_hash, hash, created_at)
    VALUES (v_new.seq, v_new.kind, v_new.ref_id, v_new.payload, v_new.prev_hash, v_new.hash, v_new.created_at);
    RETURN v_new;
END
$$;

-- checked: links that verified; first_bad_seq: the first broken link or NULL; head: the last good hash.
CREATE FUNCTION ledger_verify()
RETURNS TABLE (checked bigint, first_bad_seq bigint, head text)
LANGUAGE plpgsql STABLE AS $$
DECLARE
    r          ledger%ROWTYPE;
    v_prev     text := repeat('0', 64);
    v_expected bigint := 1;
BEGIN
    checked := 0;
    first_bad_seq := NULL;
    head := NULL;
    FOR r IN SELECT * FROM ledger ORDER BY seq LOOP
        IF r.seq <> v_expected
           OR r.prev_hash <> v_prev
           OR r.hash <> ledger_hash(r.prev_hash,
                            ledger_material(r.seq, r.kind, r.ref_id, r.created_at, r.payload)) THEN
            first_bad_seq := r.seq;
            RETURN NEXT;
            RETURN;
        END IF;
        checked := checked + 1;
        v_prev := r.hash;
        head := r.hash;
        v_expected := v_expected + 1;
    END LOOP;
    RETURN NEXT;
END
$$;

-- The ledger is append-only.
CREATE FUNCTION ledger_refuse_change()
RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'the ledger is append-only: % refused', TG_OP
        USING ERRCODE = 'insufficient_privilege';
END
$$;

CREATE TRIGGER ledger_append_only
    BEFORE UPDATE OR DELETE ON ledger
    FOR EACH ROW EXECUTE FUNCTION ledger_refuse_change();

CREATE TRIGGER ledger_no_truncate
    BEFORE TRUNCATE ON ledger
    FOR EACH STATEMENT EXECUTE FUNCTION ledger_refuse_change();

-- Chain every change of the evidence tables. TG_ARGV[0] names the row's id column.
CREATE FUNCTION ledger_chain_row()
RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    v_row jsonb;
BEGIN
    IF TG_OP = 'DELETE' THEN
        v_row := to_jsonb(OLD);
    ELSE
        v_row := to_jsonb(NEW);
    END IF;
    PERFORM ledger_append(TG_TABLE_NAME, v_row ->> TG_ARGV[0],
                          jsonb_build_object('op', lower(TG_OP), 'row', v_row));
    RETURN NULL;
END
$$;

CREATE TRIGGER event_chain
    AFTER INSERT OR UPDATE OR DELETE ON event
    FOR EACH ROW EXECUTE FUNCTION ledger_chain_row('event_id');

CREATE TRIGGER field_report_chain
    AFTER INSERT OR UPDATE OR DELETE ON field_report
    FOR EACH ROW EXECUTE FUNCTION ledger_chain_row('report_id');

CREATE TRIGGER readiness_chain
    AFTER INSERT OR UPDATE OR DELETE ON readiness
    FOR EACH ROW EXECUTE FUNCTION ledger_chain_row('readiness_id');

CREATE TRIGGER outbound_chain
    AFTER INSERT OR UPDATE OR DELETE ON outbound
    FOR EACH ROW EXECUTE FUNCTION ledger_chain_row('out_id');
