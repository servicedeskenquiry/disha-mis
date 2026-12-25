"""
DISHA MIS – master lists and settings.

Everything the client may want to change without touching the app logic
lives here: districts, report types, activity types and their templates,
participant categories and issue tags.

PLACEHOLDERS: ACTIVITY_TYPES (their template fields) are provisional until the
Fisheries Team shares its formats. DEFAULT_ISSUE_TREE is DISHA's coded list
(client review 18.11.2026).
"""

ORG_NAME = "Society for Direct Initiative for Social and Health Action (DISHA)"
ORG_SHORT = "DISHA"
SYSTEM_NAME = "Fisheries Data Management System"
# Official DISHA logo (green leaf). Favicon is a small copy of the same logo.
LOGO_FILE = "img/disha-logo.png"
FAVICON_FILE = "img/favicon.png"

# ─────────────────────────────────────────────
# Welcome page sections (only Fisheries is active for now)
# ─────────────────────────────────────────────
SECTIONS = [
    {"key": "fisheries",   "name": "Small-Scale Fisheries",   "icon": "🐟", "active": True},
    {"key": "waste",       "name": "Waste Management",        "icon": "♻️", "active": False},
    {"key": "child",       "name": "Child Development",       "icon": "🧒", "active": False},
    {"key": "forest",      "name": "Forest Dwellers",         "icon": "🌳", "active": False},
    {"key": "agriculture", "name": "Sustainable Agriculture", "icon": "🌾", "active": False},
]

# ─────────────────────────────────────────────
# Active districts / units (client list, 15 units)
# ─────────────────────────────────────────────
DISTRICTS = [
    "South 24 Parganas",
    "North 24 Parganas",
    "Howrah",
    "Hooghly",
    "Nadia",
    "Purba Medinipur",
    "Purba Medinipur – Vendor",
    "Paschim Medinipur",
    "Jhargram",
    "Murshidabad",
    "Malda",
    "Dakshin Dinajpur",
    "Jalpaiguri",
    "Cooch Behar",
    "Alipurduar",
]
HEAD_OFFICE = "Head Office"
# Regions (client suggestions 24.12.2026, A.4): monthly, quarterly,
# half-yearly and yearly reports can be filed for a whole region. A region
# report is linked to the daily reports of the districts listed here.
REGIONS = {
    "South Bengal": [
        "South 24 Parganas", "North 24 Parganas", "Howrah", "Hooghly", "Nadia",
        "Purba Medinipur", "Purba Medinipur – Vendor", "Paschim Medinipur",
        "Jhargram", "Murshidabad",
    ],
}
REGION_NAMES = list(REGIONS)
# Periodic reports may also be filed for a region or by Head Office
PERIODIC_DISTRICTS = DISTRICTS + REGION_NAMES + [HEAD_OFFICE]

# ─────────────────────────────────────────────
# Report types (same names used everywhere in the system)
# ─────────────────────────────────────────────
REPORT_TYPES = [
    {"key": "daily",      "label": "Daily Activity Report", "short": "Daily",       "icon": "📋"},
    {"key": "monthly",    "label": "Monthly Report",        "short": "Monthly",     "icon": "🗓️"},
    {"key": "quarterly",  "label": "Quarterly Report",      "short": "Quarterly",   "icon": "📊"},
    {"key": "halfyearly", "label": "Half-Yearly Report",    "short": "Half-Yearly", "icon": "📑"},
    {"key": "annual",     "label": "Annual Report",         "short": "Annual",      "icon": "📈"},
]
REPORT_TYPE_KEYS = [t["key"] for t in REPORT_TYPES]
REPORT_TYPE_LABEL = {t["key"]: t["label"] for t in REPORT_TYPES}
REPORT_TYPE_SHORT = {t["key"]: t["short"] for t in REPORT_TYPES}
PERIODIC_TYPES = ["monthly", "quarterly", "halfyearly", "annual"]

# Approval workflow (revised module, section 5)
#   Pending      submitted, waiting for the Approver
#   Query        Approver asked a question; Back Office must respond
#   Rejected     returned with a reason; Back Office can correct and resubmit
#   Resubmitted  corrected after a query or rejection, waiting again
#   Approved     confirmed and locked (only an Admin can change it)
STATUSES = ["Pending", "Query", "Rejected", "Resubmitted", "Approved"]
STATUS_LABEL = {
    "Pending": "Pending",
    "Query": "Query raised",
    "Rejected": "Rejected",
    "Resubmitted": "Resubmitted",
    "Approved": "Approved",
}
REVIEW_STATUSES = ("Pending", "Resubmitted")    # waiting for the Approver
RETURNED_STATUSES = ("Query", "Rejected")       # waiting for Back Office

# ─────────────────────────────────────────────
# Activity types: the 10 categories of the revised module (section 2), plus
# Others, and the format that opens for each. Field types: text, textarea,
# number, date, select (with "options"). The first five keep their earlier
# names so existing reports stay linked. The formats are a first draft for
# the Fisheries Team to review; activity types can change after go-live.
# ─────────────────────────────────────────────
OTHERS = "Others"
CONSOLIDATED = "Consolidated (all activities)"

ACTIVITY_TYPES = [
    {
        "name": "Community Meeting (incl. Women's & Youth)",
        "short": "Community Meeting",
        "fields": [
            {"key": "meeting_type", "label": "Meeting type", "type": "select",
             "options": ["General community meeting", "Women's meeting", "Youth meeting"]},
            {"key": "agenda",    "label": "Agenda",               "type": "textarea"},
            {"key": "decisions", "label": "Key decisions taken",  "type": "textarea"},
            {"key": "followup",  "label": "Follow-up responsibility", "type": "text"},
        ],
    },
    {
        # Client review 18.11.2026: "Conference" renamed "Organisational Meeting"
        "name": "Block / District / State Organisational Meeting",
        "short": "Organisational Meeting",
        "fields": [
            {"key": "level",       "label": "Meeting level", "type": "select",
             "options": ["Block", "District", "State"]},
            {"key": "theme",       "label": "Theme / title",            "type": "text"},
            {"key": "guests",      "label": "Chief guests / speakers",  "type": "text"},
            {"key": "resolutions", "label": "Resolutions adopted",      "type": "textarea"},
        ],
    },
    {
        "name": "Training Programme",
        "short": "Training",
        "fields": [
            {"key": "topic",     "label": "Training topic",       "type": "text"},
            {"key": "days",      "label": "Duration (days)",      "type": "number"},
            {"key": "resource",  "label": "Resource person(s)",   "type": "text"},
        ],
    },
    {
        "name": "Campaign & Awareness",
        "short": "Campaign",
        "fields": [
            {"key": "theme",     "label": "Campaign theme",       "type": "text"},
            {"key": "mode",      "label": "Mode (rally, street play, leaflets…)", "type": "text"},
            {"key": "reach",     "label": "People reached (approx.)", "type": "number"},
        ],
    },
    {
        "name": "Deputation & Meeting with Govt. Officials",
        "short": "Deputation",
        "fields": [
            {"key": "officials", "label": "Officials / office met", "type": "text"},
            {"key": "demands",   "label": "Demands / issues raised", "type": "textarea"},
            {"key": "response",  "label": "Response / commitment received", "type": "textarea"},
        ],
    },
    {
        "name": "Letter to Authorities (incl. RTI)",
        "short": "Letter / RTI",
        "fields": [
            {"key": "letter_type", "label": "Type", "type": "select",
             "options": ["Letter / memorandum", "RTI application", "RTI appeal"]},
            {"key": "addressed_to", "label": "Addressed to (officer / office)", "type": "text"},
            {"key": "subject",      "label": "Subject",                        "type": "text"},
            {"key": "ref_no",       "label": "Reference / memo number",        "type": "text"},
            {"key": "reply",        "label": "Reply status", "type": "select",
             "options": ["Awaiting reply", "Reply received", "No reply after deadline"]},
            {"key": "reply_note",   "label": "Reply received (summary)",       "type": "textarea"},
        ],
    },
    {
        "name": "Policy Intervention Document",
        "short": "Policy Document",
        "fields": [
            {"key": "title",        "label": "Document title",                 "type": "text"},
            {"key": "submitted_to", "label": "Submitted to",                   "type": "text"},
            {"key": "key_points",   "label": "Key demands / recommendations",  "type": "textarea"},
        ],
    },
    {
        "name": "Research & Investigation (Survey / Field Visit)",
        "short": "Research",
        "fields": [
            {"key": "visit_type", "label": "Type of study / visit", "type": "select",
             "options": ["Survey", "Study", "Landing centre visit", "Fish farming visit",
                         "Fish drying yard visit", "Processing unit visit", "Fish market visit",
                         "Other field visit"]},
            {"key": "area",      "label": "Area covered",         "type": "text"},
            {"key": "sample",    "label": "Households / units surveyed", "type": "number"},
            {"key": "findings",  "label": "Key findings",         "type": "textarea"},
        ],
    },
    {
        "name": "Legal Clinic & Counselling",
        "short": "Legal Clinic",
        "fields": [
            {"key": "lawyer",     "label": "Lawyer / counsellor",          "type": "text"},
            {"key": "cases",      "label": "Number of cases heard",        "type": "number"},
            {"key": "case_types", "label": "Nature of cases",              "type": "textarea"},
            {"key": "referrals",  "label": "Referrals / next steps",       "type": "textarea"},
        ],
    },
    {
        "name": "Exposure Visit",
        "short": "Exposure Visit",
        "fields": [
            {"key": "place",    "label": "Place visited",               "type": "text"},
            {"key": "host",     "label": "Host organisation",           "type": "text"},
            {"key": "learning", "label": "Key learnings",               "type": "textarea"},
        ],
    },
    {
        "name": OTHERS,
        "short": "Others",
        "fields": [
            {"key": "specify",   "label": "Specify activity",     "type": "text"},
        ],
    },
]
ACTIVITY_NAMES = [a["name"] for a in ACTIVITY_TYPES]
# Old activity names that reports may still carry → current name
RENAMED_ACTIVITIES = {
    "Block / District / State Conference": "Block / District / State Organisational Meeting",
}
ACTIVITY_SHORT = {a["name"]: a["short"] for a in ACTIVITY_TYPES}
ACTIVITY_SHORT[CONSOLIDATED] = "Consolidated"
ACTIVITY_FIELDS = {a["name"]: a["fields"] for a in ACTIVITY_TYPES}
ACTIVITY_FIELDS[CONSOLIDATED] = [
    {"key": "highlights", "label": "Highlights of the period", "type": "textarea"},
    {"key": "challenges", "label": "Challenges",               "type": "textarea"},
    {"key": "plan",       "label": "Plan for next period",     "type": "textarea"},
]

# ─────────────────────────────────────────────
# Participant sub-categories (user ticks the ones that apply)
# ─────────────────────────────────────────────
PARTICIPANT_CATEGORIES = [
    {"key": "women",        "label": "Women"},
    {"key": "men",          "label": "Men"},
    {"key": "fisher",       "label": "Fisher"},
    {"key": "fish_workers", "label": "Fish Workers"},
    {"key": "fish_vendors", "label": "Fish Vendor"},
    {"key": "fish_farmers", "label": "Fish Farmers"},
    {"key": "leaders",      "label": "Leaders"},
    {"key": "organisers",   "label": "Organisers"},
    {"key": "experts",      "label": "Experts"},
    # Client suggestions 24.12.2026: "Others" became "Other Fish Workers";
    # any occupation not listed above goes here. The key stays "others" so
    # older reports keep their numbers.
    {"key": "others",       "label": "Other Fish Workers"},
]
PARTICIPANT_LABEL = {c["key"]: c["label"] for c in PARTICIPANT_CATEGORIES}

# ─────────────────────────────────────────────
# Issue › Subject › Sub-subject tags (revised module, section 4).
# The Admin edits this list on the Settings page; this is only the starting
# list. Client review 18.11.2026: DISHA's 63 issue tags, each with its own
# code in brackets. More can be added on the Settings page; subjects can be
# added under any tag ("- " before a subject, "-- " before a sub-subject).
# ─────────────────────────────────────────────
DEFAULT_ISSUE_TREE = """\
Identity Card (01)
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
"""

# Top-level issues of the starting list (demo data, first start)
ISSUE_TAGS = [l.strip() for l in DEFAULT_ISSUE_TREE.splitlines()
              if l.strip() and not l.strip().startswith("-")]

# Where the information came from (revised module, section 3)
SOURCE_CHANNELS = ["WhatsApp", "Email", "Word document", "PDF", "Phone call",
                   "Field visit / in person", "Other"]

# ─────────────────────────────────────────────
# Periods. Client review 18.11.2026: every report period follows the
# calendar year (January–December): Q1 = Jan–Mar, H1 = Jan–Jun, the annual
# report covers January–December. Reports entered before this change keep
# their April–March period (column year_basis is empty for them).
# ─────────────────────────────────────────────
MONTHS = ["January", "February", "March", "April", "May", "June", "July",
          "August", "September", "October", "November", "December"]
MONTHS_SHORT = [m[:3] for m in MONTHS]
QUARTERS = ["1st Quarter (Jan–Mar)", "2nd Quarter (Apr–Jun)",
            "3rd Quarter (Jul–Sep)", "4th Quarter (Oct–Dec)"]
HALVES = ["1st Half (Jan–Jun)", "2nd Half (Jul–Dec)"]
CALENDAR = "calendar"     # reports.year_basis for calendar-year periods
# Older reports (April–March financial year)
FY_MONTHS = [4, 5, 6, 7, 8, 9, 10, 11, 12, 1, 2, 3]
FY_QUARTERS = ["1st Quarter (Apr–Jun)", "2nd Quarter (Jul–Sep)",
               "3rd Quarter (Oct–Dec)", "4th Quarter (Jan–Mar)"]
FY_HALVES = ["1st Half (Apr–Sep)", "2nd Half (Oct–Mar)"]

# ─────────────────────────────────────────────
# Attachments
# ─────────────────────────────────────────────
ATTACHMENT_CATEGORIES = [
    {"key": "minutes",    "label": "A. Meeting Resolution / Meeting Minutes"},
    {"key": "supporting", "label": "B. Supporting Documents / Media"},
]
MAX_ATTACHMENTS = 10
MAX_FILE_MB = 25
ALLOWED_EXTENSIONS = {
    "jpg", "jpeg", "png", "gif", "webp", "heic",
    "mp4", "mov", "avi", "mkv", "3gp", "webm",
    "pdf", "doc", "docx", "xls", "xlsx", "ppt", "pptx", "txt", "csv",
}

# ─────────────────────────────────────────────
# Roles
# ─────────────────────────────────────────────
SUPER_ADMIN = "Super Admin"
ADMIN = "Admin"
APPROVER = "Approver"
BACK_OFFICE = "Back Office"
ROLES = [SUPER_ADMIN, ADMIN, APPROVER, BACK_OFFICE]
# Roles with Admin powers. A Super Admin can do everything an Admin can, and
# only a Super Admin can create, change or remove another Super Admin. No
# Admin or Approver can change a Super Admin's account or work.
ADMIN_ROLES = (SUPER_ADMIN, ADMIN)
ROLE_HELP = {
    SUPER_ADMIN: "Controls the whole platform, including other Admins and Super Admins. "
                 "Nobody else can change a Super Admin's account or work.",
    ADMIN: "Full control: all reports, approvals, users, settings, backups (but not Super Admins).",
    APPROVER: "Reviews and corrects reports of their districts: approve, raise query, reject, edit.",
    BACK_OFFICE: "Enters and tags reports, answers queries. Sees own entries.",
}

# Names of report fields, for the edit history ("Changed: …")
FIELD_LABELS = {
    "district": "District / Region", "districts": "Districts / Regions", "block": "Block", "gp": "Gram Panchayat", "village": "Village",
    "source_channel": "Source", "activity": "Activity type", "period": "Date / period",
    "location": "Venue", "participants": "Participants", "tag_paths": "Issue tags",
    "details": "Activity format", "description": "Description", "remarks": "Remarks",
    "submitted_by": "Submitted by", "attachments": "Attachments",
    "archive_refs": "Archive files",
}

# Defaults for Admin › Settings (stored in the app_settings table)
DEFAULT_SETTINGS = {
    "guest_enabled": True,          # show "Continue as Guest" on the login page
    "guest_districts": [],          # empty = all districts
    "guest_report_types": [],       # empty = all report types
    "guest_can_comment": True,
    "guest_see_attachments": True,
    "backoffice_can_download": True,  # own reports only
    "backoffice_see_all": False,      # read-only view of every report
    "issue_tree": DEFAULT_ISSUE_TREE,
}

# ─────────────────────────────────────────────
# Case Studies, Govt. Schemes and News & Media (Phase 6)
# Every logged-in user can add an entry; it is published at once. `status`
# is stored on every entry so an approval step can be added later.
# Common fields on every entry: title, date, district, issue tags and up to
# MAX_ATTACHMENTS files. The fields below are each section's own.
# Field types as for activity formats: text, textarea, number, date, url,
# select (with "options"). "required": True makes a field compulsory.
# ─────────────────────────────────────────────
LIBRARY_KINDS = {
    "case_study": {
        "label": "Case Studies", "singular": "Case Study", "icon": "📌",
        "title_label": "Title of the case study", "date_label": "Date",
        "date_required": True,
        "intro": "Stories of change from the field: the problem, what was done and the result.",
        "fields": [
            {"key": "block",        "label": "Block",                               "type": "text"},
            {"key": "village",      "label": "Village",                             "type": "text"},
            {"key": "people",       "label": "Person / group / community involved", "type": "text"},
            {"key": "background",   "label": "Background / problem",                "type": "textarea", "required": True},
            {"key": "intervention", "label": "What was done (intervention)",        "type": "textarea", "required": True},
            {"key": "outcome",      "label": "Outcome / impact",                    "type": "textarea", "required": True},
            {"key": "quote",        "label": "Quote / testimony",                   "type": "textarea"},
            {"key": "next_steps",   "label": "Follow-up / next steps",              "type": "textarea"},
            {"key": "report_refs",  "label": "Related report numbers (e.g. 12, 45)", "type": "text"},
        ],
    },
    "scheme": {
        "label": "Govt. Schemes", "singular": "Govt. Scheme", "icon": "🏛️",
        "title_label": "Scheme name", "date_label": "Launch / notification date",
        "date_required": False,
        "intro": "Government schemes for fishers and fish workers: who is eligible, the benefits and how to apply.",
        "fields": [
            {"key": "department",   "label": "Department / ministry",  "type": "text", "required": True},
            {"key": "level",        "label": "Level", "type": "select", "required": True,
             "options": ["Central", "State", "District", "Other"]},
            {"key": "scheme_status", "label": "Scheme status", "type": "select",
             "options": ["Active", "Closed", "Announced / upcoming"]},
            {"key": "eligibility",  "label": "Who is eligible",          "type": "textarea", "required": True},
            {"key": "benefits",     "label": "Benefits",                 "type": "textarea", "required": True},
            {"key": "how_to_apply", "label": "How to apply",             "type": "textarea"},
            {"key": "documents",    "label": "Documents required",       "type": "textarea"},
            {"key": "last_date",    "label": "Last date to apply",       "type": "date"},
            {"key": "link",         "label": "Official link",            "type": "url"},
            {"key": "disha_role",   "label": "DISHA's role / notes",     "type": "textarea"},
        ],
    },
    "news": {
        "label": "News Items", "singular": "News Item", "icon": "📰",
        "title_label": "Headline / title", "date_label": "Date of publication / broadcast",
        "date_required": True,
        "intro": "Newspaper, TV, online and radio coverage, with the clipping or video attached.",
        "fields": [
            {"key": "media_house",  "label": "Media house name", "type": "text", "required": True},
            {"key": "media_type",   "label": "Media type", "type": "select", "required": True,
             "options": ["Newspaper / print", "TV", "Online / web", "Radio", "Social media", "Other"]},
            {"key": "language",     "label": "Language", "type": "select",
             "options": ["Bengali", "English", "Hindi", "Other"]},
            {"key": "link",         "label": "Link (if online)", "type": "url"},
            {"key": "summary",      "label": "Summary",          "type": "textarea"},
        ],
    },
}
# ─────────────────────────────────────────────
# Outcome reporting (client suggestions 24.12.2026, part B)
# Submit Report records OUTPUTS: activities, events, meetings, training and
# direct deliverables. An OUTCOME records the change that resulted: benefits
# received, entitlements, NFDP cards, policy changes. Outcomes are kept as
# entries of their own (same storage as Case Studies) and can name the
# activity reports (outputs) that led to them.
# ─────────────────────────────────────────────
OUTCOME_AREAS = [
    {"name": "Benefits and Entitlements",
     "help": "Benefits received by fishers and fish workers through government welfare schemes and other institutions."},
    {"name": "NFDP Card",
     "help": "Registration, facilitation and access to benefits through the National Fisheries Digital Platform."},
    {"name": "Government Schemes",
     "help": "Benefits received through central and state government schemes."},
    {"name": "Policy Changes and Advocacy Outcomes",
     "help": "Changes in government policies, administrative decisions, recognition of rights and better access to welfare entitlements."},
    {"name": "Other Institutional Support",
     "help": "Benefits and assistance received through NGOs, CSR initiatives and other non-government organisations."},
    {"name": "Other Outcome",
     "help": "Any other change, benefit, improvement or achievement."},
]
OUTCOME_AREA_NAMES = [a["name"] for a in OUTCOME_AREAS]
OUTCOME_AREA_HELP = {a["name"]: a["help"] for a in OUTCOME_AREAS}
# Number fields summed on the Outcome Reporting page
OUTCOME_NUMBERS = ["people_benefited", "women_benefited", "value"]
LIBRARY_KINDS["outcome"] = {
    "label": "Outcome Reporting", "singular": "Outcome", "icon": "🎯",
    "section": "outcomes",
    "title_label": "Outcome (short title)", "date_label": "Date achieved",
    "date_required": True,
    "intro": "Changes, benefits, improvements and achievements that resulted from our activities "
             "(the outputs are recorded in Submit Report).",
    "fields": [
        {"key": "area",     "label": "Outcome area", "type": "select", "required": True,
         "options": OUTCOME_AREA_NAMES},
        {"key": "nature",   "label": "Type of outcome", "type": "select", "required": True,
         "options": ["Quantitative", "Qualitative", "Quantitative and qualitative"]},
        {"key": "scheme",   "label": "Scheme / policy / institution",          "type": "text"},
        {"key": "block",    "label": "Block",                                  "type": "text"},
        {"key": "village",  "label": "Village(s)",                             "type": "text"},
        {"key": "people_benefited", "label": "Number of fishers / fish workers benefited", "type": "number"},
        {"key": "women_benefited",  "label": "of whom women",                  "type": "number"},
        {"key": "value",    "label": "Amount / estimated value (₹)",            "type": "number"},
        {"key": "change",   "label": "What changed (benefit, improvement or achievement)",
         "type": "textarea", "required": True},
        {"key": "how",      "label": "How it was achieved (activities and interventions that led to it)",
         "type": "textarea"},
        {"key": "evidence", "label": "Evidence / verification",                "type": "textarea"},
        {"key": "report_refs", "label": "Related activity report numbers (outputs), e.g. 12, 45",
         "type": "text"},
    ],
}
LIBRARY_KEYS = list(LIBRARY_KINDS)
# Knowledge & Media menu: every section except Outcome Reporting
KNOWLEDGE_KINDS = [k for k, v in LIBRARY_KINDS.items() if v.get("section") != "outcomes"]

# ─────────────────────────────────────────────
# Beneficiary & Welfare Support (client suggestions 24.12.2026, part C)
# One profile per person (unique ID), and a separate record for every
# benefit received or application made, so one person can have many.
# ─────────────────────────────────────────────
BENEFICIARY_PREFIX = "DB-"          # unique ID shown as DB-00012
GENDERS = ["Female", "Male", "Other"]
OCCUPATIONS = ["Fisher", "Fish Worker", "Fish Vendor", "Fish Farmer", "Other Fish Workers"]
COLLECTIVES = ["FPG", "Cooperative", "DMF", "UMF", "SHG", "Other collective"]
BENEFIT_SECTORS = ["Government", "Non-Government", "CSR", "Other"]
BENEFIT_LEVELS = ["Central Government", "State Government", "Other institutional support"]
BENEFIT_CATEGORIES = [
    "Benefits and Entitlements", "NFDP Card", "Government Schemes",
    "Other Institutional Support", "Other",
]
BENEFIT_NATURES = [
    "Financial", "Material", "Equipment", "Insurance", "Pension", "Training",
    "Livelihood Support", "Registration / card", "Other",
]
BENEFIT_STATUSES = [
    "Applied / Pending", "Approved but not received", "Partially received",
    "Fully received", "Rejected", "Not applied / Eligible",
]
# Statuses that count as "benefit received"
RECEIVED_STATUSES = ("Partially received", "Fully received")
BENEFIT_DOC_TYPES = [
    {"key": "application", "label": "Supporting documents / application copy"},
    {"key": "sanction",    "label": "Approval or sanction letter"},
    {"key": "receipt",     "label": "Beneficiary list / receipt"},
    {"key": "photo",       "label": "Photographs / other evidence"},
]
VERIFICATION_STATUSES = ["Not yet verified", "Verified in the field", "Could not be verified"]
# News & Media clippings: PDF, photos and videos
LIBRARY_EXTENSIONS = ALLOWED_EXTENSIONS

# Media section: report attachments shown as photos and videos
IMAGE_EXTENSIONS = {"jpg", "jpeg", "png", "gif", "webp", "heic"}
VIDEO_EXTENSIONS = {"mp4", "mov", "avi", "mkv", "3gp", "webm"}
