-- DISHA MIS Phase 8: client review changes (18.11.2026)
-- Run this whole file ONCE in the Supabase SQL Editor, BEFORE uploading the
-- Phase 8 code. Safe to run more than once. Nothing is deleted.

-- 1. A report may cover several districts. `district` stays the first one.
ALTER TABLE reports ADD COLUMN IF NOT EXISTS districts TEXT[] DEFAULT '{}';
UPDATE reports SET districts = ARRAY[district]
 WHERE (districts IS NULL OR districts = '{}') AND COALESCE(district, '') <> '';
CREATE INDEX IF NOT EXISTS reports_districts_idx ON reports USING GIN (districts);

-- 2. Report periods follow the calendar year (January–December).
--    year_basis = 'calendar': `fy` holds the calendar year.
--    Empty year_basis: an older report that keeps its April–March year.
ALTER TABLE reports ADD COLUMN IF NOT EXISTS year_basis TEXT;

-- Daily reports: the year of the activity date
UPDATE reports SET fy = EXTRACT(YEAR FROM activity_date)::int, year_basis = 'calendar'
 WHERE rtype = 'daily' AND activity_date IS NOT NULL AND year_basis IS NULL;

-- Monthly reports: January–March belonged to the financial year that began the April before
UPDATE reports SET fy = CASE WHEN month < 4 THEN fy + 1 ELSE fy END, year_basis = 'calendar'
 WHERE rtype = 'monthly' AND year_basis IS NULL AND fy IS NOT NULL AND month IS NOT NULL;

-- Quarterly reports: financial Q1 (Apr–Jun) is calendar Q2 ... financial Q4 (Jan–Mar) is Q1 of the next year
UPDATE reports
   SET fy = CASE WHEN quarter = 4 THEN fy + 1 ELSE fy END,
       quarter = CASE WHEN quarter = 4 THEN 1 ELSE quarter + 1 END,
       period = (ARRAY['1st Quarter (Jan–Mar)', '2nd Quarter (Apr–Jun)',
                       '3rd Quarter (Jul–Sep)', '4th Quarter (Oct–Dec)'])
                [CASE WHEN quarter = 4 THEN 1 ELSE quarter + 1 END]
                || ' ' || (CASE WHEN quarter = 4 THEN fy + 1 ELSE fy END)::text,
       year_basis = 'calendar'
 WHERE rtype = 'quarterly' AND year_basis IS NULL AND fy IS NOT NULL AND quarter BETWEEN 1 AND 4;

-- Half-yearly and annual reports entered before this change keep their
-- April–March period (it cannot be split into calendar halves); new ones
-- use the calendar year.

-- 3. Saved automatic translations of each report's text
ALTER TABLE reports ADD COLUMN IF NOT EXISTS translations JSONB DEFAULT '{}'::jsonb;

-- 4. Activity type "Conference" is now "Organisational Meeting"
UPDATE reports SET activity = 'Block / District / State Organisational Meeting'
 WHERE activity = 'Block / District / State Conference';

-- 5. DISHA's 63 coded issue tags replace the earlier starting list.
--    Reports keep the tags they already have. The Admin can still add tags
--    or subjects on the Settings page.
INSERT INTO app_settings (key, value, updated_at)
VALUES ('issue_tree', to_jsonb($tags$Identity Card (01)
Fisher Rights (02)
Marine Fishing (03)
Inland Capture Fishing (04)
Inland Culture Fishing (05)
Intensive Aquaculture (06)
Cage Culture (07)
Fishing Ban Period (08)
Fish Drying (09)
Vending (10)
Net Making / Repairing (11)
Boat Making / Repairing (12)
Road (13)
Jetty (14)
Landing Centre Infrastructure (15)
Transport (16)
Market (17)
Fish Drying Platform (18)
Dry Fish Business (19)
Value Added Products (20)
Women Fishworker (21)
Lease of Water Body (22)
Life Insurance (23)
Accident Insurance (24)
House Insurance (25)
Equipment Insurance (26)
Health Insurance (27)
Parametric Insurance (28)
Pension (29)
Widow Pension (30)
Death Benefit (31)
Children Education (32)
Preferential Access (33)
International Conventions / Agreements (34)
Acts, Rules, Notifications Orders (35)
Protected Area (36)
Coastal Water (37)
Estuary (38)
River (39)
Lake (40)
Reservoir (41)
Tanks and Ponds (42)
Cyclone and Inclement Weather (43)
Erosion (44)
Climate Resilience (45)
MFRA & its Violation (46)
CRZ & its Violation (47)
FRA & its Violation (48)
EEZ Fishing Rules (49)
NPOA Consultations (50)
Public Hearing (51)
Credit and Financial Inclusion (52)
Cooperative Societies / Fishermen Co-operatives (53)
Marketing and Cold Chain Infrastructure (54)
Water Pollution and Effluent Discharge (55)
Dredging and Siltation (56)
Navigation and Inland Waterways (57)
Illegal Fishing and Unauthorized Gear (58)
Fish Disease and Health Management (59)
Feed and Seed Quality Control (60)
Relief and Rehabilitation (61)
Skill Development and Capacity Building (62)
Digital Governance and Portals (63)
$tags$::text), NOW())
ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = NOW();

-- Check: one row with three numbers (the last one should be 63)
SELECT
  (SELECT COUNT(*) FROM reports WHERE districts IS NOT NULL AND districts <> '{}') AS reports_with_districts,
  (SELECT COUNT(*) FROM reports WHERE year_basis = 'calendar')                    AS calendar_year_reports,
  (SELECT array_length(regexp_split_to_array(trim(both E'\n ' from value #>> '{}'), E'\n'), 1)
     FROM app_settings WHERE key = 'issue_tree')                                 AS issue_tags;
