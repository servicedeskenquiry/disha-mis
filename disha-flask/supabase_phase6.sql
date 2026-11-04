-- DISHA MIS Phase 6: Super Admin, Case Studies, Govt. Schemes, News & Media
-- Run this whole file ONCE in the Supabase SQL Editor, BEFORE uploading the
-- Phase 6 code. The current site keeps working after it runs.
-- Safe to run more than once. It does not change or delete any report or user.

-- 1. Roles ───────────────────────────────────────────────────────────
-- "Super Admin" becomes a role of its own (it was already allowed).
ALTER TABLE app_users DROP CONSTRAINT IF EXISTS app_users_role_check;
ALTER TABLE app_users ADD CONSTRAINT app_users_role_check
    CHECK (role IN ('Super Admin','Admin','Approver','Back Office'));

-- 2. Case Studies, Govt. Schemes, News & Media ───────────────────────
CREATE TABLE IF NOT EXISTS library_items (
    id               BIGSERIAL PRIMARY KEY,
    kind             TEXT NOT NULL CHECK (kind IN ('case_study','scheme','news')),
    title            TEXT NOT NULL,
    item_date        DATE,
    district         TEXT,
    tag_paths        TEXT[] DEFAULT '{}',          -- 'Issue › Subject › Sub-subject'
    data             JSONB DEFAULT '{}'::jsonb,    -- the section's own fields
    attachments      JSONB DEFAULT '[]'::jsonb,    -- files in Backblaze B2
    status           TEXT DEFAULT 'Published',     -- for an approval step later
    created_by       TEXT,
    created_by_name  TEXT,
    created_at       TIMESTAMPTZ DEFAULT NOW(),
    updated_at       TIMESTAMPTZ,
    history          JSONB DEFAULT '[]'::jsonb
);
CREATE INDEX IF NOT EXISTS library_items_kind_idx ON library_items (kind, item_date DESC);
ALTER TABLE library_items ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON library_items FROM anon, authenticated;
REVOKE ALL ON SEQUENCE library_items_id_seq FROM anon, authenticated;

-- 3. Restore function: now also restores the new table ──────────────
-- Backups made before Phase 6 have no library_items; the current entries
-- are then kept.
CREATE OR REPLACE FUNCTION disha_restore(payload jsonb) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
DECLARE
    n_reports  integer;
    n_users    integer;
    n_settings integer := 0;
    n_library  integer := 0;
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

    -- New reports continue numbering after the highest restored id
    PERFORM setval(pg_get_serial_sequence('reports', 'id'),
                   COALESCE((SELECT max(id) FROM reports), 0) + 1, false);

    RETURN jsonb_build_object('reports', n_reports, 'app_users', n_users,
                              'app_settings', n_settings, 'library_items', n_library);
END;
$$;
REVOKE ALL ON FUNCTION disha_restore(jsonb) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION disha_restore(jsonb) TO service_role;

-- 4. Your first Super Admin ─────────────────────────────────────────
-- If no Super Admin exists yet, you can also do this inside the app:
-- log in as an Admin, open User Management and press "Make Super Admin".
-- Or remove the two dashes in front of the next line, put your own
-- username between the quotes and run just that line:
-- UPDATE app_users SET role = 'Super Admin' WHERE username = 'your_username';
