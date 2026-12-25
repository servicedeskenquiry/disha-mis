import hashlib
import hmac
import io
import logging
import os
import time
from datetime import date, datetime
from functools import wraps

from dotenv import load_dotenv

load_dotenv()

from flask import (  # noqa: E402
    Flask, abort, flash, g, jsonify, redirect, render_template, request,
    send_file, send_from_directory, session, url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash  # noqa: E402

import analytics as A  # noqa: E402
import b2  # noqa: E402
import backup  # noqa: E402
import config as C  # noqa: E402
import exports  # noqa: E402
import table_export  # noqa: E402
import report_doc  # noqa: E402
import store  # noqa: E402
import tags as T  # noqa: E402
import translate as TR  # noqa: E402
from store import StoreError  # noqa: E402

logging.basicConfig(level=logging.INFO)

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "dev-secret-change-me")
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
                  SESSION_COOKIE_SECURE=bool(os.environ.get("RENDER")))
# 10 attachments × 25 MB plus form fields
app.config["MAX_CONTENT_LENGTH"] = (C.MAX_ATTACHMENTS * C.MAX_FILE_MB + 5) * 1024 * 1024


# ─────────────────────────────────────────────
# Auth helpers and permissions (revised module, section 10; Phase 6)
#
#                       Super Admin / Admin   Approver        Back Office   Guest
#   View reports        all                   own districts   own entries   as Admin allows
#   Enter / tag data    yes                   no              yes           no
#   Edit reports        yes                   own districts   own, until    no
#                                                             approved
#   Approve / query     yes                   yes             no            no
#   Comment             yes                   yes             yes           if allowed
#   Download            yes                   yes             own (option)  no
#   Users, settings,
#   guest access,
#   backup              yes                   no              no            no
# Only a Super Admin can create or change a Super Admin account, restore a
# backup, or edit / review / unlock a report a Super Admin entered.
# Session "mode" is "admin" for every logged-in account and "guest" for guests.
# ─────────────────────────────────────────────
def is_staff():
    return session.get("mode") == "admin"


def is_guest():
    return session.get("mode") == "guest"


def is_logged_in():
    return "mode" in session


def role():
    return session.get("role") if is_staff() else None


def is_admin():
    """Admin powers: an Admin or a Super Admin."""
    return role() in C.ADMIN_ROLES


def is_super_admin():
    return role() == C.SUPER_ADMIN


def can_approve():
    return role() in C.ADMIN_ROLES + (C.APPROVER,)


def can_enter():
    return role() in C.ADMIN_ROLES + (C.BACK_OFFICE,)


def can_manage_users():
    return is_admin()


def can_download():
    if role() in C.ADMIN_ROLES + (C.APPROVER,):
        return True
    return role() == C.BACK_OFFICE and settings().get("backoffice_can_download", True)


def can_comment():
    return is_staff() or (is_guest() and settings().get("guest_can_comment", True))


def settings():
    if "settings" not in g:
        g.settings = store.get_settings()
    return g.settings


def issue_tree():
    """The Admin's Issue › Subject › Sub-subject list."""
    if "issue_tree" not in g:
        g.issue_tree = T.parse(settings().get("issue_tree") or C.DEFAULT_ISSUE_TREE)
    return g.issue_tree


def issue_tags():
    return T.issues(issue_tree())


def super_admin_usernames():
    """Usernames of every Super Admin account (read once per request).
    None when the user list cannot be read: everything a Super Admin might
    own is then treated as protected."""
    if "super_admins" not in g:
        try:
            g.super_admins = {u["username"] for u in store.list_users()
                              if u.get("role") == C.SUPER_ADMIN}
        except StoreError:
            g.super_admins = None
    return g.super_admins


def is_protected(owner_username):
    """True when the account or work belongs to a Super Admin and the current
    user is not a Super Admin: nobody else may change it."""
    if is_super_admin() or not owner_username:
        return False
    supers = super_admin_usernames()
    return supers is None or owner_username in supers


def report_protected(report):
    return is_protected(report.get("created_by"))


def is_own(report):
    """Entered by the logged-in user (older reports only have a display name)."""
    if report.get("created_by"):
        return report["created_by"] == session.get("username")
    return bool(report.get("submitted_by")) and report.get("submitted_by") == session.get("display_name")


def can_view(report):
    if is_admin():
        return True
    if role() == C.APPROVER:
        # A report of several districts: any one of them is enough
        districts = session.get("districts") or []
        return not districts or bool(set(A.districts_of(report)) & set(districts))
    if role() == C.BACK_OFFICE:
        return is_own(report) or settings().get("backoffice_see_all", False)
    if is_guest():
        s = settings()
        return (report.get("status") == "Approved" and not report.get("guest_hidden")
                and (not s["guest_districts"]
                     or bool(set(A.districts_of(report)) & set(s["guest_districts"])))
                and (not s["guest_report_types"] or report.get("rtype") in s["guest_report_types"]))
    return False


def can_edit(report):
    """Admin can correct any report (override). An Approver can edit any
    report of their districts, in any status (Phase 6). Back Office can edit
    its own report until it is approved; after a query or rejection that is
    how it answers and resubmits. A Super Admin's report: Super Admins only."""
    if report_protected(report):
        return False
    if is_admin():
        return True
    if role() == C.APPROVER:
        return can_view(report)
    return (role() == C.BACK_OFFICE and is_own(report)
            and report.get("status") != "Approved")


def can_review(report):
    """Only reports waiting for a decision. After a query or rejection the
    report goes back to Back Office, so nobody can approve it until it is
    resubmitted (Admin can still correct it and tick "resubmit")."""
    return (can_approve() and can_view(report) and report.get("status") in C.REVIEW_STATUSES
            and not report_protected(report))


def login_required(view):
    @wraps(view)
    def wrapped(*a, **kw):
        if not is_logged_in():
            return redirect(url_for("login"))
        return view(*a, **kw)
    return wrapped


def staff_required(view):
    """Logged in with a real account (not guest)."""
    @wraps(view)
    def wrapped(*a, **kw):
        if not is_logged_in():
            return redirect(url_for("login"))
        if is_guest():
            flash("Log in to use this section.", "error")
            return redirect(url_for("dashboard"))
        return view(*a, **kw)
    return wrapped


USER_RECHECK_SECONDS = 60


@app.before_request
def refresh_session():
    """Apply Admin changes at once: a disabled account is logged out, and a
    changed role or district list takes effect on the next page."""
    if request.endpoint in (None, "static", "health", "cron_nightly"):
        return
    if is_guest() and not settings().get("guest_enabled", True):
        session.clear()
        flash("Guest access is switched off. Please log in.", "error")
        return redirect(url_for("login"))
    if not is_staff():
        return
    # Re-read the account at most once a minute: one database call less per page
    if time.time() - session.get("user_checked", 0) < USER_RECHECK_SECONDS:
        return
    try:
        user = store.get_user(session.get("username", ""))
    except StoreError:
        return   # database hiccup: keep the session rather than log everyone out
    if not user or not user.get("active", True):
        session.clear()
        flash("Your account has been disabled or removed. Contact the Admin.", "error")
        return redirect(url_for("login"))
    session.update(role=user["role"], districts=user["districts"],
                   display_name=user.get("full_name") or user["username"],
                   user_checked=time.time())


def all_reports():
    """Every report, read once per request."""
    if "all_reports" not in g:
        g.all_reports = store.all_reports()
    return g.all_reports


def load_reports():
    """All reports the current user is allowed to see."""
    try:
        reports = all_reports()
    except StoreError as e:
        flash(str(e), "error")
        reports = []
    return [r for r in reports if can_view(r)]


def get_visible_report(report_id):
    """The report, or None (with a message) if missing or not visible."""
    try:
        r = store.get_report(report_id)
    except StoreError as e:
        flash(str(e), "error")
        return None
    if not r or not can_view(r):
        flash("Report not found, or you do not have access to it.", "error")
        return None
    return r


@app.context_processor
def inject_globals():
    returned = 0
    if role() == C.BACK_OFFICE and request.endpoint not in (None, "static"):
        try:
            returned = sum(1 for r in all_reports()
                           if is_own(r) and r.get("status") in C.RETURNED_STATUSES)
        except StoreError:
            pass
    return {
        "C": C,
        "T": T,
        "issue_tree": issue_tree(),
        "issue_tags": issue_tags(),
        "role": role(),
        "is_admin": is_admin(),
        "is_super_admin": is_super_admin(),
        "report_protected": report_protected,
        "can_approve": can_approve(),
        "can_enter": can_enter(),
        "can_manage_users": can_manage_users(),
        "can_download": can_download(),
        "can_comment": can_comment(),
        "can_edit": can_edit,
        "is_own": is_own,
        "can_review": can_review,
        "settings": settings(),
        "returned_count": returned,
        "backend": store.BACKEND,
        "insecure_db": store.INSECURE_KEY,
        "fy_label": A.fy_label,
        "today": date.today(),
        "districts_of": A.districts_of,
        "translate_on": TR.ENABLED,
        "money": table_export.money,
        "report_numbers": report_numbers,
    }


@app.template_filter("dt")
def fmt_dt(value, with_time=False):
    if not value:
        return ""
    try:
        d = datetime.fromisoformat(str(value)[:19])
    except ValueError:
        return value
    return d.strftime("%d %b %Y, %H:%M" if with_time else "%d %b %Y")


def file_url(f):
    if f.get("storage") in ("b2", "local") or not f.get("url"):
        return url_for("uploaded_file", path=f.get("path", ""), name=f.get("name"))
    return f["url"]


app.jinja_env.globals["file_url"] = file_url


@app.template_filter("districts")
def fmt_districts(report):
    """Every district of a report, each one translatable (data-t)."""
    from markupsafe import Markup, escape
    return Markup(", ").join(Markup('<span data-t>%s</span>') % escape(d)
                             for d in A.districts_of(report))


# ─────────────────────────────────────────────
# Welcome page and login
# ─────────────────────────────────────────────
@app.route("/")
def home():
    return render_template("home.html")


@app.route("/fisheries")
def fisheries():
    return redirect(url_for("dashboard") if is_logged_in() else url_for("login"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        if request.form.get("action") == "guest":
            if not store.get_settings().get("guest_enabled", True):
                flash("Guest access is switched off.", "error")
                return redirect(url_for("login"))
            session.clear()
            session.update(mode="guest", username="guest", display_name="Guest User",
                           role="View Only")
            return redirect(url_for("dashboard"))

        username = request.form.get("username", "").strip().lower()
        password = request.form.get("password", "")
        try:
            user = store.get_user(username)
        except StoreError as e:
            flash(str(e), "error")
            return render_template("login.html", demo_active=False)
        if user and user.get("active", True) and check_password_hash(user["password_hash"], password):
            session.clear()
            session.update(mode="admin", username=user["username"],
                           display_name=user.get("full_name") or user["username"],
                           role=user["role"], districts=user["districts"])
            return redirect(url_for("dashboard"))
        flash("Invalid username or password.", "error")
    try:
        demo_active = store.demo_logins_active()
    except StoreError:
        demo_active = False
    return render_template("login.html", demo_active=demo_active,
                           guest_enabled=store.get_settings().get("guest_enabled", True))


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("home"))


# ─────────────────────────────────────────────
# Primary dashboard
# ─────────────────────────────────────────────
@app.route("/dashboard")
@login_required
def dashboard():
    tag = request.args.get("tag", "")
    year = request.args.get("year", type=int)     # calendar year; empty = all years
    month = request.args.get("month", type=int)   # 1–12; empty = all months
    month = month if month and 1 <= month <= 12 else None
    period = A.read_filters(request.args)          # custom From–To period
    start, end = A.date_range_of(period)
    all_r = load_reports()
    reports = A.filter_reports(all_r, tag=tag or None, year=year, month=month,
                               date_from=period.get("date_from"), date_to=period.get("date_to"))
    stats = A.dashboard(reports, year=year, start=start, end=end)
    if role() == C.BACK_OFFICE:
        # Back Office: own reports that need an answer first
        pending = [r for r in reports if is_own(r) and r.get("status") in C.RETURNED_STATUSES][:8]
    else:
        pending = [r for r in reports if r.get("status") in C.REVIEW_STATUSES][:8]
    return render_template("dashboard.html", stats=stats, pending=pending, tag=tag,
                           year=year, month=month, years=A.available_years(all_r),
                           date_from=period.get("date_from", ""), date_to=period.get("date_to", ""))


# ─────────────────────────────────────────────
# Submit report
# ─────────────────────────────────────────────
def archive_files(reports):
    """Files already uploaded with earlier reports, for re-use by reference."""
    out = []
    for r in reports:
        for i, f in enumerate(r.get("attachments") or []):
            out.append({"ref": f"{r['id']}|{i}", "report_id": r["id"], "name": f.get("name"),
                        "category": f.get("category"), "district": A.districts_text(r),
                        "period": r.get("period")})
    return out


def period_from_form(rtype, form):
    """Return (period_label, extra_fields, error)."""
    if rtype == "daily":
        d = form.get("activity_date", "")
        try:
            dd = date.fromisoformat(d)
        except ValueError:
            return None, None, "Please enter the date of the activity."
        return dd.strftime("%d %b %Y"), {"activity_date": d, "fy": dd.year,
                                         "month": dd.month, "year_basis": C.CALENDAR}, None
    # Calendar year (January–December): `fy` holds the year
    try:
        year = int(form.get("fy", ""))
    except ValueError:
        return None, None, "Please select the period."
    cal = {"fy": year, "year_basis": C.CALENDAR}
    if rtype == "monthly":
        try:
            m = int(form.get("month", ""))
        except ValueError:
            return None, None, "Please select the month."
        if not 1 <= m <= 12:
            return None, None, "Please select the month."
        return f"{C.MONTHS[m - 1]} {year}", {**cal, "month": m}, None
    if rtype == "quarterly":
        q = int(form.get("quarter") or 0)
        if not 1 <= q <= 4:
            return None, None, "Please select the quarter."
        return f"{C.QUARTERS[q - 1]} {year}", {**cal, "quarter": q}, None
    if rtype == "halfyearly":
        h = int(form.get("half") or 0)
        if h not in (1, 2):
            return None, None, "Please select the half-year."
        return f"{C.HALVES[h - 1]} {year}", {**cal, "half": h}, None
    return f"January–December {year}", cal, None


def parse_report_form(f, files, reports, existing=None):
    """Read the submit/edit form. Returns (report fields, new uploads, errors).

    existing: the report being edited; its attachments can be kept or removed.
    """
    rtype = existing["rtype"] if existing else f.get("rtype", "daily")
    if rtype not in C.REPORT_TYPE_KEYS:
        abort(400)
    allowed_districts = C.DISTRICTS if rtype == "daily" else C.PERIODIC_DISTRICTS
    # One or more districts (client review 18.11.2026), in list order
    ticked = set(f.getlist("districts")) | ({f.get("district")} if f.get("district") else set())
    districts = [d for d in allowed_districts if d in ticked]
    district = districts[0] if districts else ""
    activity = f.get("activity", "")
    errors = []
    if not districts:
        errors.append("Please select the District.")
    if activity not in C.ACTIVITY_FIELDS or (rtype == "daily" and activity == C.CONSOLIDATED):
        errors.append("Please select the Activity Type.")
    period, extra, err = period_from_form(rtype, f)
    if err:
        errors.append(err)
    if not f.get("description", "").strip():
        errors.append("Please write a description.")
    # Client suggestions 24.12.2026, A.2: "Submitted by" is compulsory
    if not " ".join(f.get("submitted_by", "").split()):
        errors.append("Please enter who is submitting the report (Submitted by).")

    # Participants: Total plus ticked sub-categories
    participants = {}
    try:
        total = int(f.get("p_total") or 0)
    except ValueError:
        total = 0
    for key in f.getlist("pcat"):
        if key in C.PARTICIPANT_LABEL:
            try:
                participants[key] = max(0, int(f.get(f"p_{key}") or 0))
            except ValueError:
                pass
    if not total:
        total = participants.get("women", 0) + participants.get("men", 0)
    if total:
        participants["total"] = total

    # Issue › Subject › Sub-subject: ticked paths; `tags` keeps the issues
    tag_paths = T.clean_paths(f.getlist("tagpath"), issue_tree(),
                              keep=(existing or {}).get("tag_paths") or [])
    if not tag_paths:
        errors.append("Please select at least one Issue tag.")
    source = f.get("source_channel", "")
    if source not in C.SOURCE_CHANNELS:
        errors.append("Please select where the information came from (Source).")
    place = {k: " ".join(f.get(k, "").split())[:120] for k in ("block", "gp", "village")}
    if rtype == "daily" and len(districts) == 1 and not place["block"]:
        errors.append("Please enter the Block.")
    details = {fd["key"]: f.get(f"d_{fd['key']}", "").strip()
               for fd in C.ACTIVITY_FIELDS.get(activity, [])
               if f.get(f"d_{fd['key']}", "").strip()
               and (fd["type"] != "select" or f.get(f"d_{fd['key']}") in fd["options"])}

    # Attachments: two categories, max 10 including archive references
    uploads = []
    for cat in C.ATTACHMENT_CATEGORIES:
        for fs in files.getlist(f"files_{cat['key']}"):
            if fs and fs.filename:
                uploads.append((cat["key"], fs))
    kept, refs = [], []
    if existing:
        keep = set(f.getlist("keep_file"))
        kept = [a for i, a in enumerate(existing["attachments"]) if f"a{i}" in keep]
        refs = [a for i, a in enumerate(existing["archive_refs"]) if f"r{i}" in keep]
    by_ref = {a["ref"]: a for a in archive_files(reports)}
    for ref in f.getlist("archive_ref"):
        if ref in by_ref:
            rid, idx = ref.split("|")
            src = next(r for r in reports if str(r["id"]) == rid)["attachments"][int(idx)]
            refs.append({"report_id": int(rid), "name": src.get("name"),
                         "category": src.get("category"), "type": src.get("type"),
                         "url": src.get("url"), "path": src.get("path"),
                         "storage": src.get("storage")})
    if len(kept) + len(uploads) + len(refs) > C.MAX_ATTACHMENTS:
        errors.append(f"A report can have at most {C.MAX_ATTACHMENTS} attachments.")
    for _, fs in uploads:
        ext = fs.filename.rsplit(".", 1)[-1].lower() if "." in fs.filename else ""
        if ext not in C.ALLOWED_EXTENSIONS:
            errors.append(f"File type not allowed: {fs.filename}")

    fields = {
        "rtype": rtype, "district": district, "districts": districts, "activity": activity,
        "period": period, "location": f.get("location", "").strip(),
        "participants": participants, "participants_total": participants.get("total", 0),
        "tags": T.issues_from_paths(tag_paths), "tag_paths": tag_paths,
        "details": details, "source_channel": source, **place,
        "description": f.get("description", "").strip(),
        "remarks": f.get("remarks", "").strip(),
        "submitted_by": " ".join(f.get("submitted_by", "").split())[:120],
        "attachments": kept, "archive_refs": refs,
        "activity_date": None, "month": None, "quarter": None, "half": None,
    }
    fields.update(extra or {})
    return fields, uploads, errors


def save_uploads(uploads):
    """Store new files; returns attachment records. Oversized files are skipped."""
    out = []
    for cat, fs in uploads:
        content = fs.read()
        if len(content) > C.MAX_FILE_MB * 1024 * 1024:
            flash(f"{fs.filename} is larger than {C.MAX_FILE_MB} MB and was skipped.", "error")
            continue
        url, path, storage = store.save_file(fs.filename, content, fs.content_type)
        out.append({"category": cat, "name": fs.filename,
                    "type": fs.content_type or "application/octet-stream",
                    "size": len(content), "url": url, "path": path, "storage": storage})
    return out


def history_entry(action, note="", changes=None):
    e = {"at": store.now_iso(), "by": session.get("display_name"),
         "role": role() or "Guest", "action": action}
    if note:
        e["note"] = note
    if changes:
        e["changes"] = changes
    return e


def comment_entry(text, kind="comment"):
    c = {"by": session.get("display_name") if is_staff() else "Guest",
         "at": store.now_iso(), "text": text}
    if kind != "comment":
        c["kind"] = kind
    if is_staff():
        c["role"] = role()
    else:
        c["guest"] = True
    return c


def place_suggestions():
    """Blocks, GPs and villages typed before, per district, for the form's
    suggestion lists. Uses every report so that spellings stay consistent."""
    out = {}
    for r in all_reports():
        for dist in A.districts_of(r) or [""]:
            d = out.setdefault(dist, {"block": set(), "gp": set(), "village": set()})
            for k in ("block", "gp", "village"):
                if r.get(k):
                    d[k].add(r[k])
    return {d: {k: sorted(v, key=str.lower) for k, v in lv.items()} for d, lv in out.items()}


def find_duplicates(fields, exclude_id=None):
    """Reports that look like the same entry: same report type, activity and
    date/period, a district in common (and village, when both have one)."""
    out = []
    wanted = set(A.districts_of(fields))
    for r in all_reports():
        if r["id"] == exclude_id:
            continue
        if any((r.get(k) or "") != (fields.get(k) or "")
               for k in ("rtype", "activity", "period")):
            continue
        if not wanted & set(A.districts_of(r)):
            continue
        v1, v2 = (r.get("village") or "").lower(), (fields.get("village") or "").lower()
        if v1 and v2 and v1 != v2:
            continue
        out.append(r)
    return out


def duplicate_summary(dups):
    return [{"id": r["id"], "district": A.districts_text(r), "activity": r.get("activity"),
             "period": r.get("period"), "village": r.get("village") or "",
             "submitted_by": r.get("submitted_by") or "",
             "status": C.STATUS_LABEL.get(r.get("status"), r.get("status"))} for r in dups[:10]]


def form_context(reports, **extra):
    this_year = date.today().year
    years = sorted(set(A.available_years(reports)) | {this_year - 1, this_year}, reverse=True)
    return dict(archive=archive_files(reports), years=years, this_year=this_year,
                places=place_suggestions(), **extra)


@app.route("/submit", methods=["GET", "POST"])
@staff_required
def submit():
    if not can_enter():
        flash("Approvers review reports; data entry is done by Back Office or Admin.", "error")
        return redirect(url_for("dashboard"))
    if request.method == "GET":
        return render_template("submit.html", report=None,
                               **form_context(load_reports(), preset=request.args.get("rtype", "")))

    # The full report list is only needed to re-use files from earlier reports
    reports = load_reports() if request.form.get("archive_ref") else []
    fields, uploads, errors = parse_report_form(request.form, request.files, reports)
    if errors:
        for e in errors:
            flash(e, "error")
        return redirect(url_for("submit", rtype=fields["rtype"]))
    dups = find_duplicates(fields)
    if dups and request.form.get("confirm_duplicate") != "1":
        flash("This looks like a report that was already entered: "
              + ", ".join(f"#{r['id']}" for r in dups[:5])
              + ". Check it, and submit again only if it is a different activity.", "error")
        return redirect(url_for("submit", rtype=fields["rtype"]))
    try:
        fields["attachments"] = save_uploads(uploads)
        fields.update(status="Pending", comments=[], created_by=session.get("username"),
                      history=[history_entry("Submitted")], guest_hidden=False)
        new_id = store.insert_report(fields)
    except StoreError as e:
        flash(str(e), "error")
        return redirect(url_for("submit", rtype=fields["rtype"]))
    flash(f"Report #{new_id} submitted successfully. It is now Pending approval.")
    return redirect(url_for("reports", rtype=fields["rtype"]))


TRACKED_FIELDS = ["districts", "block", "gp", "village", "source_channel", "activity",
                  "period", "location", "participants", "tag_paths",
                  "details", "description", "remarks", "submitted_by", "attachments",
                  "archive_refs"]


@app.route("/reports/<int:report_id>/edit", methods=["GET", "POST"])
@staff_required
def report_edit(report_id):
    r = get_visible_report(report_id)
    if not r:
        return redirect(url_for("reports"))
    if not can_edit(r):
        if report_protected(r):
            msg = "This report was entered by a Super Admin. Only a Super Admin can change it."
        elif r.get("status") == "Approved":
            msg = "This report is approved and locked. Only the Admin or Approver can change it."
        else:
            msg = "You cannot edit this report."
        flash(msg, "error")
        return redirect(url_for("report_detail", report_id=report_id))
    reports = load_reports()
    if request.method == "GET":
        form_r = dict(r)
        if r["rtype"] != "daily" and not A.is_calendar(r):
            # Entered with the April–March year: offer the calendar period
            # that starts in the same month; saving moves it to the calendar year
            rng = A.period_range(r)
            if rng:
                s0 = rng[0]
                form_r.update(fy=s0.year, month=s0.month, quarter=(s0.month - 1) // 3 + 1,
                              half=(s0.month - 1) // 6 + 1, old_fy_period=r.get("period"))
        return render_template("submit.html", report=form_r,
                               **form_context(reports, preset=r["rtype"]))

    fields, uploads, errors = parse_report_form(request.form, request.files, reports, existing=r)
    if errors:
        for e in errors:
            flash(e, "error")
        return redirect(url_for("report_edit", report_id=report_id))
    moved = any((fields.get(k) or "") != (r.get(k) or "")
                for k in ("rtype", "districts", "activity", "period", "village"))
    dups = find_duplicates(fields, exclude_id=report_id) if moved else []
    if dups and request.form.get("confirm_duplicate") != "1":
        flash("After this change the report looks like one already entered: "
              + ", ".join(f"#{d['id']}" for d in dups[:5])
              + ". Check it, and save again only if it is a different activity.", "error")
        return redirect(url_for("report_edit", report_id=report_id))
    note = request.form.get("change_note", "").strip()
    try:
        fields["attachments"] = fields["attachments"] + save_uploads(uploads)
        changed = [k for k in TRACKED_FIELDS if (fields.get(k) or None) != (r.get(k) or None)]
        history = list(r.get("history") or [])
        comments = list(r.get("comments") or [])
        status = r.get("status")
        # Back Office answers a query/rejection by resubmitting; the Admin or
        # Approver may also just correct the report and leave the status as it is
        resubmit = status in C.RETURNED_STATUSES and (
            role() == C.BACK_OFFICE or request.form.get("resubmit") == "1")
        if resubmit:
            fields["status"] = "Resubmitted"
            history.append(history_entry("Resubmitted", note, changed))
            comments.append(comment_entry(note or "Corrected and resubmitted.", "resubmit"))
        else:
            history.append(history_entry(
                f"Corrected by {role()}" if status == "Approved" else "Edited", note, changed))
        fields.update(history=history, comments=comments, updated_at=store.now_iso())
        store.update_report(report_id, fields)
    except StoreError as e:
        flash(str(e), "error")
        return redirect(url_for("report_edit", report_id=report_id))
    flash(f"Report #{report_id} resubmitted for approval." if resubmit
          else f"Report #{report_id} updated.")
    return redirect(url_for("report_detail", report_id=report_id))


# ─────────────────────────────────────────────
# All Reports (sub-sections by type) + dashboard
# ─────────────────────────────────────────────
@app.route("/reports")
@login_required
def reports():
    filters = A.read_filters(request.args)
    all_r = load_reports()
    tracker = None
    data = A.filter_reports(all_r, **filters)
    if filters.get("rtype") == "monthly" and is_staff():
        try:
            year = int(filters.get("year") or date.today().year)
        except ValueError:
            year = date.today().year
        tracker = A.monthly_tracker(all_r, year)
    return render_template("reports.html", reports=data, filters=filters,
                           years=A.available_years(all_r), tracker=tracker)


@app.route("/reports/dashboard")
@staff_required
def reports_dashboard():
    all_r = load_reports()
    filters = A.read_filters(request.args)
    tag = filters.get("tag")
    base = A.filter_reports(all_r, tag=tag) if tag else all_r
    # Calendar year (January–December) and month; empty = all
    year = request.args.get("year", type=int)
    month = request.args.get("month", type=int)
    month = month if month and 1 <= month <= 12 else None
    district = filters.get("district", "")
    start, end = A.date_range_of(filters)
    in_month = A.filter_reports(base, month=month) if month else base
    in_period = A.filter_reports(in_month, date_from=filters.get("date_from"),
                                 date_to=filters.get("date_to"))
    return render_template(
        "reports_dashboard.html",
        filters=filters, year=year, month=month, district=district,
        years=A.available_years(all_r),
        overview=A.submission_overview(base, year, month, start, end),
        progress=A.district_progress(in_period, district, year, start, end),
        matrix=A.district_matrix(in_period, year),
    )


@app.route("/reports/rejected")
@staff_required
def rejected_reports():
    """Month-wise list of rejected reports, for follow-up and corrections."""
    period = A.read_filters(request.args)
    start, end = A.date_range_of(period)
    ever = request.args.get("view") == "all"
    reports = load_reports()
    if period.get("district"):
        reports = [r for r in reports if A.in_district(r, period["district"])]
    data = A.rejected_by_month(reports, ever=ever, year=period.get("year"), start=start, end=end)
    return render_template("rejected.html", data=data, ever=ever, filters=period,
                           years=A.available_years(reports))


@app.route("/reports/<int:report_id>")
@login_required
def report_detail(report_id):
    r = get_visible_report(report_id)
    if not r:
        return redirect(url_for("reports"))
    show_files = not is_guest() or settings().get("guest_see_attachments", True)
    # Daily ↔ periodic linking, among the reports this user may see
    visible = load_reports()
    linked = A.linked_daily(r, visible)
    try:
        outcomes = [it for it in store.list_library("outcome")
                    if r["id"] in report_numbers(it["data"].get("report_refs"))]
    except StoreError:
        outcomes = []
    return render_template("report_detail.html", report=r, show_files=show_files,
                           linked=linked, link_summary=A.link_summary(linked),
                           part_of=A.containing_periodic(r, visible), outcomes=outcomes)


# ─────────────────────────────────────────────
# Issue tracking (revised module, section 8)
# ─────────────────────────────────────────────
@app.route("/issues")
@login_required
def issues():
    # Year, district and From–To period (client review 18.11.2026, point 4)
    period = A.read_filters(request.args)
    all_r = load_reports()
    rows = A.issue_overview(A.filter_reports(all_r, district=period.get("district"),
                                             year=period.get("year"),
                                             date_from=period.get("date_from"),
                                             date_to=period.get("date_to")), issue_tags())
    chart = {"labels": [r["issue"] for r in rows if r["total"]],
             "data": [r["total"] for r in rows if r["total"]]}
    return render_template("issues.html", rows=rows, chart=chart, filters=period,
                           years=A.available_years(all_r))


@app.route("/issues/view")
@login_required
def issue_view():
    """One issue, or one subject / sub-subject of it (?path=Issue › Subject)."""
    path = request.args.get("path", "").strip()
    if not path:
        return redirect(url_for("issues"))
    issue = T.issue_of(path)
    tree_issue = next((i for i in issue_tree() if i["name"] == issue), None)
    # The next level down, for the breakdown and the links
    subjects = []
    if tree_issue:
        parts = path.split(T.SEP)
        if len(parts) == 1:
            subjects = [(issue + T.SEP + s["name"], s["name"]) for s in tree_issue["subjects"]]
        elif len(parts) == 2:
            s = next((s for s in tree_issue["subjects"] if s["name"] == parts[1]), None)
            subjects = [(path + T.SEP + sub, sub) for sub in (s["subs"] if s else [])]
    reports = load_reports()
    period = A.read_filters(request.args)     # calendar year and / or From–To
    year = period.get("year", "")
    start, end = A.date_range_of(period)
    data = A.issue_detail(reports, path, subjects, year=year, start=start, end=end)
    return render_template("issue_view.html", path=path, crumbs=path.split(T.SEP), data=data,
                           year=year, years=A.available_years(reports),
                           date_from=period.get("date_from", ""), date_to=period.get("date_to", ""))


@app.route("/reports/<int:report_id>/comment", methods=["POST"])
@login_required
def report_comment(report_id):
    text = request.form.get("comment", "").strip()
    nxt = safe_next(url_for("report_detail", report_id=report_id))
    if not can_comment():
        flash("Comments are switched off for guests.", "error")
        return redirect(nxt)
    if not text:
        flash("Comment is empty.", "error")
        return redirect(nxt)
    r = get_visible_report(report_id)
    if not r:
        return redirect(url_for("reports"))
    try:
        c = comment_entry(text[:2000])
        if is_guest():
            name = request.form.get("guest_name", "").strip()[:60]
            c["by"] = f"{name} (Guest)" if name else "Guest"
        store.update_report(report_id, {"comments": list(r.get("comments") or []) + [c]})
        flash("Comment added.")
    except StoreError as e:
        flash(str(e), "error")
    return redirect(nxt)


def safe_next(default):
    """Only allow redirects back into this site."""
    nxt = request.form.get("next") or ""
    return nxt if nxt.startswith("/") and not nxt.startswith("//") else default


REVIEW_ACTIONS = {
    # action: (new status, history label, comment kind, reason required)
    "approve": ("Approved", "Approved", "approve", False),
    "query": ("Query", "Query raised", "query", True),
    "reject": ("Rejected", "Rejected", "reject", True),
}


@app.route("/reports/<int:report_id>/review", methods=["POST"])
@staff_required
def report_review(report_id):
    nxt = safe_next(url_for("report_detail", report_id=report_id))
    action = request.form.get("action")
    if action not in REVIEW_ACTIONS:
        abort(400)
    r = get_visible_report(report_id)
    if not r:
        return redirect(url_for("approvals"))
    if not can_review(r):
        if not can_approve():
            msg = "Only an Admin or Approver can review this report."
        elif report_protected(r):
            msg = "This report was entered by a Super Admin. Only a Super Admin can review it."
        elif r.get("status") == "Approved":
            msg = "This report is already approved and locked."
        else:
            msg = "This report is waiting for Back Office to answer and resubmit it."
        flash(msg, "error")
        return redirect(nxt)
    status, label, kind, needs_text = REVIEW_ACTIONS[action]
    text = request.form.get("comment", "").strip()[:2000]
    if needs_text and not text:
        flash("Please write the query or the reason for rejection.", "error")
        return redirect(nxt)
    changes = {"status": status, "updated_at": store.now_iso(),
               "history": list(r.get("history") or []) + [history_entry(label, text)]}
    if status == "Approved":
        changes.update(approved_by=session.get("display_name"), approved_at=store.now_iso())
    if text:
        changes["comments"] = list(r.get("comments") or []) + [comment_entry(text, kind)]
    try:
        store.update_report(report_id, changes)
        flash(f"Report #{report_id}: {C.STATUS_LABEL[status]}.")
    except StoreError as e:
        flash(str(e), "error")
    return redirect(nxt)


@app.route("/reports/<int:report_id>/unlock", methods=["POST"])
@staff_required
def report_unlock(report_id):
    """Admin only: move an approved (locked) report back to Pending."""
    if not is_admin():
        abort(403)
    r = get_visible_report(report_id)
    if not r:
        return redirect(url_for("reports"))
    if report_protected(r):
        flash("This report was entered by a Super Admin. Only a Super Admin can unlock it.", "error")
        return redirect(url_for("report_detail", report_id=report_id))
    note = request.form.get("comment", "").strip()[:2000]
    try:
        store.update_report(report_id, {
            "status": "Pending", "approved_by": None, "approved_at": None,
            "updated_at": store.now_iso(),
            "history": list(r.get("history") or []) + [history_entry("Unlocked by Admin", note)],
        })
        flash(f"Report #{report_id} unlocked and moved back to Pending.")
    except StoreError as e:
        flash(str(e), "error")
    return redirect(url_for("report_detail", report_id=report_id))


@app.route("/reports/<int:report_id>/guest-visibility", methods=["POST"])
@staff_required
def report_guest_visibility(report_id):
    """Admin only: hide or show one report to guests."""
    if not is_admin():
        abort(403)
    r = get_visible_report(report_id)
    if not r:
        return redirect(url_for("reports"))
    if report_protected(r):
        flash("This report was entered by a Super Admin. Only a Super Admin can change it.", "error")
        return redirect(url_for("report_detail", report_id=report_id))
    hidden = request.form.get("hidden") == "1"
    try:
        store.update_report(report_id, {
            "guest_hidden": hidden,
            "history": list(r.get("history") or []) + [
                history_entry("Hidden from guests" if hidden else "Shown to guests")],
        })
        flash("Guests can no longer see this report." if hidden else "Guests can now see this report.")
    except StoreError as e:
        flash(str(e), "error")
    return redirect(url_for("report_detail", report_id=report_id))


# ─────────────────────────────────────────────
# Approval queue (Admin, Approver) / Returned to me (Back Office)
# ─────────────────────────────────────────────
@app.route("/approvals")
@staff_required
def approvals():
    filters = A.read_filters(request.args)
    filters.pop("status", None)
    all_r = load_reports()
    view = request.args.get("view", "review")
    if role() == C.BACK_OFFICE:
        view = "returned"
        all_r = [r for r in all_r if is_own(r)]
    wanted = C.REVIEW_STATUSES if view == "review" else C.RETURNED_STATUSES
    pool = [r for r in all_r if r.get("status") in wanted]
    data = A.filter_reports(pool, **filters)
    counts = {"review": sum(1 for r in all_r if r.get("status") in C.REVIEW_STATUSES),
              "returned": sum(1 for r in all_r if r.get("status") in C.RETURNED_STATUSES)}
    return render_template("approvals.html", reports=data, filters=filters, view=view,
                           counts=counts, years=A.available_years(all_r))


# ─────────────────────────────────────────────
# Export
# ─────────────────────────────────────────────
def download_allowed():
    if can_download():
        return True
    flash("Downloads are not available for your account.", "error")
    return False


def downloadable_reports():
    """Back Office downloads only its own reports, even when it may view all."""
    reports = load_reports()
    if role() == C.BACK_OFFICE:
        reports = [r for r in reports if is_own(r)]
    return reports


@app.route("/export")
@staff_required
def export_page():
    if not download_allowed():
        return redirect(url_for("dashboard"))
    all_r = downloadable_reports()
    filters = A.read_filters(request.args)
    count = len(A.filter_reports(all_r, **filters))
    return render_template("export.html", filters=filters, count=count,
                           years=A.available_years(all_r))


@app.route("/export/<fmt>")
@staff_required
def export_file(fmt):
    if fmt not in exports.EXPORTERS:
        abort(404)
    if not download_allowed():
        return redirect(url_for("dashboard"))
    all_r = downloadable_reports()
    ids = request.args.get("id")
    if ids:
        wanted = {int(i) for i in ids.split(",") if i.isdigit()}
        data = [r for r in all_r if r["id"] in wanted]
        title = f"Report #{ids}" if len(wanted) == 1 else "Selected reports"
        subtitle = ""
    else:
        filters = A.read_filters(request.args)
        data = A.filter_reports(all_r, **filters)
        title = (C.REPORT_TYPE_LABEL[filters["rtype"]] + "s") if filters.get("rtype") else "All Reports"
        parts = []
        if filters.get("district"):
            parts.append(filters["district"])
        if filters.get("year"):
            parts.append(filters["year"])
        if filters.get("fy") and filters["fy"].isdigit():
            parts.append(A.fy_label(int(filters["fy"])))
        if filters.get("month"):
            parts.append(C.MONTHS[int(filters["month"]) - 1])
        if filters.get("date_from") or filters.get("date_to"):
            fmt_d = lambda v: A.parse_day(v).strftime("%d %b %Y") if v else "…"   # noqa: E731
            parts.append(f"{fmt_d(filters.get('date_from'))} – {fmt_d(filters.get('date_to'))}")
        if filters.get("tag"):
            parts.append(f"Tag: {filters['tag']}")
        if filters.get("subject"):
            parts.append(f"Issue: {filters['subject']}")
        if filters.get("status"):
            parts.append(filters["status"])
        if filters.get("activity"):
            parts.append(filters["activity"])
        subtitle = " · ".join(parts) or "All districts, all periods"
    with_files = request.args.get("files") != "0"
    by = session.get("display_name", "")
    if fmt in report_doc.FULL_FORMATS:
        # Phase 6: the full report. One report: the document, or a ZIP with
        # its attachments. Several: a ZIP with a summary and a folder per report.
        if not data:
            flash("No reports match these filters.", "error")
            return redirect(request.referrer or url_for("export_page"))
        if ids and len(data) == 1:
            buf, name, mimetype = report_doc.single(fmt, data[0], by, with_files)
            return send_file(buf, mimetype=mimetype, as_attachment=True, download_name=name)
        summary = exports.EXPORTERS[fmt](data, f"{C.SYSTEM_NAME} – {title}", subtitle)
        buf = report_doc.bulk(fmt, data, title, summary, by, with_files)
        name = f"DISHA_{title.replace(' ', '_').replace('#', '')}_{date.today():%Y%m%d}.zip"
        return send_file(buf, mimetype="application/zip", as_attachment=True, download_name=name)
    buf = exports.EXPORTERS[fmt](data, f"{C.SYSTEM_NAME} – {title}", subtitle)
    name = f"DISHA_{title.replace(' ', '_').replace('#', '')}_{date.today():%Y%m%d}.{fmt}"
    return send_file(buf, mimetype=exports.MIMETYPES[fmt], as_attachment=True,
                     download_name=name)


# ─────────────────────────────────────────────
# User management
# ─────────────────────────────────────────────
def districts_from_form(f):
    return [d for d in f.getlist("districts") if d in C.PERIODIC_DISTRICTS]


@app.route("/users", methods=["GET", "POST"])
@staff_required
def users():
    if not can_manage_users():
        flash("Only the Admin can manage users.", "error")
        return redirect(url_for("dashboard"))
    if request.method == "POST":
        f = request.form
        username = f.get("username", "").strip().lower()
        password = f.get("password", "")
        new_role = f.get("role")
        if not username or not username.replace("_", "").replace(".", "").isalnum():
            flash("Username may contain letters, numbers, dots and underscores only.", "error")
        elif len(password) < 8:
            flash("Password must be at least 8 characters.", "error")
        elif new_role not in C.ROLES:
            flash("Please choose a role.", "error")
        elif new_role == C.SUPER_ADMIN and not can_grant_super_admin():
            flash("Only a Super Admin can create another Super Admin.", "error")
        else:
            try:
                existing = store.list_users()
                if any(u["username"] == username for u in existing):
                    flash(f"User '{username}' already exists.", "error")
                elif not existing and new_role not in C.ADMIN_ROLES:
                    # The first account ends the demo logins, so it must be an Admin
                    flash("The first account must be a Super Admin or Admin. Create your "
                          "own account first, then the other users.", "error")
                else:
                    districts = districts_from_form(f)
                    store.save_user({
                        "username": username, "full_name": f.get("full_name", "").strip(),
                        "role": new_role, "districts": districts,
                        "district": districts[0] if districts else "", "active": True,
                        "password_hash": generate_password_hash(password),
                    }, is_new=True)
                    flash(f"User '{username}' created.")
                    if not existing:
                        session.clear()
                        flash("The demo logins are now switched off. Log in with your new "
                              "Admin account.")
                        return redirect(url_for("login"))
            except StoreError as e:
                flash(str(e), "error")
        return redirect(url_for("users"))
    try:
        user_list = store.list_users()
    except StoreError as e:
        flash(str(e), "error")
        user_list = []
    supers = [u for u in user_list if u["role"] == C.SUPER_ADMIN]
    return render_template("users.html", users=user_list, demo_active=not user_list,
                           no_super_admin=not supers, can_grant_super=can_grant_super_admin(user_list),
                           protected_user=lambda u: is_protected(u["username"]))


def can_grant_super_admin(users_now=None):
    """A Super Admin can make more Super Admins. While none exists yet (just
    after Phase 6 is installed) an Admin may appoint the first one."""
    if is_super_admin():
        return True
    if not is_admin():
        return False
    try:
        users_now = store.list_users() if users_now is None else users_now
    except StoreError:
        return False
    return bool(users_now) and not any(u["role"] == C.SUPER_ADMIN for u in users_now)


@app.route("/users/<username>", methods=["POST"])
@staff_required
def user_update(username):
    if not can_manage_users():
        abort(403)
    f = request.form
    try:
        users_now = store.list_users()
    except StoreError as e:
        flash(str(e), "error")
        return redirect(url_for("users"))
    user = next((u for u in users_now if u["username"] == username), None)
    if not user:
        flash("User not found.", "error")
        return redirect(url_for("users"))
    # Nobody but a Super Admin can touch a Super Admin's account
    if user["role"] == C.SUPER_ADMIN and not is_super_admin():
        flash("This is a Super Admin account. Only a Super Admin can change it.", "error")
        return redirect(url_for("users"))
    changes = {"username": username}
    if f.get("role") in C.ROLES and f["role"] != user["role"]:
        if f["role"] == C.SUPER_ADMIN and not can_grant_super_admin(users_now):
            flash("Only a Super Admin can make someone a Super Admin.", "error")
            return redirect(url_for("users"))
        changes["role"] = f["role"]
    if f.get("set_districts") == "1":
        changes["districts"] = districts_from_form(f)
        changes["district"] = changes["districts"][0] if changes["districts"] else ""
    if "active" in f:
        changes["active"] = f.get("active") == "1"
    if f.get("password"):
        if len(f["password"]) < 8:
            flash("Password must be at least 8 characters.", "error")
            return redirect(url_for("users"))
        changes["password_hash"] = generate_password_hash(f["password"])

    if username == session.get("username") and changes.get("active") is False:
        flash("You cannot disable your own account.", "error")
        return redirect(url_for("users"))
    # Never leave the system without an active Admin (or Super Admin) …
    new_role = changes.get("role", user["role"])
    stays_active = changes.get("active", user.get("active", True))
    others = [u for u in users_now if u["username"] != username and u.get("active", True)]
    if (user["role"] in C.ADMIN_ROLES and not (new_role in C.ADMIN_ROLES and stays_active)
            and not any(u["role"] in C.ADMIN_ROLES for u in others)):
        flash("This is the only active Admin. Create another Admin first.", "error")
        return redirect(url_for("users"))
    # … nor, once there is one, without an active Super Admin
    if (user["role"] == C.SUPER_ADMIN and not (new_role == C.SUPER_ADMIN and stays_active)
            and not any(u["role"] == C.SUPER_ADMIN for u in others)):
        flash("This is the only active Super Admin. Make another Super Admin first.", "error")
        return redirect(url_for("users"))
    try:
        store.save_user(changes, is_new=False)
        flash(f"User '{username}' updated.")
        if username == session.get("username") and "role" in changes:
            session["role"] = changes["role"]   # takes effect at once
    except (StoreError, KeyError) as e:
        flash(str(e), "error")
    return redirect(url_for("users"))


# ─────────────────────────────────────────────
# Settings (Admin only)
# ─────────────────────────────────────────────
@app.route("/admin/settings", methods=["GET", "POST"])
@staff_required
def settings_page():
    if not is_admin():
        flash("Only the Admin can change settings.", "error")
        return redirect(url_for("dashboard"))
    if request.method == "POST" and request.form.get("form") == "issue_tree":
        tree = T.parse(request.form.get("issue_tree", ""))
        if not tree:
            flash("The tag list cannot be empty.", "error")
            return redirect(url_for("settings_page") + "#tags")
        try:
            store.save_settings({"issue_tree": T.to_text(tree)})
            flash(f"Tag list saved: {len(tree)} issues, {len(T.all_paths(tree)) - len(tree)} subjects and sub-subjects.")
        except StoreError as e:
            flash(str(e), "error")
        return redirect(url_for("settings_page") + "#tags")
    if request.method == "POST":
        f = request.form
        try:
            store.save_settings({
                "guest_enabled": f.get("guest_enabled") == "1",
                "guest_districts": [d for d in f.getlist("guest_districts")
                                    if d in C.PERIODIC_DISTRICTS],
                "guest_report_types": [t for t in f.getlist("guest_report_types")
                                       if t in C.REPORT_TYPE_KEYS],
                "guest_can_comment": f.get("guest_can_comment") == "1",
                "guest_see_attachments": f.get("guest_see_attachments") == "1",
                "backoffice_can_download": f.get("backoffice_can_download") == "1",
                "backoffice_see_all": f.get("backoffice_see_all") == "1",
            })
            flash("Settings saved.")
        except StoreError as e:
            flash(str(e), "error")
        return redirect(url_for("settings_page"))
    hidden = [r for r in load_reports() if r.get("guest_hidden")]
    return render_template("settings.html", s=store.get_settings(), hidden=hidden)


# ─────────────────────────────────────────────
# Case Studies, Govt. Schemes, News & Media (Phase 6)
# Every logged-in user can add an entry; it is published at once (status
# "Published", ready for an approval step later). The person who added an
# entry and the Admins can edit or delete it; a Super Admin's entry only a
# Super Admin. Guests can read them.
# ─────────────────────────────────────────────
def library_kind(kind):
    if kind not in C.LIBRARY_KINDS:
        abort(404)
    return C.LIBRARY_KINDS[kind]


def can_change_item(item):
    if not is_staff() or is_protected(item.get("created_by")):
        return False
    return is_admin() or item.get("created_by") == session.get("username")


def library_files_visible():
    return not is_guest() or settings().get("guest_see_attachments", True)


def parse_library_form(kind, f, files, existing=None):
    """Returns (fields, uploads, errors)."""
    spec = C.LIBRARY_KINDS[kind]
    errors = []
    title = " ".join(f.get("title", "").split())[:300]
    if not title:
        errors.append(f"Please enter the {spec['title_label'].lower()}.")
    item_date = f.get("item_date", "").strip()
    if item_date:
        try:
            date.fromisoformat(item_date)
        except ValueError:
            errors.append("Please enter a valid date.")
            item_date = ""
    if spec["date_required"] and not item_date:
        errors.append(f"Please enter the {spec['date_label'].lower()}.")
    district = f.get("district", "")
    if district and district not in C.PERIODIC_DISTRICTS:
        district = ""
    data = {}
    for fd in spec["fields"]:
        v = f.get(f"d_{fd['key']}", "").strip()[:5000]
        if fd["type"] == "select" and v not in fd["options"]:
            v = ""
        if fd["type"] == "url" and v and not v.lower().startswith(("http://", "https://")):
            v = "https://" + v
        if fd["type"] == "number" and v:
            v = number_text(v)
            if v is None:
                errors.append(f"Please enter a number for: {fd['label']}.")
                v = ""
        if fd["key"] == "report_refs" and v:
            v = ", ".join(str(n) for n in report_numbers(v))
        if v:
            data[fd["key"]] = v
        elif fd.get("required"):
            errors.append(f"Please fill in: {fd['label']}.")
    tag_paths = T.clean_paths(f.getlist("tagpath"), issue_tree(),
                              keep=(existing or {}).get("tag_paths") or [])
    if kind == "news" and not tag_paths:
        errors.append("Please select the tag / subject of the issue.")
    uploads = [("file", fs) for fs in files.getlist("files") if fs and fs.filename]
    kept = []
    if existing:
        keep = set(f.getlist("keep_file"))
        kept = [a for i, a in enumerate(existing.get("attachments") or []) if f"a{i}" in keep]
    if len(kept) + len(uploads) > C.MAX_ATTACHMENTS:
        errors.append(f"An entry can have at most {C.MAX_ATTACHMENTS} attachments.")
    for _, fs in uploads:
        ext = fs.filename.rsplit(".", 1)[-1].lower() if "." in fs.filename else ""
        if ext not in C.LIBRARY_EXTENSIONS:
            errors.append(f"File type not allowed: {fs.filename}")
    fields = {"kind": kind, "title": title, "item_date": item_date or None,
              "district": district, "tag_paths": tag_paths, "data": data, "attachments": kept}
    return fields, uploads, errors


def number_text(v):
    """'1,25,000' or '₹ 500' → '125000' / '500'; None if it is not a number."""
    v = str(v).replace(",", "").replace("₹", "").replace("Rs", "").strip()
    try:
        n = float(v)
    except ValueError:
        return None
    if n < 0:
        return None
    return str(int(n)) if n == int(n) else f"{n:.2f}"


def report_numbers(text):
    """Report numbers written as '12, 45 #60' → [12, 45, 60] (no repeats)."""
    import re
    return list(dict.fromkeys(int(n) for n in re.findall(r"\d+", str(text or ""))))[:50]


def to_number(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def outcome_summary(items):
    """Outcome Reporting page: totals per outcome area."""
    rows = []
    for area in C.OUTCOME_AREAS:
        its = [it for it in items if it["data"].get("area") == area["name"]]
        rows.append({"area": area["name"], "help": area["help"], "count": len(its),
                     **{k: sum(to_number(it["data"].get(k)) for it in its)
                        for k in C.OUTCOME_NUMBERS}})
    total = {"count": len(items),
             **{k: sum(to_number(it["data"].get(k)) for it in items) for k in C.OUTCOME_NUMBERS}}
    return {"rows": rows, "total": total}


def library_filters(items, args):
    year = args.get("year", "")
    district = args.get("district", "")
    tag = args.get("tag", "")
    q = (args.get("q") or "").strip().lower()
    out = []
    for it in items:
        if year and not it["item_date"].startswith(year):
            continue
        # Custom From–To period (client review 18.11.2026, point 4)
        if args.get("date_from") and (not it["item_date"] or it["item_date"] < args["date_from"]):
            continue
        if args.get("date_to") and (not it["item_date"] or it["item_date"] > args["date_to"]):
            continue
        if district and it["district"] != district:
            continue
        if tag and tag not in [T.issue_of(p) for p in it["tag_paths"]]:
            continue
        if args.get("area") and it["data"].get("area") != args["area"]:
            continue
        if q:
            hay = " ".join([it["title"], it["district"], it["created_by_name"]]
                           + [str(v) for v in it["data"].values()] + it["tag_paths"]).lower()
            if q not in hay:
                continue
        out.append(it)
    return out


@app.route("/library/<kind>")
@login_required
def library(kind):
    spec = library_kind(kind)
    try:
        items = store.list_library(kind)
    except StoreError as e:
        flash(str(e), "error")
        items = []
    years = sorted({it["item_date"][:4] for it in items if it["item_date"]}, reverse=True)
    shown = library_filters(items, request.args)
    extra = {}
    if kind == "outcome":
        extra["summary"] = outcome_summary(shown)
        if is_staff():
            try:
                extra["welfare"] = welfare_totals(*beneficiary_data())
            except StoreError:
                pass
    return render_template("library.html", kind=kind, spec=spec, items=shown, total=len(items),
                           years=years, f=request.args, **extra)


def library_rows(kind, items):
    """Columns of a Case Study / Scheme / News / Outcome download."""
    spec = C.LIBRARY_KINDS[kind]
    fields = spec["fields"]
    headers = ["No.", spec["title_label"], spec["date_label"], "District / Region"] + \
        [fd["label"].replace("₹", "Rs") for fd in fields] + ["Issue tags", "Files", "Added by"]
    widths = [6, 34, 13, 18] + [40 if fd["type"] == "textarea" else 18 for fd in fields] + [30, 7, 18]
    rows = []
    for it in items:
        d = it["data"]
        rows.append([it.get("id"), it["title"],
                     A.parse_day(it["item_date"]).strftime("%d %b %Y") if it["item_date"] else "",
                     it["district"]] +
                    [table_export.money(d[fd["key"]]) if fd["key"] == "value" and d.get(fd["key"])
                     else d.get(fd["key"], "") for fd in fields] +
                    ["; ".join(T.leaf_paths(it["tag_paths"])), len(it["attachments"]),
                     it["created_by_name"]])
    return headers, rows, widths


@app.route("/library/<kind>/download/<fmt>")
@login_required
def library_download(kind, fmt):
    """Excel or PDF list of the entries shown with the current filters."""
    spec = library_kind(kind)
    if fmt not in table_export.MIMETYPES:
        abort(404)
    if is_guest() or not download_allowed():
        flash("Downloads are not available for your account.", "error")
        return redirect(url_for("library", kind=kind, **request.args))
    try:
        items = library_filters(store.list_library(kind), request.args)
    except StoreError as e:
        flash(str(e), "error")
        return redirect(url_for("library", kind=kind))
    headers, rows, widths = library_rows(kind, items)
    title = f"{C.SYSTEM_NAME} – {spec['label']}"
    subtitle = filter_text(request.args)
    sections = []
    summary = None
    if kind == "outcome":
        sm = outcome_summary(items)
        sections.append({"name": "Summary by outcome area",
                         "headers": ["Outcome area", "Outcomes", "People benefited", "of whom women",
                                     "Amount / value (Rs)"],
                         "rows": [[r["area"], r["count"], int(r["people_benefited"]),
                                   int(r["women_benefited"]), table_export.money(r["value"])]
                                  for r in sm["rows"]],
                         "widths": [40, 12, 16, 14, 18]})
        summary = [("Outcomes", sm["total"]["count"]),
                   ("People benefited", int(sm["total"]["people_benefited"])),
                   ("Amount / value (Rs)", table_export.money(sm["total"]["value"]))]
    sections.append({"name": spec["label"], "headers": headers, "rows": rows, "widths": widths})
    if fmt == "xlsx":
        buf = table_export.to_xlsx(title, subtitle, sections)
    else:
        if kind == "outcome":
            # PDF: the long text columns would not fit; keep the key ones
            keep = ["No.", spec["title_label"], spec["date_label"], "District / Region",
                    "Outcome area", "Type of outcome", "Scheme / policy / institution",
                    "Number of fishers / fish workers benefited", "Amount / estimated value (Rs)",
                    "What changed (benefit, improvement or achievement)"]
            idx = [headers.index(h) for h in keep]
            sections[-1] = {"name": spec["label"],
                            "headers": [headers[i] if headers[i] != "Number of fishers / fish workers benefited"
                                        else "People benefited" for i in idx],
                            "rows": [[r[i] for i in idx] for r in rows],
                            "widths": [5, 22, 11, 14, 16, 12, 18, 10, 11, 45]}
        else:
            idx = list(range(4)) + [4 + i for i, fd in enumerate(spec["fields"])
                                    if fd["type"] != "textarea"][:4]
            sections[-1] = {"name": spec["label"], "headers": [headers[i] for i in idx],
                            "rows": [[r[i] for i in idx] for r in rows]}
        buf = table_export.to_pdf(title, subtitle, sections, summary)
    name = f"DISHA_{spec['label'].replace(' ', '_').replace('.', '')}_{date.today():%Y%m%d}.{fmt}"
    return send_file(buf, mimetype=table_export.MIMETYPES[fmt], as_attachment=True,
                     download_name=name)


def filter_text(args):
    """Filters of a list page as one line for a download's subtitle."""
    parts = []
    for key in ("district", "year", "tag", "area", "occupation", "gender", "sector", "status",
                "category", "scheme"):
        if args.get(key):
            parts.append(args[key])
    if args.get("date_from") or args.get("date_to"):
        fmt_d = lambda v: A.parse_day(v).strftime("%d %b %Y") if v else "…"   # noqa: E731
        parts.append(f"{fmt_d(args.get('date_from'))} – {fmt_d(args.get('date_to'))}")
    if args.get("q"):
        parts.append(f"Search: {args['q']}")
    return " · ".join(parts) or "All records"


@app.route("/library/<kind>/new", methods=["GET", "POST"])
@staff_required
def library_new(kind):
    spec = library_kind(kind)
    if request.method == "GET":
        # "Record an outcome" from a report fills in the report number and district
        draft = None
        if request.args.get("refs") or request.args.get("district"):
            district = request.args.get("district", "")
            draft = {"district": district if district in C.PERIODIC_DISTRICTS else "",
                     "data": {"report_refs": ", ".join(
                         str(n) for n in report_numbers(request.args.get("refs")))}}
        return render_template("library_form.html", kind=kind, spec=spec, item=None, draft=draft)
    fields, uploads, errors = parse_library_form(kind, request.form, request.files)
    if errors:
        for e in errors:
            flash(e, "error")
        return render_template("library_form.html", kind=kind, spec=spec, item=None,
                               draft={**fields, "attachments": []})
    try:
        fields["attachments"] = save_uploads(uploads)
        fields.update(status="Published", created_by=session.get("username"),
                      created_by_name=session.get("display_name"),
                      history=[history_entry("Added")])
        new_id = store.save_library_item(fields)
    except StoreError as e:
        flash(str(e), "error")
        return render_template("library_form.html", kind=kind, spec=spec, item=None,
                               draft={**fields, "attachments": []})
    flash(f"{spec['singular']} added.")
    return redirect(url_for("library_item", kind=kind, item_id=new_id))


def get_item_or_404(kind, item_id):
    try:
        it = store.get_library_item(item_id)
    except StoreError as e:
        flash(str(e), "error")
        return None
    if not it or it.get("kind") != kind:
        abort(404)
    return it


@app.route("/library/<kind>/<int:item_id>")
@login_required
def library_item(kind, item_id):
    spec = library_kind(kind)
    it = get_item_or_404(kind, item_id)
    if not it:
        return redirect(url_for("library", kind=kind))
    return render_template("library_item.html", kind=kind, spec=spec, item=it,
                           can_change=can_change_item(it), show_files=library_files_visible())


@app.route("/library/<kind>/<int:item_id>/edit", methods=["GET", "POST"])
@staff_required
def library_edit(kind, item_id):
    spec = library_kind(kind)
    it = get_item_or_404(kind, item_id)
    if not it:
        return redirect(url_for("library", kind=kind))
    if not can_change_item(it):
        flash("Only the person who added this entry, or an Admin, can change it."
              if not is_protected(it.get("created_by"))
              else "This entry was added by a Super Admin. Only a Super Admin can change it.",
              "error")
        return redirect(url_for("library_item", kind=kind, item_id=item_id))
    if request.method == "GET":
        return render_template("library_form.html", kind=kind, spec=spec, item=it)
    fields, uploads, errors = parse_library_form(kind, request.form, request.files, existing=it)
    if errors:
        for e in errors:
            flash(e, "error")
        return redirect(url_for("library_edit", kind=kind, item_id=item_id))
    try:
        fields["attachments"] = fields["attachments"] + save_uploads(uploads)
        changed = [k for k in ("title", "item_date", "district", "tag_paths", "data", "attachments")
                   if (fields.get(k) or None) != (it.get(k) or None)]
        fields["history"] = list(it.get("history") or []) + [history_entry("Edited", "", changed)]
        store.save_library_item(fields, item_id)
    except StoreError as e:
        flash(str(e), "error")
        return redirect(url_for("library_edit", kind=kind, item_id=item_id))
    flash("Changes saved.")
    return redirect(url_for("library_item", kind=kind, item_id=item_id))


@app.route("/library/<kind>/<int:item_id>/delete", methods=["POST"])
@staff_required
def library_delete(kind, item_id):
    spec = library_kind(kind)
    it = get_item_or_404(kind, item_id)
    if not it:
        return redirect(url_for("library", kind=kind))
    if not can_change_item(it):
        flash("You cannot delete this entry.", "error")
        return redirect(url_for("library_item", kind=kind, item_id=item_id))
    try:
        store.delete_library_item(item_id)
        flash(f"{spec['singular']} deleted.")
    except StoreError as e:
        flash(str(e), "error")
        return redirect(url_for("library_item", kind=kind, item_id=item_id))
    return redirect(url_for("library", kind=kind))


# ─────────────────────────────────────────────
# Media: photos and videos attached to reports (Phase 6). Nothing is
# copied: the same stored files are shown here, for the reports the user
# can see.
# ─────────────────────────────────────────────
MEDIA_PER_PAGE = 48


def media_kind(f):
    ext = (f.get("name") or "").rsplit(".", 1)[-1].lower()
    t = (f.get("type") or "").lower()
    if t.startswith("image/") or ext in C.IMAGE_EXTENSIONS:
        return "photo"
    if t.startswith("video/") or ext in C.VIDEO_EXTENSIONS:
        return "video"
    return None


@app.route("/media")
@login_required
def media():
    if not library_files_visible():
        flash("Attachments are switched off for guests.", "error")
        return redirect(url_for("dashboard"))
    a = request.args
    want = a.get("type", "")
    district, block, tag = a.get("district", ""), a.get("block", ""), a.get("tag", "")
    d_from, d_to = a.get("from", ""), a.get("to", "")
    reports = load_reports()
    items, blocks, seen = [], set(), set()
    for r in reports:
        if r.get("block") and (not district or A.in_district(r, district)):
            blocks.add(r["block"])
        day = A.sort_date(r)
        day_s = day.isoformat() if day and day != date.min else ""
        for f in r.get("attachments") or []:
            kind = media_kind(f)
            if not kind or (want and kind != want) or f.get("path") in seen:
                continue
            if district and not A.in_district(r, district):
                continue
            if block and (r.get("block") or "").lower() != block.lower():
                continue
            if tag and tag not in (r.get("tags") or []):
                continue
            if (d_from and (not day_s or day_s < d_from)) or (d_to and (not day_s or day_s > d_to)):
                continue
            seen.add(f.get("path"))
            items.append({"file": f, "kind": kind, "report": r, "date": day_s})
    items.sort(key=lambda i: (i["date"], i["report"]["id"]), reverse=True)
    page = max(1, request.args.get("page", 1, type=int))
    pages = max(1, (len(items) + MEDIA_PER_PAGE - 1) // MEDIA_PER_PAGE)
    page = min(page, pages)
    shown = items[(page - 1) * MEDIA_PER_PAGE: page * MEDIA_PER_PAGE]
    args = {k: v for k, v in a.items() if k != "page" and v}
    return render_template("media.html", items=shown, total=len(items), page=page, pages=pages,
                           args=args, blocks=sorted(blocks, key=str.lower),
                           counts={"photo": sum(i["kind"] == "photo" for i in items),
                                   "video": sum(i["kind"] == "video" for i in items)})


# ─────────────────────────────────────────────
# User's Guide (flipbook + PDF, stored in static/guide/)
# ─────────────────────────────────────────────
@app.route("/guide")
@login_required
def guide():
    return render_template("guide.html")


# ─────────────────────────────────────────────
# Beneficiary & Welfare Support (Phase 11, client suggestions 24.12.2026)
# One profile per person with a unique ID (DB-00012) and a separate record
# for every benefit received or applied for. Logged-in staff only (the
# data names people); guests never see it. Anyone with an account can add
# a person or a benefit; the person who added a record, an Approver or an
# Admin can change it; only an Admin can delete a person.
# ─────────────────────────────────────────────
BEN_PROFILE_FIELDS = ("reg_no", "name", "age", "gender", "phone", "district", "block", "gp",
                      "village", "occupation", "memberships", "membership_other", "remarks")
BENEFIT_FIELDS = ("institution", "scheme", "sector", "level", "category", "nature", "amount",
                  "quantity", "applied_date", "benefit_date", "status", "verification",
                  "verified_by", "verified_on", "remarks")


def beneficiary_data():
    """(people, benefits), read once per request. Each person gets
    `benefits` (their records) and the totals shown in the lists."""
    if "beneficiary_data" not in g:
        people = store.list_rows("beneficiaries")
        benefits = store.list_rows("benefits")
        by_id = {p["id"]: p for p in people}
        for p in people:
            p["benefits"] = []
        for b in benefits:
            p = by_id.get(b.get("beneficiary_id"))
            b["person"] = p
            if p:
                p["benefits"].append(b)
        for p in people:
            got = [b for b in p["benefits"] if b["status"] in C.RECEIVED_STATUSES]
            p["n_benefits"] = len(p["benefits"])
            p["n_received"] = len(got)
            p["received_value"] = sum(b.get("amount") or 0 for b in got)
        g.beneficiary_data = (people, [b for b in benefits if b["person"]])
    return g.beneficiary_data


def welfare_totals(people, benefits):
    got = [b for b in benefits if b["status"] in C.RECEIVED_STATUSES]
    per_person = {}
    for b in got:
        per_person[b["beneficiary_id"]] = per_person.get(b["beneficiary_id"], 0) + 1
    return {
        "people": len(people),
        "records": len(benefits),
        "received": len(got),
        "people_received": len(per_person),
        "multiple": sum(1 for n in per_person.values() if n > 1),
        "pending": sum(1 for b in benefits if b["status"] in
                       ("Applied / Pending", "Approved but not received")),
        "value": sum(b.get("amount") or 0 for b in got),
        "women": sum(1 for p in people if p["gender"] == "Female"),
    }


def _norm(v):
    return " ".join(str(v or "").lower().split())


def benefit_matches(b, args):
    for key in ("sector", "level", "category", "nature", "status"):
        if args.get(key) and b.get(key) != args[key]:
            return False
    if args.get("scheme") and _norm(args["scheme"]) not in _norm(b.get("scheme")):
        return False
    if args.get("institution") and _norm(args["institution"]) not in _norm(b.get("institution")):
        return False
    when = b.get("benefit_date") or b.get("applied_date")
    if args.get("date_from") and (not when or when < args["date_from"]):
        return False
    if args.get("date_to") and (not when or when > args["date_to"]):
        return False
    return True


BENEFIT_FILTER_KEYS = ("sector", "level", "category", "nature", "status", "scheme",
                       "institution", "date_from", "date_to")


def person_matches(p, args):
    for key in ("district", "occupation", "gender"):
        if args.get(key) and p.get(key) != args[key]:
            return False
    if args.get("collective") and args["collective"] not in (p.get("memberships") or []):
        return False
    if args.get("block") and _norm(args["block"]) != _norm(p.get("block")):
        return False
    if args.get("multiple") and p["n_received"] < 2:
        return False
    q = _norm(args.get("q"))
    if q:
        hay = _norm(" ".join([p["code"], p["reg_no"], p["name"], p["phone"], p["village"],
                              p["gp"], p["block"], p["district"]]
                             + [b.get("scheme", "") + " " + b.get("institution", "")
                                for b in p["benefits"]]))
        if q not in hay:
            return False
    return True


def filter_beneficiaries(people, benefits, args):
    """(people shown, benefit records shown) for the filters in args."""
    by_benefit = any(args.get(k) for k in BENEFIT_FILTER_KEYS)
    ppl = [p for p in people if person_matches(p, args)
           and (not by_benefit or any(benefit_matches(b, args) for b in p["benefits"]))]
    ids = {p["id"] for p in ppl}
    bens = [b for b in benefits if b["beneficiary_id"] in ids and benefit_matches(b, args)]
    return ppl, bens


def coverage(people, benefits):
    """Scheme-wise, institution-wise, district-wise ... coverage tables."""
    def group(key_fn, rows):
        out = {}
        for b in rows:
            k = key_fn(b) or "(not given)"
            e = out.setdefault(k, {"name": k, "records": 0, "people": set(), "received": 0,
                                   "received_people": set(), "value": 0.0, "pending": 0})
            e["records"] += 1
            e["people"].add(b["beneficiary_id"])
            if b["status"] in C.RECEIVED_STATUSES:
                e["received"] += 1
                e["received_people"].add(b["beneficiary_id"])
                e["value"] += b.get("amount") or 0
            elif b["status"] in ("Applied / Pending", "Approved but not received"):
                e["pending"] += 1
        res = []
        for e in out.values():
            e["people"] = len(e["people"])
            e["received_people"] = len(e["received_people"])
            res.append(e)
        return sorted(res, key=lambda e: (-e["records"], e["name"]))

    person = {p["id"]: p for p in people}
    return {
        "scheme": group(lambda b: b["scheme"], benefits),
        "institution": group(lambda b: b["institution"], benefits),
        "sector": group(lambda b: " / ".join(x for x in (b["sector"], b["level"]) if x), benefits),
        "category": group(lambda b: b["category"], benefits),
        "nature": group(lambda b: b["nature"], benefits),
        "status": group(lambda b: b["status"], benefits),
        "district": group(lambda b: person[b["beneficiary_id"]]["district"], benefits),
        "occupation": group(lambda b: person[b["beneficiary_id"]]["occupation"], benefits),
        "gender": group(lambda b: person[b["beneficiary_id"]]["gender"], benefits),
        "multiple": sorted((p for p in people if p["n_received"] > 1),
                           key=lambda p: (-p["n_received"], p["name"])),
    }


COVERAGE_TABLES = [
    ("scheme", "Scheme-wise coverage", "Scheme / project / programme"),
    ("institution", "Institution-wise coverage", "Department / institution"),
    ("sector", "Government / Non-Government / CSR", "Type of support"),
    ("category", "By category of benefit", "Category of benefit"),
    ("nature", "By nature of support", "Nature of support"),
    ("status", "By application / delivery status", "Status"),
    ("district", "District-wise coverage", "District"),
    ("occupation", "By occupation", "Occupation"),
    ("gender", "By gender", "Gender"),
]


def can_change_person(p):
    if not is_staff() or is_protected(p.get("created_by")):
        return False
    return is_admin() or role() == C.APPROVER or p.get("created_by") == session.get("username")


def can_change_benefit(b):
    return can_change_person(b)


def get_person_or_404(person_id):
    people, _ = beneficiary_data()
    p = next((p for p in people if p["id"] == person_id), None)
    if not p:
        abort(404)
    return p


def parse_person_form(f):
    errors = []
    v = {k: " ".join(f.get(k, "").split())[:200] for k in
         ("reg_no", "name", "gender", "phone", "district", "block", "gp", "village",
          "occupation", "membership_other")}
    v["remarks"] = f.get("remarks", "").strip()[:3000]
    if not v["name"]:
        errors.append("Please enter the name of the beneficiary.")
    age = f.get("age", "").strip()
    v["age"] = None
    if age:
        if age.isdigit() and 0 < int(age) < 120:
            v["age"] = int(age)
        else:
            errors.append("Please enter the age in years (a number).")
    if v["gender"] not in C.GENDERS:
        v["gender"] = ""
    if v["district"] not in C.DISTRICTS:
        v["district"] = ""
        errors.append("Please select the District.")
    if v["occupation"] not in C.OCCUPATIONS:
        v["occupation"] = ""
        errors.append("Please select the primary occupation.")
    v["memberships"] = [m for m in C.COLLECTIVES if m in f.getlist("memberships")]
    return v, errors


def possible_duplicates(v, exclude_id=None):
    """(blocking, similar): the same registration number blocks; the same
    name in the same village, or the same phone number, needs a tick."""
    people, _ = beneficiary_data()
    blocking, similar = [], []
    for p in people:
        if p["id"] == exclude_id:
            continue
        if v["reg_no"] and _norm(p["reg_no"]) == _norm(v["reg_no"]):
            blocking.append(p)
        elif ((_norm(p["name"]) == _norm(v["name"])
               and _norm(p["village"]) == _norm(v["village"]) and p["district"] == v["district"])
              or (v["phone"] and p["phone"]
                  and p["phone"].replace(" ", "")[-10:] == v["phone"].replace(" ", "")[-10:])):
            similar.append(p)
    return blocking, similar


@app.route("/beneficiaries")
@staff_required
def beneficiaries():
    view = request.args.get("view", "people")
    if view not in ("people", "benefits", "coverage"):
        view = "people"
    try:
        people, benefits = beneficiary_data()
    except StoreError as e:
        flash(str(e), "error")
        people, benefits = [], []
    ppl, bens = filter_beneficiaries(people, benefits, request.args)
    args = {k: v for k, v in request.args.items() if v and k != "view"}
    schemes = sorted({b["scheme"] for b in benefits if b["scheme"]}, key=str.lower)
    return render_template("beneficiaries.html", view=view, people=ppl, benefits=bens,
                           total_people=len(people), totals=welfare_totals(ppl, bens),
                           cov=coverage(ppl, bens) if view == "coverage" else None,
                           f=request.args, args=args, schemes=schemes,
                           filtered=bool(args), places=place_suggestions())


@app.route("/beneficiaries/new", methods=["GET", "POST"])
@staff_required
def beneficiary_new():
    if request.method == "GET":
        return render_template("beneficiary_form.html", person=None, V={},
                               places=place_suggestions())
    v, errors = parse_person_form(request.form)
    similar = []
    try:
        if not errors:
            blocking, similar = possible_duplicates(v)
            for p in blocking:
                errors.append(f"Registration number {v['reg_no']} is already used by "
                              f"{p['code']} {p['name']}. Add the benefit to that person instead.")
            if similar and request.form.get("confirm_new") != "1":
                errors.append("A similar person is already in the database. Check the list "
                              "below; if this is a different person, tick the box and save again.")
    except StoreError as e:
        errors.append(str(e))
    if errors:
        for e in errors:
            flash(e, "error")
        return render_template("beneficiary_form.html", person=None, V=v, similar=similar,
                               places=place_suggestions())
    v.update(created_by=session.get("username"), created_by_name=session.get("display_name"),
             history=[history_entry("Added")])
    try:
        new_id = store.save_row("beneficiaries", v)
    except StoreError as e:
        flash(str(e), "error")
        return render_template("beneficiary_form.html", person=None, V=v,
                               places=place_suggestions())
    flash(f"Beneficiary added with ID {C.BENEFICIARY_PREFIX}{new_id:05d}. "
          f"Now add the benefits this person received or applied for.")
    return redirect(url_for("beneficiary_view", person_id=new_id))


@app.route("/beneficiaries/<int:person_id>")
@staff_required
def beneficiary_view(person_id):
    try:
        p = get_person_or_404(person_id)
    except StoreError as e:
        flash(str(e), "error")
        return redirect(url_for("beneficiaries"))
    return render_template("beneficiary.html", p=p, can_change=can_change_person(p),
                           can_change_benefit=can_change_benefit)


@app.route("/beneficiaries/<int:person_id>/edit", methods=["GET", "POST"])
@staff_required
def beneficiary_edit(person_id):
    try:
        p = get_person_or_404(person_id)
    except StoreError as e:
        flash(str(e), "error")
        return redirect(url_for("beneficiaries"))
    if not can_change_person(p):
        flash("Only the person who added this beneficiary, an Approver or an Admin can change it.",
              "error")
        return redirect(url_for("beneficiary_view", person_id=person_id))
    if request.method == "GET":
        return render_template("beneficiary_form.html", person=p, V=p, places=place_suggestions())
    v, errors = parse_person_form(request.form)
    similar = []
    if not errors:
        blocking, similar = possible_duplicates(v, exclude_id=person_id)
        for o in blocking:
            errors.append(f"Registration number {v['reg_no']} is already used by "
                          f"{o['code']} {o['name']}.")
        if similar and request.form.get("confirm_new") != "1":
            errors.append("A similar person is already in the database. Check the list below; "
                          "if this is a different person, tick the box and save again.")
    if errors:
        for e in errors:
            flash(e, "error")
        return render_template("beneficiary_form.html", person=p, V={**p, **v}, similar=similar,
                               places=place_suggestions())
    changed = [k for k in BEN_PROFILE_FIELDS if (v.get(k) or None) != (p.get(k) or None)]
    v["history"] = list(p.get("history") or []) + [history_entry("Edited", "", changed)]
    try:
        store.save_row("beneficiaries", v, person_id)
    except StoreError as e:
        flash(str(e), "error")
        return redirect(url_for("beneficiary_edit", person_id=person_id))
    flash("Changes saved.")
    return redirect(url_for("beneficiary_view", person_id=person_id))


@app.route("/beneficiaries/<int:person_id>/delete", methods=["POST"])
@staff_required
def beneficiary_delete(person_id):
    try:
        p = get_person_or_404(person_id)
    except StoreError as e:
        flash(str(e), "error")
        return redirect(url_for("beneficiaries"))
    if not is_admin() or is_protected(p.get("created_by")):
        flash("Only an Admin can delete a beneficiary.", "error")
        return redirect(url_for("beneficiary_view", person_id=person_id))
    try:
        store.delete_row("beneficiaries", person_id)
    except StoreError as e:
        flash(str(e), "error")
        return redirect(url_for("beneficiary_view", person_id=person_id))
    flash(f"{p['code']} {p['name']} and their {p['n_benefits']} benefit records were deleted.")
    return redirect(url_for("beneficiaries"))


def parse_benefit_form(f, files, existing=None):
    errors = []
    v = {k: " ".join(f.get(k, "").split())[:300] for k in
         ("institution", "scheme", "sector", "level", "category", "nature", "quantity",
          "status", "verification", "verified_by")}
    v["remarks"] = f.get("remarks", "").strip()[:3000]
    for k, opts in (("sector", C.BENEFIT_SECTORS), ("level", C.BENEFIT_LEVELS),
                    ("category", C.BENEFIT_CATEGORIES), ("nature", C.BENEFIT_NATURES),
                    ("status", C.BENEFIT_STATUSES), ("verification", C.VERIFICATION_STATUSES)):
        if v[k] not in opts:
            v[k] = ""
    if not v["scheme"] and not v["institution"]:
        errors.append("Please enter the scheme / programme name or the institution.")
    if not v["status"]:
        errors.append("Please select the application / delivery status.")
    amount = f.get("amount", "").strip()
    v["amount"] = None
    if amount:
        n = number_text(amount)
        if n is None:
            errors.append("Please enter the amount as a number (₹).")
        else:
            v["amount"] = float(n)
    for k in ("applied_date", "benefit_date", "verified_on"):
        d = f.get(k, "").strip()
        v[k] = ""
        if d:
            if A.parse_day(d):
                v[k] = d[:10]
            else:
                errors.append("Please enter a valid date.")
    if v["status"] in C.RECEIVED_STATUSES and not v["benefit_date"]:
        errors.append("Please enter the date the benefit was received.")
    uploads = []
    for dt in C.BENEFIT_DOC_TYPES:
        for fs in files.getlist(f"files_{dt['key']}"):
            if fs and fs.filename:
                uploads.append((dt["key"], fs))
    kept = []
    if existing:
        keep = set(f.getlist("keep_file"))
        kept = [a for i, a in enumerate(existing.get("attachments") or []) if f"a{i}" in keep]
    if len(kept) + len(uploads) > C.MAX_ATTACHMENTS:
        errors.append(f"A benefit record can have at most {C.MAX_ATTACHMENTS} files.")
    for _, fs in uploads:
        ext = fs.filename.rsplit(".", 1)[-1].lower() if "." in fs.filename else ""
        if ext not in C.ALLOWED_EXTENSIONS:
            errors.append(f"File type not allowed: {fs.filename}")
    v["attachments"] = kept
    return v, uploads, errors


@app.route("/beneficiaries/<int:person_id>/benefit/new", methods=["GET", "POST"])
@staff_required
def benefit_new(person_id):
    try:
        p = get_person_or_404(person_id)
        _, benefits = beneficiary_data()
    except StoreError as e:
        flash(str(e), "error")
        return redirect(url_for("beneficiaries"))
    known = benefit_suggestions(benefits)
    if request.method == "GET":
        return render_template("benefit_form.html", p=p, b=None, V={}, known=known)
    v, uploads, errors = parse_benefit_form(request.form, request.files)
    if errors:
        for e in errors:
            flash(e, "error")
        return render_template("benefit_form.html", p=p, b=None, V=v, known=known)
    try:
        v["attachments"] = save_uploads(uploads)
        v.update(beneficiary_id=person_id, created_by=session.get("username"),
                 created_by_name=session.get("display_name"), history=[history_entry("Added")])
        store.save_row("benefits", v)
    except StoreError as e:
        flash(str(e), "error")
        return render_template("benefit_form.html", p=p, b=None, V=v, known=known)
    flash("Benefit record added.")
    return redirect(url_for("beneficiary_view", person_id=person_id))


def get_benefit_or_404(benefit_id):
    _, benefits = beneficiary_data()
    b = next((b for b in benefits if b["id"] == benefit_id), None)
    if not b:
        abort(404)
    return b


def benefit_suggestions(benefits):
    """Scheme and institution names used before, so the spelling stays the same."""
    return {"scheme": sorted({b["scheme"] for b in benefits if b["scheme"]}, key=str.lower),
            "institution": sorted({b["institution"] for b in benefits if b["institution"]},
                                  key=str.lower)}


@app.route("/benefits/<int:benefit_id>/edit", methods=["GET", "POST"])
@staff_required
def benefit_edit(benefit_id):
    try:
        b = get_benefit_or_404(benefit_id)
        _, benefits = beneficiary_data()
    except StoreError as e:
        flash(str(e), "error")
        return redirect(url_for("beneficiaries"))
    p = b["person"]
    if not can_change_benefit(b):
        flash("Only the person who added this record, an Approver or an Admin can change it.",
              "error")
        return redirect(url_for("beneficiary_view", person_id=p["id"]))
    known = benefit_suggestions(benefits)
    if request.method == "GET":
        return render_template("benefit_form.html", p=p, b=b, V=b, known=known)
    v, uploads, errors = parse_benefit_form(request.form, request.files, existing=b)
    if errors:
        for e in errors:
            flash(e, "error")
        return render_template("benefit_form.html", p=p, b=b, V={**b, **v}, known=known)
    try:
        v["attachments"] = v["attachments"] + save_uploads(uploads)
        changed = [k for k in BENEFIT_FIELDS + ("attachments",)
                   if (v.get(k) or None) != (b.get(k) or None)]
        v["history"] = list(b.get("history") or []) + [history_entry("Edited", "", changed)]
        store.save_row("benefits", v, benefit_id)
    except StoreError as e:
        flash(str(e), "error")
        return redirect(url_for("benefit_edit", benefit_id=benefit_id))
    flash("Changes saved.")
    return redirect(url_for("beneficiary_view", person_id=p["id"]))


@app.route("/benefits/<int:benefit_id>/delete", methods=["POST"])
@staff_required
def benefit_delete(benefit_id):
    try:
        b = get_benefit_or_404(benefit_id)
    except StoreError as e:
        flash(str(e), "error")
        return redirect(url_for("beneficiaries"))
    pid = b["person"]["id"]
    if not (is_admin() or (b.get("created_by") == session.get("username")
                           and not is_protected(b.get("created_by")))):
        flash("Only the person who added this record, or an Admin, can delete it.", "error")
        return redirect(url_for("beneficiary_view", person_id=pid))
    try:
        store.delete_row("benefits", benefit_id)
        flash("Benefit record deleted.")
    except StoreError as e:
        flash(str(e), "error")
    return redirect(url_for("beneficiary_view", person_id=pid))


def _d(v):
    day = A.parse_day(v)
    return day.strftime("%d %b %Y") if day else ""


def _money(v):
    return table_export.money(v) if v not in (None, "") else ""


def person_row(p):
    return [p["code"], p["reg_no"], p["name"], p.get("age") or "", p["gender"], p["phone"],
            p["district"], p["block"], p["gp"], p["village"], p["occupation"],
            ", ".join(p["memberships"] + ([p["membership_other"]] if p["membership_other"] else [])),
            p["n_benefits"], p["n_received"], _money(p["received_value"])]


PERSON_HEADERS = ["Beneficiary ID", "Registration no.", "Name", "Age", "Gender", "Contact no.",
                  "District", "Block", "GP", "Village", "Primary occupation", "Collectives",
                  "Benefit records", "Benefits received", "Value received (Rs)"]


def benefit_row(b):
    p = b["person"]
    return [b["id"], p["code"], p["name"], p["district"], p["village"], b["institution"],
            b["scheme"], b["sector"], b["level"], b["category"], b["nature"],
            _money(b.get("amount")), b["quantity"], _d(b["applied_date"]), _d(b["benefit_date"]),
            b["status"], b["verification"], b["verified_by"], _d(b["verified_on"]),
            len(b["attachments"]), b["remarks"]]


BENEFIT_HEADERS = ["Record no.", "Beneficiary ID", "Name", "District", "Village",
                   "Department / institution", "Scheme / programme", "Govt. / Non-Govt. / CSR",
                   "Central / State / Other", "Category of benefit", "Nature of support",
                   "Amount / value (Rs)", "Quantity / material", "Date applied", "Date received",
                   "Status", "Verification", "Verified by", "Verified on", "Files", "Remarks"]


def coverage_section(name, label, rows):
    return {"name": name,
            "headers": [label, "Records", "Unique beneficiaries", "Received", "People who received",
                        "Pending", "Value received (Rs)"],
            "rows": [[e["name"], e["records"], e["people"], e["received"], e["received_people"],
                      e["pending"], _money(e["value"])] for e in rows],
            "widths": [40, 10, 14, 10, 14, 10, 16]}


@app.route("/beneficiaries/download/<fmt>")
@staff_required
def beneficiaries_download(fmt):
    if fmt not in table_export.MIMETYPES:
        abort(404)
    if not download_allowed():
        return redirect(url_for("beneficiaries"))
    try:
        people, benefits = beneficiary_data()
    except StoreError as e:
        flash(str(e), "error")
        return redirect(url_for("beneficiaries"))
    one = request.args.get("id", "")
    if one.isdigit():
        ppl = [p for p in people if p["id"] == int(one)]
        bens = [b for b in benefits if b["beneficiary_id"] == int(one)]
        if not ppl:
            abort(404)
        subtitle = f"{ppl[0]['code']} {ppl[0]['name']}"
    else:
        ppl, bens = filter_beneficiaries(people, benefits, request.args)
        subtitle = filter_text(request.args)
    tot = welfare_totals(ppl, bens)
    cov = coverage(ppl, bens)
    title = f"{C.SYSTEM_NAME} – Beneficiary & Welfare Support"
    summary = [("Unique beneficiaries", tot["people"]), ("Benefit records", tot["records"]),
               ("Benefits received", tot["received"]),
               ("People with 2+ benefits", tot["multiple"]),
               ("Value received (Rs)", _money(tot["value"]))]
    multiple = {"name": "Beneficiaries with multiple benefits",
                "headers": ["Beneficiary ID", "Name", "District", "Village", "Benefits received",
                            "Value received (Rs)", "Schemes"],
                "rows": [[p["code"], p["name"], p["district"], p["village"], p["n_received"],
                          _money(p["received_value"]),
                          "; ".join(dict.fromkeys(b["scheme"] or b["institution"]
                                                  for b in p["benefits"]
                                                  if b["status"] in C.RECEIVED_STATUSES))]
                         for p in cov["multiple"]],
                "widths": [14, 26, 18, 18, 12, 16, 60]}
    people_sec = {"name": "Beneficiaries", "headers": PERSON_HEADERS,
                  "rows": [person_row(p) for p in ppl],
                  "widths": [13, 16, 24, 6, 9, 14, 18, 14, 14, 16, 16, 20, 9, 9, 14]}
    benefit_sec = {"name": "Benefit records", "headers": BENEFIT_HEADERS,
                   "rows": [benefit_row(b) for b in bens],
                   "widths": [8, 13, 22, 16, 16, 24, 26, 14, 16, 18, 16, 13, 16, 12, 12, 18, 16,
                              14, 12, 6, 30]}
    cov_secs = [coverage_section(n, lbl, cov[k]) for k, n, lbl in COVERAGE_TABLES]
    if fmt == "xlsx":
        summary_sec = {"name": "Summary", "headers": ["Measure", "Value"],
                       "rows": [[k, v] for k, v in summary], "widths": [34, 18]}
        buf = table_export.to_xlsx(title, subtitle, [summary_sec, people_sec, benefit_sec,
                                                     multiple] + cov_secs)
    else:
        # PDF: the columns that fit on a landscape page
        pick = lambda sec, cols, widths: {   # noqa: E731
            "name": sec["name"], "headers": [sec["headers"][i] for i in cols],
            "rows": [[r[i] for i in cols] for r in sec["rows"]], "widths": widths}
        sections = [pick(people_sec, [0, 2, 3, 4, 6, 7, 9, 10, 11, 13, 14],
                         [11, 22, 5, 8, 16, 13, 15, 14, 16, 9, 12])]
        sections.append(pick(benefit_sec, [1, 2, 5, 6, 7, 9, 10, 11, 14, 15, 16],
                             [11, 17, 19, 20, 14, 15, 12, 11, 11, 15, 14]))
        if multiple["rows"]:
            sections.append(multiple)
        sections += [s for s in cov_secs if s["rows"]] if not one.isdigit() else []
        buf = table_export.to_pdf(title, subtitle, sections, summary)
    stem = f"DISHA_Beneficiary_{ppl[0]['code']}" if one.isdigit() else "DISHA_Beneficiaries"
    return send_file(buf, mimetype=table_export.MIMETYPES[fmt], as_attachment=True,
                     download_name=f"{stem}_{date.today():%Y%m%d}.{fmt}")


# ─────────────────────────────────────────────
# Files, health and API
# ─────────────────────────────────────────────
# The Media page shows many photos at once and each one is checked here, so
# the list of reports is kept for a few seconds instead of read every time.
_FILE_CHECK_CACHE = {"at": 0.0, "reports": None, "library": None, "benefits": None}
FILE_CHECK_SECONDS = 30


def _cached(key, loader, fresh=False):
    c = _FILE_CHECK_CACHE
    if fresh or c[key] is None or time.time() - c.get(key + "_at", 0) > FILE_CHECK_SECONDS:
        c[key] = loader()
        c[key + "_at"] = time.time()
    return c[key]


def _found(key, loader, match):
    """Look in the kept list; if not there, read again (a file added a
    moment ago must open at once)."""
    try:
        if match(_cached(key, loader)):
            return True
        return match(_cached(key, loader, fresh=True))
    except StoreError:
        return False


def file_in_visible_report(path):
    return _found("reports", store.all_reports, lambda reports: any(
        f.get("path") == path and can_view(r) for r in reports
        for f in (r.get("attachments") or []) + (r.get("archive_refs") or [])))


def file_in_benefits(path):
    """Benefit documents: logged-in staff only."""
    if not is_staff():
        return False
    return _found("benefits", lambda: store.list_rows("benefits"), lambda rows: any(
        f.get("path") == path for b in rows for f in b.get("attachments") or []))


def file_in_library(path):
    return _found("library", store.list_library, lambda items: any(
        f.get("path") == path for it in items for f in it.get("attachments") or []))


@app.route("/files/<path:path>")
@login_required
def uploaded_file(path):
    if is_guest() and not settings().get("guest_see_attachments", True):
        abort(403)
    # Only files that belong to a report this user can see, or to a Case
    # Study / Govt. Scheme / News & Media entry
    if not (file_in_visible_report(path) or file_in_library(path) or file_in_benefits(path)):
        abort(404)
    if b2.ENABLED:
        # Private bucket: a signed link that stops working after 10 minutes
        return redirect(b2.signed_url(b2.ATTACHMENT_PREFIX + path, request.args.get("name")))
    return send_from_directory(store.LOCAL_UPLOAD_DIR, path)


@app.route("/health")
def health():
    return jsonify({"status": "ok", "backend": store.BACKEND,
                    "file_storage": store.FILE_STORAGE,
                    "database_locked": store.BACKEND == "supabase" and not store.INSECURE_KEY})


# ─────────────────────────────────────────────
# Backup and restore (Admin only)
# ─────────────────────────────────────────────
def admin_only(view):
    @wraps(view)
    @staff_required
    def wrapped(*a, **kw):
        if not is_admin():
            flash("Only the Admin can use Backup & Restore.", "error")
            return redirect(url_for("dashboard"))
        return view(*a, **kw)
    return wrapped


@app.route("/admin/backup")
@admin_only
def backup_page():
    backups, to_migrate = [], 0
    try:
        backups = backup.list_backups()
    except StoreError as e:
        flash(str(e), "error")
    reset_users = []
    if is_super_admin() and data_reset_allowed():
        try:
            reset_users = [u for u in store.list_users() if u["role"] != C.SUPER_ADMIN
                           and u["username"] != session.get("username")]
        except StoreError as e:
            flash(str(e), "error")
    if b2.ENABLED and store.BACKEND == "supabase":
        try:
            to_migrate = store.files_to_migrate(store.all_reports())
        except StoreError as e:
            flash(str(e), "error")
    return render_template("backup.html", backups=backups, b2_enabled=b2.ENABLED,
                           can_restore=is_super_admin() or can_grant_super_admin(),
                           can_reset=is_super_admin(), reset_allowed=data_reset_allowed(),
                           reset_users=reset_users,
                           to_migrate=to_migrate, keep_days=backup.KEEP_DAYS,
                           cron_ready=bool(os.environ.get("CRON_SECRET")))


@app.route("/admin/backup/now", methods=["POST"])
@admin_only
def backup_now():
    try:
        name, counts = backup.save_to_b2()
        flash(f"Backup saved: {name} ({counts['reports']} reports, {counts['app_users']} users).")
    except StoreError as e:
        flash(str(e), "error")
    return redirect(url_for("backup_page"))


@app.route("/admin/backup/download")
@admin_only
def backup_download():
    """A fresh backup straight to the Admin's computer."""
    try:
        name, data, _ = backup.build()
    except StoreError as e:
        flash(str(e), "error")
        return redirect(url_for("backup_page"))
    return send_file(io.BytesIO(data), mimetype="application/gzip",
                     as_attachment=True, download_name=name)


@app.route("/admin/backup/file/<name>")
@admin_only
def backup_file(name):
    try:
        data = backup.load_from_b2(name)
    except StoreError as e:
        flash(str(e), "error")
        return redirect(url_for("backup_page"))
    return send_file(io.BytesIO(data), mimetype="application/gzip",
                     as_attachment=True, download_name=name)


@app.route("/admin/restore", methods=["POST"])
@admin_only
def restore():
    f = request.form
    if not is_super_admin() and not can_grant_super_admin():
        # A restore replaces every account, so it could undo a Super Admin
        flash("Only a Super Admin can restore a backup.", "error")
        return redirect(url_for("backup_page"))
    if f.get("confirm", "").strip().upper() != "RESTORE":
        flash("Type RESTORE in the box to confirm. Nothing was changed.", "error")
        return redirect(url_for("backup_page"))
    try:
        upload = request.files.get("backup_file")
        if upload and upload.filename:
            data = upload.read()
        elif f.get("name"):
            data = backup.load_from_b2(f["name"])
        else:
            raise StoreError("Choose a backup to restore.")
        counts, safety = backup.restore(backup.parse(data))
    except StoreError as e:
        flash(str(e), "error")
        return redirect(url_for("backup_page"))
    msg = (f"Restore complete: {counts.get('reports', 0)} reports and "
           f"{counts.get('app_users', 0)} users are now in the system.")
    if safety:
        msg += f" The data from before the restore was saved as {safety}."
    flash(msg)
    restored_users = store.list_users()
    if restored_users and not any(u["username"] == session.get("username") for u in restored_users):
        session.clear()
        flash("Your account is not in the restored data. Log in with an account from the backup.")
        return redirect(url_for("login"))
    return redirect(url_for("backup_page"))


def data_reset_allowed():
    """The "Start fresh" button works only while ALLOW_DATA_RESET=true is set
    in Render, so real data cannot be wiped by a mistaken click."""
    return os.environ.get("ALLOW_DATA_RESET", "").strip().lower() in ("true", "1", "yes", "on")


@app.route("/admin/reset", methods=["POST"])
@admin_only
def reset_data():
    """Start fresh: remove all test reports, entries and accounts (Super Admin)."""
    f = request.form
    if not is_super_admin():
        flash("Only a Super Admin can remove all data.", "error")
        return redirect(url_for("backup_page"))
    if not data_reset_allowed():
        flash("Start fresh is locked to protect real data. Nothing was changed.", "error")
        return redirect(url_for("backup_page"))
    if f.get("confirm", "").strip().upper() != "DELETE ALL":
        flash("Type DELETE ALL in the box to confirm. Nothing was changed.", "error")
        return redirect(url_for("backup_page"))
    try:
        users_now = store.list_users()
        keep = {u["username"] for u in users_now if u["role"] == C.SUPER_ADMIN}
        keep |= set(f.getlist("keep_user"))
        keep.add(session.get("username"))
        removed, safety, files = backup.reset_data(keep, delete_files=f.get("delete_files") == "1")
    except StoreError as e:
        flash(str(e), "error")
        return redirect(url_for("backup_page"))
    msg = (f"Fresh start done: removed {removed['reports']} reports, "
           f"{removed['library_items']} Case Study / Scheme / News / Outcome entries, "
           f"{removed.get('beneficiaries', 0)} beneficiaries and "
           f"{removed['app_users']} user accounts.")
    if files:
        msg += f" {files} uploaded files were deleted."
    if safety:
        msg += f" The old data was saved as {safety} (use Restore to bring it back)."
    flash(msg)
    return redirect(url_for("backup_page"))


@app.route("/admin/migrate-files", methods=["POST"])
@admin_only
def migrate_files():
    try:
        copied, remaining, errors = store.migrate_files_to_b2()
    except StoreError as e:
        flash(str(e), "error")
        return redirect(url_for("backup_page"))
    for e in errors[:5]:
        flash(f"Could not copy {e}", "error")
    if remaining:
        flash(f"Copied {copied} files to Backblaze B2. {remaining} still to go: "
              f"press the button again.")
    else:
        flash(f"Copied {copied} files. All attachments are now stored in Backblaze B2.")
    return redirect(url_for("backup_page"))


@app.route("/cron/nightly", methods=["POST"])
def cron_nightly():
    """Called once a night by the GitHub Action (.github/workflows/nightly-backup.yml).

    Saves a backup to B2. Reading the database also keeps the free
    Supabase project from pausing.
    """
    secret = os.environ.get("CRON_SECRET", "")
    given = request.headers.get("X-Cron-Secret", "")
    if not secret or not hmac.compare_digest(secret, given):
        abort(403)
    try:
        name, counts = backup.save_to_b2()
    except StoreError as e:
        return jsonify({"status": "error", "error": str(e)}), 500
    return jsonify({"status": "ok", "backup": name, "counts": counts})


@app.route("/api/reports")
@login_required
def api_reports():
    return jsonify(A.filter_reports(load_reports(), **A.read_filters(request.args)))


@app.route("/api/reports/<int:report_id>/translate")
@login_required
def api_translate(report_id):
    """The report's free text in the language the user picked (client review
    18.11.2026). Translated once per language and saved on the report."""
    lang = request.args.get("lang", "")
    if lang not in TR.LANGS:
        return jsonify({"ok": False, "error": "Unknown language."}), 400
    if not TR.ENABLED:
        return jsonify({"ok": False, "off": True})
    try:
        r = store.get_report(report_id)
    except StoreError:
        return jsonify({"ok": False, "error": "Could not read the report."})
    if not r or not can_view(r):
        return jsonify({"ok": False, "error": "Not found."}), 404
    texts = TR.report_texts(r, C.ACTIVITY_FIELDS.get(r.get("activity"), []))
    if not texts:
        return jsonify({"ok": True, "same": True, "fields": {}})
    stamp = TR.fingerprint(texts)
    saved = dict(r.get("translations") or {})
    hit = saved.get(lang)
    if not (isinstance(hit, dict) and hit.get("hash") == stamp):
        try:
            fields, source = TR.translate(texts, lang)
        except TR.TranslateError as e:
            return jsonify({"ok": False, "error": str(e)})
        hit = {"hash": stamp, "fields": fields, "source": source, "at": store.now_iso()}
        # Keep only translations of the current text
        saved = {k: v for k, v in saved.items()
                 if isinstance(v, dict) and v.get("hash") == stamp}
        saved[lang] = hit
        try:
            store.save_translations(report_id, saved)
        except StoreError:
            pass   # still show it; it is translated again next time
    same = hit.get("source") == lang
    return jsonify({"ok": True, "same": same, "source": hit.get("source", ""),
                    "source_name": TR.LANGS.get(hit.get("source"), hit.get("source", "")),
                    "fields": hit.get("fields", {})})


@app.route("/api/updates")
@login_required
def api_updates():
    """For the "New updates" notice. The cheap stamp is checked first; only
    when it moved do we work out whether anything this user can see changed."""
    try:
        stamp = store.change_stamp()
    except StoreError:
        return jsonify({"ok": False})
    if stamp == request.args.get("stamp"):
        return jsonify({"ok": True, "stamp": stamp, "fp": request.args.get("fp", "")})
    seen = sorted(f"{r['id']}:{r.get('status')}:{r.get('updated_at') or ''}:"
                  f"{len(r.get('comments') or [])}" for r in load_reports())
    fp = hashlib.sha1("|".join(seen).encode()).hexdigest()[:16]
    return jsonify({"ok": True, "stamp": stamp, "fp": fp})


@app.route("/api/check-duplicates", methods=["POST"])
@staff_required
def api_check_duplicates():
    """Called by the form just before submitting (files are not sent)."""
    f = request.form
    rtype = f.get("rtype", "daily")
    if rtype not in C.REPORT_TYPE_KEYS:
        return jsonify([])
    period, _extra, err = period_from_form(rtype, f)
    if err:
        return jsonify([])
    fields = {"rtype": rtype, "districts": f.getlist("districts") or [f.get("district", "")],
              "activity": f.get("activity", ""),
              "period": period, "village": " ".join(f.get("village", "").split())}
    exclude = f.get("report_id", type=int)
    return jsonify(duplicate_summary(find_duplicates(fields, exclude_id=exclude)))


@app.errorhandler(413)
def too_large(_e):
    flash(f"Upload too large. Each file can be up to {C.MAX_FILE_MB} MB, "
          f"{C.MAX_ATTACHMENTS} files per report.", "error")
    return redirect(url_for("submit"))


if __name__ == "__main__":
    app.run(debug=True)
