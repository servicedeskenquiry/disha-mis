-- DISHA MIS Phase 11: client suggestions of 24.12.2026
--   * Outcome Reporting (stored with Case Studies, so library_items may now
--     hold kind = 'outcome')
--   * Beneficiary & Welfare Support: tables beneficiaries and benefits
--   * Backup & Restore now also saves and restores these two tables
-- Run this whole file ONCE in the Supabase SQL Editor, BEFORE uploading the
-- Phase 11 code. The current site keeps working after it runs.
-- Safe to run more than once. It does not change or delete any report,
-- entry or user.

-- 1. Outcome Reporting ───────────────────────────────────────────────
ALTER TABLE library_items DROP CONSTRAINT IF EXISTS library_items_kind_check;
ALTER TABLE library_items ADD CONSTRAINT library_items_kind_check
    CHECK (kind IN ('case_study','scheme','news','outcome'));

-- 2. Beneficiary profiles (one row per person) ──────────────────────
-- The unique ID shown in the app is DB- plus the id (DB-00012).
CREATE TABLE IF NOT EXISTS beneficiaries (
    id                BIGSERIAL PRIMARY KEY,
    reg_no            TEXT,                         -- registration / NFDP / other number
    name              TEXT NOT NULL,
    age               INTEGER,
    gender            TEXT,
    phone             TEXT,
    district          TEXT,
    block             TEXT,
    gp                TEXT,
    village           TEXT,
    occupation        TEXT,                         -- Fisher, Fish Worker, Fish Vendor, ...
    memberships       TEXT[] DEFAULT '{}',          -- FPG, Cooperative, DMF, UMF, SHG, ...
    membership_other  TEXT,
    remarks           TEXT,
    created_by        TEXT,
    created_by_name   TEXT,
    created_at        TIMESTAMPTZ DEFAULT NOW(),
    updated_at        TIMESTAMPTZ,
    history           JSONB DEFAULT '[]'::jsonb
);
CREATE INDEX IF NOT EXISTS beneficiaries_place_idx ON beneficiaries (district, block, village);
CREATE INDEX IF NOT EXISTS beneficiaries_reg_idx   ON beneficiaries (lower(reg_no));

-- 3. Benefits (one row per benefit received or applied for) ─────────
CREATE TABLE IF NOT EXISTS benefits (
    id                BIGSERIAL PRIMARY KEY,
    beneficiary_id    BIGINT NOT NULL REFERENCES beneficiaries (id) ON DELETE CASCADE,
    institution       TEXT,                         -- department / institution
    scheme            TEXT,                         -- scheme / project / programme
    sector            TEXT,                         -- Government / Non-Government / CSR / Other
    level             TEXT,                         -- Central / State / Other institutional support
    category          TEXT,
    nature            TEXT,                         -- Financial, Material, Equipment, ...
    amount            NUMERIC(14, 2),               -- amount or estimated value (Rs)
    quantity          TEXT,                         -- quantity / type of material
    applied_date      DATE,
    benefit_date      DATE,                         -- date received
    status            TEXT,                         -- Applied / Pending ... Fully received
    verification      TEXT,
    verified_by       TEXT,
    verified_on       DATE,
    remarks           TEXT,
    attachments       JSONB DEFAULT '[]'::jsonb,    -- files in Backblaze B2
    created_by        TEXT,
    created_by_name   TEXT,
    created_at        TIMESTAMPTZ DEFAULT NOW(),
    updated_at        TIMESTAMPTZ,
    history           JSONB DEFAULT '[]'::jsonb
);
CREATE INDEX IF NOT EXISTS benefits_beneficiary_idx ON benefits (beneficiary_id);
CREATE INDEX IF NOT EXISTS benefits_scheme_idx      ON benefits (scheme);

-- Only the app (service_role key) may read or change them
ALTER TABLE beneficiaries ENABLE ROW LEVEL SECURITY;
ALTER TABLE benefits      ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON beneficiaries, benefits FROM anon, authenticated;
REVOKE ALL ON SEQUENCE beneficiaries_id_seq, benefits_id_seq FROM anon, authenticated;

-- 4. Restore function: now also restores the two new tables ─────────
-- Backups made before Phase 11 have no beneficiaries; the current ones
-- are then kept.
CREATE OR REPLACE FUNCTION disha_restore(payload jsonb) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
DECLARE
    n_reports  integer;
    n_users    integer;
    n_settings integer := 0;
    n_library  integer := 0;
    n_benef    integer := 0;
    n_benefits integer := 0;
BEGIN
    IF payload->>'app' IS DISTINCT FROM 'disha-mis'
       OR jsonb_typeof(payload->'tables'->'reports')   IS DISTINCT FROM 'array'
       OR jsonb_typeof(payload->'tables'->'app_users') IS DISTINCT FROM 'array' THEN
        RAISE EXCEPTION 'Not a DISHA MIS backup';
    END IF;

    DELETE FROM reports WHERE true;
    INSERT INTO reports
        SELECT * FROM jsonb_populate_recordset(NULL::reports, payload->'tables'->'reports');
    GET DIAGNOSTICS n_reports = ROW_COUNT;

    DELETE FROM app_users WHERE true;
    INSERT INTO app_users
        SELECT * FROM jsonb_populate_recordset(NULL::app_users, payload->'tables'->'app_users');
    GET DIAGNOSTICS n_users = ROW_COUNT;

    IF jsonb_typeof(payload->'tables'->'app_settings') = 'array' THEN
        DELETE FROM app_settings WHERE true;
        INSERT INTO app_settings
            SELECT * FROM jsonb_populate_recordset(NULL::app_settings, payload->'tables'->'app_settings');
        GET DIAGNOSTICS n_settings = ROW_COUNT;
    END IF;

    IF jsonb_typeof(payload->'tables'->'library_items') = 'array' THEN
        DELETE FROM library_items WHERE true;
        INSERT INTO library_items
            SELECT * FROM jsonb_populate_recordset(NULL::library_items, payload->'tables'->'library_items');
        GET DIAGNOSTICS n_library = ROW_COUNT;
        PERFORM setval(pg_get_serial_sequence('library_items', 'id'),
                       COALESCE((SELECT max(id) FROM library_items), 0) + 1, false);
    END IF;

    IF jsonb_typeof(payload->'tables'->'beneficiaries') = 'array' THEN
        DELETE FROM benefits WHERE true;
        DELETE FROM beneficiaries WHERE true;
        INSERT INTO beneficiaries
            SELECT * FROM jsonb_populate_recordset(NULL::beneficiaries, payload->'tables'->'beneficiaries');
        GET DIAGNOSTICS n_benef = ROW_COUNT;
        PERFORM setval(pg_get_serial_sequence('beneficiaries', 'id'),
                       COALESCE((SELECT max(id) FROM beneficiaries), 0) + 1, false);
        IF jsonb_typeof(payload->'tables'->'benefits') = 'array' THEN
            INSERT INTO benefits
                SELECT * FROM jsonb_populate_recordset(NULL::benefits, payload->'tables'->'benefits');
            GET DIAGNOSTICS n_benefits = ROW_COUNT;
        END IF;
        PERFORM setval(pg_get_serial_sequence('benefits', 'id'),
                       COALESCE((SELECT max(id) FROM benefits), 0) + 1, false);
    END IF;

    -- New reports continue numbering after the highest restored id
    PERFORM setval(pg_get_serial_sequence('reports', 'id'),
                   COALESCE((SELECT max(id) FROM reports), 0) + 1, false);

    RETURN jsonb_build_object('reports', n_reports, 'app_users', n_users,
                              'app_settings', n_settings, 'library_items', n_library,
                              'beneficiaries', n_benef, 'benefits', n_benefits);
END;
$$;
REVOKE ALL ON FUNCTION disha_restore(jsonb) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION disha_restore(jsonb) TO service_role;

-- 5. Check: this should show two rows, beneficiaries and benefits ────
SELECT table_name FROM information_schema.tables
 WHERE table_schema = 'public' AND table_name IN ('beneficiaries', 'benefits')
 ORDER BY table_name;
