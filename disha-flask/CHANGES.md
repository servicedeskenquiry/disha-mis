# Phase 11: client "Suggestions for Modification and Further Development" (24.12.2026)

Run `supabase_phase11.sql` in the Supabase SQL Editor **before** uploading this code (safe to run twice; tested on Postgres 16).

| Suggestion | What changed | Where |
|---|---|---|
| A.1 Fisher / fish worker categories | Participant Information: new **Fish Vendor**; **Others** is now **Other Fish Workers** (hint: anyone not listed goes there). Same list in report page and downloads; older reports keep their numbers (key `others`) | `config.PARTICIPANT_CATEGORIES`, `submit.html` |
| A.2 "Submitted by" compulsory | Field marked * and required; the server refuses a blank one ("Please enter who is submitting the report"). Still pre-filled with the user's name | `submit.html`, `parse_report_form` |
| A.3 Meeting resolution label | "Resolutions, minutes (PDF, DOC, photos) · 25 MB" removed from box A | `submit.html` |
| A.4 (i) "District" → "District / Region" | Submit form and report page | `submit.html`, `report_detail.html`, `FIELD_LABELS` |
| A.4 (ii) South Bengal | New region **South Bengal** for monthly, quarterly, half-yearly and annual reports (like Head Office). Shown in every district filter, Approver district list and charts. A South Bengal report is linked to the daily reports of its districts (`config.REGIONS`: South 24 Pgs, North 24 Pgs, Howrah, Hooghly, Nadia, Purba Medinipur (+ Vendor), Paschim Medinipur, Jhargram, Murshidabad) | `config.REGIONS`, `analytics._covers` |
| B.1 Output vs Outcome | Menu: "Outputs (Activity Reports)" and a new **Outcomes** section. Submit Report says it records outputs. New **Outcome Reporting** page: outcome area, quantitative / qualitative, scheme / policy / institution, people benefited (of whom women), amount / value, what changed, how it was achieved, evidence, related report numbers (outputs). Totals by area; filter by area; Excel / PDF download. Each report page shows its outcomes and a "Record an outcome" button | `LIBRARY_KINDS["outcome"]` (stored in `library_items`, kind `outcome`), `library.html`, `report_detail.html` |
| B.2 Outcome areas | Benefits and Entitlements, NFDP Card, Government Schemes, Policy Changes and Advocacy Outcomes, Other Institutional Support (+ Other Outcome) | `config.OUTCOME_AREAS` |
| C. Beneficiary & Welfare Support | New module (logged-in staff only, never guests): profile with unique ID (DB-00012), registration no., name, age, gender, phone, District / Block / GP / Village, occupation, collectives (FPG, Cooperative, DMF, UMF, SHG, other). Separate benefit records per person: department / institution, scheme, Govt / Non-Govt / CSR / Other, Central / State / Other, category, nature, amount, quantity, dates applied / received, the six statuses, four document types, field verification. Duplicate guard: same registration no. is refused; same name + village or same phone asks for confirmation. Lists: beneficiaries, benefit records, coverage (scheme-, institution-, sector-, category-, nature-, status-, district-, occupation-, gender-wise) and people with 2+ benefits. Excel (all sheets) and PDF for the filtered list or one person. Anyone may add; creator / Approver / Admin edit; only Admin deletes a person | tables `beneficiaries`, `benefits`; routes `/beneficiaries…`, `/benefits…`; `table_export.py` |
| | Backup & Restore and Start fresh include the two new tables | `store.BACKUP_TABLES`, `disha_restore` |
| | Excel / PDF downloads also on Case Studies, Govt. Schemes and News Items | `/library/<kind>/download/<fmt>` |
| | Bengali and Hindi for everything new (native speaker review advised) | `i18n_bn.js`, `i18n_hi.js` |

# Phase 10: User's Guide inside the MIS (11.12.2026)

No SQL. Includes Phase 9 (News Items / Gallery labels).

- New page **User's Guide** (`/guide`, left menu under **Help**, for everyone who is logged in or browsing as guest). Shows the 37-page guide as a page-turning flipbook (Contents, Zoom, full screen, page strip) with **Download PDF** and **Open in new tab**.
- Files live in `static/guide/`: `flipbook.html`, `pages/p01.jpg`–`p37.jpg`, `DISHA-MIS-User-Guide.pdf`. No outside link is needed. If the guide changes, replace these files.
- Flipbook buttons follow the chosen language (English / বাংলা / हिन्दी); new labels added to `i18n_bn.js` and `i18n_hi.js`.
- **10.1 (11.12.2026):** Issuu-style zoom: − / + buttons, slider and percentage (100–400%), mouse wheel, pinch on phones, double-click, drag to move; sharper 1700 px page images; bigger book (page arrows at the sides, thumbnail strip now behind a **Pages** button, `thumbs.jpg`); only nearby pages are loaded.
- **10.2 (11.12.2026):** sharp zoom: the book is now drawn at its real zoomed size instead of being stretched, and extra-sharp 3400 px pages (`static/guide/hd/`, about 24 MB) load only when a zoomed page needs them (e.g. above about 180% on a normal screen, sooner on high-resolution screens).

# Phase 8: client review "Comments and Suggestions on the MIS" (18.11.2026)

Run `supabase_phase8.sql` in the Supabase SQL Editor **before** uploading this code (and `supabase_phase6.sql` first if Phase 6 was never installed).

| Comment | What changed | Where |
|---|---|---|
| 1. Compact dashboard | Total / Pending / Approved / Rejected / Districts as small one-line tiles; each opens the matching list | `dashboard.html`, `.kpi` in `style.css` |
| 1. Month-wise rejected reports | New page **Rejected Reports** (left menu and dashboard tile): grouped by the month of rejection, with reason, who rejected, and status now. "Still rejected" or "Every rejection (also corrected since)"; filter by district, year, From–To | `/reports/rejected`, `analytics.rejected_by_month` |
| 1. "Conference" → "Organisational Meeting" | Activity type now "Block / District / State Organisational Meeting" (short "Organisational Meeting"); older reports renamed by the SQL and on reading | `config.ACTIVITY_TYPES`, `RENAMED_ACTIVITIES` |
| 2. "Active District" → "District" | Form, report page, downloads, dashboard | templates, `report_doc.py` |
| 2. Several districts on one report | District box with tick boxes. The report counts for each ticked district in filters, charts, tracker, linking, Approver and guest district limits, duplicate check and downloads. `district` keeps the first one | column `districts`, `analytics.districts_of` |
| 2. Calendar year | Monthly, quarterly (Q1 = Jan–Mar), half-yearly (H1 = Jan–Jun) and annual (Jan–Dec) periods. The SQL moves older daily, monthly and quarterly reports to the calendar year exactly; older half-yearly and annual reports keep their April–March period (column `year_basis` empty) and show a note when edited | `period_from_form`, `analytics.period_range` |
| 2. Coded issue tags | DISHA's 63 tags, e.g. "Identity Card (01)", replace the starting list (3 typos corrected: Fishing, Children, River). Admin can still add tags and subjects on Settings | `config.DEFAULT_ISSUE_TREE`, SQL step 5 |
| 3. Report text follows the system language | Venue, description, remarks, activity-format text and comments are translated automatically into the chosen language, with "Show original". Each report is translated once per language and saved (column `translations`); edited reports are translated again. Needs `GOOGLE_TRANSLATE_API_KEY` (or `AZURE_TRANSLATOR_KEY` + `AZURE_TRANSLATOR_REGION`) in Render; without it, nothing changes | `translate.py`, `/api/reports/<id>/translate` |
| 4. Custom time period | From / To dates plus quick choices (this month, last 3 / 6 months, this / last year, last 2 years) on the Dashboard, All Reports, Reports dashboard, Approval Queue, Export, Issue pages and Rejected Reports; downloads follow them. A report counts when its date or period falls at least partly inside the range | `_period.html`, `analytics.in_range` |
| 4. (audit 19.11.2026) | From / To also on Issue Tracking (with Year and District) and on Case Studies / Govt. Schemes / News & Media; quick choices "This / Last quarter" and "This / Last half-year" | `issues.html`, `library.html`, `_period.html` |
| | Bengali and Hindi text for everything new, including the 63 tags (needs a native speaker's review) | `i18n_bn.js`, `i18n_hi.js` |

# Phase 6: Super Admin, approver editing, calendar year, full reports, new sections (02.11.2026)

Run `supabase_phase6.sql` in the Supabase SQL Editor **before** uploading this code.

| Item | Where |
|---|---|
| **Super Admin** role. Can do everything; only a Super Admin can create, promote, demote or change a Super Admin, restore a backup, or edit / review / unlock / hide a report or entry a Super Admin made. Accounts that already had the role "Super Admin" in Supabase become Super Admins. If none exists, an Admin can appoint the first one once in User Management. There is always at least one active Super Admin (once one exists) and one active Admin-level account | `config.SUPER_ADMIN`, `is_protected`, `/users` |
| **Approver can edit** every report of their districts, in any status (approved reports stay approved). Every edit is in the History with who, role, when and which fields changed; "Last edited" shown on the report | `can_edit`, `report_detail.html` |
| **Calendar year** (January–December) Year and Month filters on the Dashboard, Reports Dashboard, All Reports, Approval Queue and Export; default all years. Monthly Report Tracker now January–December. Quarterly / half-yearly / annual report periods are unchanged (April–March) | `analytics.report_year`, `month_axis`, `_filters.html` |
| **Full report downloads**: Word, PDF and Excel show the complete designed report (letterhead, all fields, participants, tags, activity format, description, remarks, attachments list, comments, history). One report with attachments → ZIP (report + attachments as separate files); without → plain file. Several reports → ZIP with a summary and a folder per report (attachments up to 300 MB / 75 seconds; the rest listed in READ_ME.txt). Option on Export to leave attachments out. PowerPoint unchanged | `report_doc.py`, `/export/<fmt>` |
| **Case Studies, Govt. Schemes, News & Media**: any logged-in user adds entries, published at once (status kept for an approval step later); creator or Admin edits / deletes; guests can read. Files go to the same Backblaze B2 storage. Included in backups and restore | `config.LIBRARY_KINDS`, `/library/<kind>`, table `library_items` |
| **Media** page: photos and videos already attached to reports (no copies, no extra storage), filter by date range, district, block, tag and type | `/media` |
| Bengali and Hindi text for the new screens (needs a native speaker's review) | `i18n_bn.js`, `i18n_hi.js` |

# Phase 5: Hindi, live updates, final test (revised module, 30.10.2026)

No database change: just upload the code.

| Item | Where |
|---|---|
| Hindi as a third language next to English and Bengali, on every page including login and home; Devanagari font | `static/js/i18n_hi.js`, `main.js` `tr()` |
| "New updates are available. Refresh" notice: each open page checks once a minute (only while the tab is visible) whether any report the user can see was added, edited, reviewed or commented on. Not shown on the report form | `/api/updates`, `store.change_stamp`, `initLiveUpdates` |
| Every report change now stamps `updated_at` (to the microsecond), including comments and guest visibility | `store.update_report` |
| Fixed: on a computer, the Reports dashboard was wider than the screen because of the district × month table | `style.css` (`.main{min-width:0}`) |
| Dashboard activity chart uses short activity names so labels no longer overlap | `dashboard.html` |
| Missing Bengali/Hindi words added (permissions table, short activity names) | `i18n_bn.js`, `i18n_hi.js` |
| Full test: 4 roles × computer and phone × English and Hindi, 108 page visits, no errors | |

# Phase 4: issue tracking and report linking (revised module sections 7, 8 and 11, 30.10.2026)

No database change: just upload the code.

| Item | Where |
|---|---|
| **Issue Tracking** page: every issue with reports, activities, approved, districts, participants, open follow-ups and latest date, plus a chart | `/issues`, `templates/issues.html` |
| One page per issue, subject or sub-subject: monthly chart, status, activity types, districts, open follow-ups, and every report grouped by month; filter by financial year | `/issues/view?path=…`, `analytics.issue_detail` |
| Open follow-ups: letters/RTIs awaiting a reply, and reports with a follow-up or referral noted | `analytics.needs_followup` |
| Daily reports are linked automatically to the monthly, quarterly, half-yearly and annual reports that cover their date and district (Head Office covers all districts). Shown on both reports, with totals by issue and activity type | `analytics.linked_daily`, `containing_periodic`, report page |
| Issue-wise download (Excel, Word, PDF) of everything under an issue or subject | `export_file?subject=…` |
| Guests see the same pages, limited to the reports they are allowed to see | `load_reports` |

# Phase 3: data entry (revised module sections 2–4, 30.10.2026)

Run `supabase_phase3.sql` in the Supabase SQL Editor **before** uploading this code.

| Item | Status | Where |
|---|---|---|
| 10 activity types from the module (+ Others), each with its own format; drop-down fields where the answer is a fixed choice | 🟡 formats are a first draft for the Fisheries Team | `config.ACTIVITY_TYPES` |
| Block, Gram Panchayat and Village on every report; Block required for Daily reports of a district; suggestions from names used before in the district | 🟡 no official Block/GP/Village list yet | submit form |
| Source of the information: WhatsApp, Email, Word, PDF, phone, field visit, other (required) | ✅ | `config.SOURCE_CHANNELS` |
| 3-level Issue › Subject › Sub-subject tags; at least one required; Admin edits the list on the Settings page | 🟡 starting list is provisional | `tags.py`, Admin › Settings |
| Duplicate check: same report type, district, activity and date/period (and village) warns before submitting; can be overridden | ✅ | `/api/check-duplicates`, `find_duplicates` |
| Search also covers Block, GP, Village, source and subjects; exports show the place and the subject paths | ✅ | `analytics.filter_reports`, `exports.py` |
| Older reports keep working: their issue tags become their tag paths | ✅ | `supabase_phase3.sql`, `store._normalise` |

# Phase 2.1: fixes after testing (30.10.2026)

| Item | Where |
|---|---|
| A rejected or queried report can no longer be approved until Back Office resubmits it (Admin can still correct it and tick "resubmit") | `can_review` |
| New setting "Back Office can see all reports" (read only, off by default). Downloads and edits stay limited to own reports | Admin › Settings |
| Faster pages: account re-checked once a minute instead of on every page; submitting no longer reads every report; 2 workers × 4 threads | `refresh_session`, `submit`, `gunicorn.conf.py` |

# Phase 2: roles, approval workflow and guest controls (revised module, 29.10.2026)

Run `supabase_phase2.sql` in the Supabase SQL Editor **before** uploading this code.

| Item | Status | Where |
|---|---|---|
| Four roles: Admin, Approver, Back Office, Guest (old "Super Admin" = Admin) | ✅ | `config.py`, `app.py` permission helpers |
| Approver covers one or several districts (none ticked = all) | ✅ | User Management, `app_users.districts` |
| Back Office sees only their own entries | ✅ | `can_view` |
| Statuses Pending, Query raised, Rejected, Resubmitted, Approved (locked) | ✅ | `config.STATUSES`, `supabase_phase2.sql` |
| Approve / Raise query / Reject (reason required for query and reject) | ✅ | Approval Queue, report page |
| "Returned to Me" list with count badge for Back Office; answer and resubmit | ✅ | `approvals.html`, `/reports/<id>/edit` |
| Edit a report: Back Office until approved, Admin always (correct approved reports, optional resubmit) | ✅ | `/reports/<id>/edit` |
| Admin unlock of an approved report | ✅ | report page |
| History of every step (who, when, which fields changed) | ✅ | `reports.history` |
| Guests: approved reports by default; Admin can switch Guest mode off, limit districts/report types, hide single reports, turn off comments or attachments | ✅ | Admin › Settings, report page |
| Guest comments with optional name | ✅ | report page |
| Admin can switch off Back Office downloads | ✅ | Admin › Settings |
| Permission matrix shown on the Settings page | ✅ | `settings.html` |
| Settings included in backups and restore | ✅ | `store.BACKUP_TABLES`, `disha_restore()` |
| Bengali text for the new screens | 🟡 needs a native speaker's review | `static/js/i18n_bn.js` |

# Phase 1: safe foundations (revised module, 28.10.2026)

| Item | Status | Where |
|---|---|---|
| Server uses the private service_role key; open anon policies removed | ✅ | `store.py`, `supabase_lockdown.sql` |
| Attachments stored in a private Backblaze B2 bucket, opened through 10-minute signed links | ✅ | `b2.py`, `store.save_file`, `/files/...` |
| Copy old Supabase Storage files to B2, then make that bucket private | ✅ | Admin › Backup & Restore |
| Backup now / download backup / restore (with automatic safety backup) | ✅ | `backup.py`, `templates/backup.html` |
| Nightly backup at 02:00 IST, kept 30 days; also keeps Supabase awake | ✅ | `/cron/nightly`, `.github/workflows/nightly-backup.yml` (repo root) |
| Secure session cookies on Render | ✅ | `app.py` |
| `/health` shows file storage and whether the database is locked | ✅ | `app.py` |

# DISHA MIS: client review changes (Preliminary Review Note, 28.09.2026)

Status: ✅ done · 🟡 done with a placeholder or assumption, needs client input

## 1. Welcome / section selection page (new page at `/`)
| # | Request | Status | Where |
|---|---|---|---|
| 1.1 | Full organisation name instead of "DISHA", plus logo | 🟡 Name done. Logo is a **placeholder**: replace `static/img/disha-logo.svg` with the official file | `home.html`, `config.py` |
| 1.2 | Show the 5 sections + welcome note "Welcome to the DISHA MIS System" (no separate heading) | ✅ | `home.html` |
| 1.3 | Small image/icon under each section | ✅ Icons in circles | `home.html` |
| 1.4 | English / বাংলা choice at the top corner | ✅ | `home.html` |
| 1.5 | Only Fisheries active, others "Coming Soon" | ✅ | `config.SECTIONS` |

## 2. Login page
| # | Request | Status |
|---|---|---|
| 2.1 | Fisheries section leads to the Fisheries login | ✅ |
| 2.2 | Welcome message "Welcome to the DISHA Fisheries MIS System" at the top | ✅ |
| 2.3 | "Fisheries NGO Management System" → "Fisheries Data Management System" | ✅ (also in sidebar and exports) |
| 2.4 | Remove "Empowering fishermen communities across West Bengal" | ✅ |
| 2.5 | "Admin / Staff" → "Admin" | ✅ |
| 2.6 | English / বাংলা options | ✅ |

## 3. Primary dashboard
| # | Request | Status |
|---|---|---|
| 3.1 | "Active Offices" → "Active Districts" | ✅ Shows 15, plus how many reported this month |
| 3.1 | Use the 15 real district/unit names everywhere instead of demo names | ✅ `config.DISTRICTS`, used in all dropdowns, charts, filters, demo data |
| 3.2 | Status limited to Approved / Pending (no Rejected/Deleted/Queried) | ✅ Also enforced in the database |
| 3.2 | Comment box for admin observations on a report | ✅ On each report and inline in the Approval Queue, kept as a dated comment thread |
| 3.3 | "By Office" chart with real district names | ✅ Renamed "By District" |
| 3.4 | "Recent Submissions" → "Pending Reports" | ✅ |
| 3.5 | Numbers shown on the charts themselves | ✅ Every chart (also in PowerPoint export) |

## 4. Submit report: five report types
| # | Request | Status |
|---|---|---|
| 4 | Daily Activity, Monthly, Quarterly, Half-Yearly, Annual Report | ✅ |
| 4 | Monthly report correlated with district, Due/Done marking | ✅ "Monthly Report Tracker" grid (district × month, ✓ Done / ! Due) on the Monthly Reports tab |
| 4 | Consistent terminology | ✅ All labels come from `config.REPORT_TYPES` |

## 5. Daily Activity Report form
| # | Request | Status |
|---|---|---|
| 5.1 | "Office/Branch" → "Active District" | ✅ |
| 5.2 | 5 activity types + Others | 🟡 **Provisional list** (Community Meeting, Training, Campaign & Awareness, Deputation, Research & Investigation, Others) until the Fisheries Team shares its formats |
| 5.3 | "Period" → "Date" for daily reports | ✅ |
| 5.4 | Issue-Tag for collation and search | 🟡 Works. **Provisional tag list** until the Fisheries Team shares theirs |
| 5.5 | Participant sub-categories, tick the ones that apply and enter numbers | ✅ Total + Women, Men, Fisher, Fish Workers, Fish Farmers, Leaders, Organisers, Experts, Others. Total auto-fills from Women + Men |

## 6. Periodic reports
| # | Request | Status |
|---|---|---|
| 6.1 | Selecting an Activity Type opens its format/template | 🟡 Works for every report type. Template fields are **placeholders** until the real formats arrive. Periodic reports also have "Consolidated (all activities)" |
| 6.2 | 15 districts + Head Office for periodic reports | ✅ Head Office is hidden for Daily reports |
| 6.3 | Period field: month / quarter / half-year / year | ✅ Indian financial year (Q1 = Apr–Jun) |
| 6.4–6.5 | Issue-Tag on periodic reports | ✅ (same provisional list) |
| 6.6 | Attachments split into A. Meeting Resolution / Minutes and B. Supporting Documents / Media | ✅ |
| 6.6 | Up to 10 attachments | ✅ Checked in the browser and on the server, 25 MB per file, videos allowed |
| 6.6 | Avoid repetition, reference the archive | ✅ "Reference a file already in the archive": re-use a file from an earlier report without uploading it again |

## 7. All Reports
| # | Request | Status |
|---|---|---|
| 7 | Sub-sections: Dashboard, All, Daily, Monthly, Quarterly, Half-Yearly, Annual | ✅ Tabs |
| 7 | Report Submission Overview: reports per month of a year (or per day of a month) by type, as a chart | ✅ |
| 7 | District-wise progress: total, activity breakup, count per activity type, month-wise progress | ✅ Pick a district (or all) and a financial year. Also a district × activity table |
| 7 | Tag-wise filtering everywhere | ✅ Dashboard, All Reports, Reports Dashboard, Approval Queue, Export |
| 7 | Download as DOC/DOCX, Excel, PPT, PDF | ✅ Current filters or a single report |
| 7 | Guest Mode unchanged | ✅ |

## Remaining modules (built together with the above)
- **Approval Queue**: pending reports with comment + Approve (Super Admin only).
- **Analytics**: the All Reports › Dashboard tab.
- **Export**: dedicated page plus download buttons on lists and report pages.
- **User Management**: create users, set role and district, enable or disable them, reset passwords.

## Assumptions to confirm with the client
1. Quarters and half-years follow the financial year (April–March).
2. Only a Super Admin can approve. Back Office can submit, comment and export.
3. A monthly report counts as "Done" as soon as it is submitted, even while it is still Pending approval.
4. "Total Participants" is entered separately because the sub-categories overlap (a woman can also be a fish worker).

## Waiting on the client / Fisheries Team
- Official DISHA logo file
- The 5 activity types and their formats
- The issue-tag list
- Review of the Bengali wording (`static/js/i18n_bn.js`)

## 2026-11-04: Start fresh (demo data reset) + bolder footer
- Backup & Restore page: new Super Admin-only card "Start fresh (remove all test data)".
  Removes all reports (with issues, comments, history), all Case Studies / Govt. Schemes /
  News & Media entries and every account except Super Admins (plus any accounts ticked to keep).
  Settings, guest options and the issue tag list stay. Report numbers restart at 1.
  Saves a "before-reset" backup to B2 first; typed confirmation "DELETE ALL".
  Locked unless the Render environment variable ALLOW_DATA_RESET=true (default off; server refuses too).
  Optional tick box also deletes every uploaded file under attachments/ in B2.
  Uses the existing disha_restore function, so no new SQL is needed.
- Footer credit line is now bold, larger and deep green (white with shadow on the login page).
