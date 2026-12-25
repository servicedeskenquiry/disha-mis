"""
Filtering and aggregation used by the dashboard, All Reports, analytics
and export. Works on plain report dicts from store.all_reports().
"""
from collections import Counter, OrderedDict
from datetime import date, datetime

import config as C


# ─────────────────────────────────────────────
# Dates and financial years
# ─────────────────────────────────────────────
def fy_of(d):
    return d.year if d.month >= 4 else d.year - 1


def fy_label(fy):
    return f"FY {fy}-{str(fy + 1)[-2:]}"


def current_fy(today=None):
    return fy_of(today or date.today())


def created_date(r):
    try:
        return datetime.fromisoformat(str(r.get("created_at"))[:19]).date()
    except (TypeError, ValueError):
        return None


def is_calendar(r):
    """Periods of reports entered since the client review of 18.11.2026
    follow the calendar year; `fy` then holds the calendar year. Older
    reports keep their April–March financial year."""
    return r.get("year_basis") == C.CALENDAR


def districts_of(r):
    """Every district a report covers (a report may cover several)."""
    ds = r.get("districts") or []
    if not ds and r.get("district"):
        ds = [r["district"]]
    return list(ds)


def in_district(r, district):
    return district in districts_of(r)


def districts_text(r):
    return ", ".join(districts_of(r))


def parse_day(value):
    try:
        return date.fromisoformat(str(value)[:10]) if value else None
    except ValueError:
        return None


def activity_month(r):
    """(year, month) the work in a report belongs to."""
    if r.get("rtype") == "daily" and r.get("activity_date"):
        d = date.fromisoformat(str(r["activity_date"])[:10])
        return d.year, d.month
    if r.get("rtype") == "monthly" and r.get("month") and r.get("fy"):
        m = int(r["month"])
        if is_calendar(r):
            return int(r["fy"]), m
        return (int(r["fy"]) if m >= 4 else int(r["fy"]) + 1), m
    rng = period_range(r)
    if rng:
        return rng[0].year, rng[0].month
    d = created_date(r)
    return (d.year, d.month) if d else (None, None)


def report_fy(r):
    if r.get("fy") and not is_calendar(r):
        return int(r["fy"])
    y, m = activity_month(r)
    return fy_of(date(y, m, 1)) if y else None


def report_year(r):
    """Calendar year (January–December) the work in a report belongs to."""
    return activity_month(r)[0]


def available_years(reports, today=None):
    """Calendar years that have reports, plus the current year, newest first."""
    years = {report_year(r) for r in reports if report_year(r)}
    years.add((today or date.today()).year)
    return sorted(years, reverse=True)


def month_axis(keys, year=None, cap=24, start=None, end=None):
    """Months for a chart: January–December of `year`; every month from
    `start` to `end` (dates, custom period); or (all years) every month from
    the first to the last one in `keys`, at most `cap` months.
    Returns ([(year, month)], labels)."""
    if start or end:
        keys = [k for k in keys if k and k[0]]
        first = (start.year, start.month) if start else (min(keys) if keys else (end.year, end.month))
        last = (end.year, end.month) if end else (max(keys) if keys else first)
        if not year and first[0] == last[0] and first[1] == 1 and last[1] == 12:
            year = first[0]
        else:
            y, m = first
            axis = []
            while (y, m) <= last:
                axis.append((y, m))
                y, m = (y + 1, 1) if m == 12 else (y, m + 1)
            axis = axis[-max(cap, 60):]
            return axis, [f"{C.MONTHS_SHORT[m - 1]} {str(y)[-2:]}" for y, m in axis]
    if year:
        axis = [(int(year), m) for m in range(1, 13)]
        return axis, list(C.MONTHS_SHORT)
    keys = [k for k in keys if k and k[0]]
    if not keys:
        y = date.today().year
        return [(y, m) for m in range(1, 13)], list(C.MONTHS_SHORT)
    (y, m), last = min(keys), max(keys)
    axis = []
    while (y, m) <= last:
        axis.append((y, m))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    axis = axis[-cap:]
    return axis, [f"{C.MONTHS_SHORT[m - 1]} {str(y)[-2:]}" for y, m in axis]


def is_activity(r):
    """A report that represents a field activity (not a consolidated summary)."""
    return r.get("activity") and r.get("activity") != C.CONSOLIDATED


# ─────────────────────────────────────────────
# Filters (shared by every page – tag filter works everywhere)
# ─────────────────────────────────────────────
FILTER_KEYS = ("rtype", "status", "district", "tag", "subject", "activity", "year", "fy",
               "month", "date_from", "date_to", "q")


def read_filters(args):
    """Filter values from the address bar. date_from / date_to (YYYY-MM-DD)
    give a custom period; a wrong date is ignored."""
    f = {k: (args.get(k) or "").strip() for k in FILTER_KEYS}
    for k in ("date_from", "date_to"):
        if f[k] and not parse_day(f[k]):
            f[k] = ""
    if f["date_from"] and f["date_to"] and f["date_from"] > f["date_to"]:
        f["date_from"], f["date_to"] = f["date_to"], f["date_from"]
    return {k: v for k, v in f.items() if v}


def date_range_of(filters):
    """(start, end) dates of a custom period, either may be None."""
    return parse_day(filters.get("date_from")), parse_day(filters.get("date_to"))


def in_range(r, start=None, end=None):
    """The report's date or period falls (at least partly) inside start–end."""
    if not start and not end:
        return True
    rng = period_range(r)
    if not rng:
        d = created_date(r)
        if not d:
            return False
        rng = (d, d)
    return not ((start and rng[1] < start) or (end and rng[0] > end))


def filter_reports(reports, rtype=None, status=None, district=None, tag=None,
                   activity=None, fy=None, month=None, q=None, approved_only=False,
                   subject=None, year=None, date_from=None, date_to=None):
    out = []
    ql = (q or "").lower()
    start, end = parse_day(date_from), parse_day(date_to)
    for r in reports:
        if approved_only and r.get("status") != "Approved":
            continue
        if rtype and r.get("rtype") != rtype:
            continue
        if status and r.get("status") != status:
            continue
        if district and not in_district(r, district):
            continue
        if tag and tag not in (r.get("tags") or []):
            continue
        if subject and subject not in (r.get("tag_paths") or r.get("tags") or []):
            continue
        if activity and r.get("activity") != activity:
            continue
        if year and str(report_year(r)) != str(year):
            continue
        if fy and str(report_fy(r)) != str(fy):
            continue
        if month and str(activity_month(r)[1]) != str(month):
            continue
        if (start or end) and not in_range(r, start, end):
            continue
        if ql:
            hay = districts_text(r) + " " + " ".join(str(r.get(k) or "") for k in
                           ("id", "district", "block", "gp", "village", "activity",
                            "period", "location", "source_channel", "description",
                            "remarks", "submitted_by")).lower()
            hay += " " + " ".join((r.get("tags") or []) + (r.get("tag_paths") or [])).lower()
            if ql not in hay:
                continue
        out.append(r)
    return out


def available_fys(reports, today=None):
    fys = {report_fy(r) for r in reports if report_fy(r)}
    fys.add(current_fy(today))
    return sorted(fys, reverse=True)


# ─────────────────────────────────────────────
# Dashboard
# ─────────────────────────────────────────────
def dashboard(reports, today=None, year=None, start=None, end=None):
    """Totals and charts. `year`: calendar year shown month by month
    (January–December); start/end: custom period; empty = all years."""
    today = today or date.today()
    status = Counter(r.get("status") for r in reports)
    this_month = [r for r in reports if activity_month(r) == (today.year, today.month)]
    total = len(reports)
    per_month = Counter(activity_month(r) for r in reports)
    axis, labels = month_axis(per_month.keys(), year, start=start, end=end)
    by_district = Counter(d for r in reports for d in districts_of(r))
    by_activity = Counter(r.get("activity") for r in reports if is_activity(r))
    return {
        "year": year,
        "total": total,
        "this_month": len(this_month),
        "pending": sum(status.get(s, 0) for s in C.REVIEW_STATUSES),
        "returned": sum(status.get(s, 0) for s in C.RETURNED_STATUSES),
        "approved": status.get("Approved", 0),
        "rejected": status.get("Rejected", 0),
        "approval_rate": round(100 * status.get("Approved", 0) / total) if total else 0,
        "active_districts": len(C.DISTRICTS),
        "reporting_districts": len({d for r in reports for d in districts_of(r)
                                    if d in C.DISTRICTS}),
        "charts": {
            "monthly": {"labels": labels, "data": [per_month.get(k, 0) for k in axis]},
            "status": {"labels": [C.STATUS_LABEL[s] for s in C.STATUSES],
                       "data": [status.get(s, 0) for s in C.STATUSES]},
            "district": {"labels": C.PERIODIC_DISTRICTS,
                         "data": [by_district.get(d, 0) for d in C.PERIODIC_DISTRICTS]},
            "activity": {"labels": C.ACTIVITY_NAMES,
                         "data": [by_activity.get(a, 0) for a in C.ACTIVITY_NAMES]},
        },
    }


# ─────────────────────────────────────────────
# All Reports › Dashboard
# ─────────────────────────────────────────────
def submission_overview(reports, year=None, month=None, start=None, end=None):
    """Reports submitted per month (or per day of one month of one year),
    by report type. Counted by submission date; empty year = all years;
    start/end: custom period."""
    import calendar
    dated = [(created_date(r), r) for r in reports]
    dated = [(d, r) for d, r in dated if d and (not year or d.year == int(year))
             and (not month or d.month == int(month))
             and (not start or d >= start) and (not end or d <= end)]
    if month and year:
        days = calendar.monthrange(int(year), int(month))[1]
        labels = [str(d) for d in range(1, days + 1)]
        index = {(int(year), int(month), d): d - 1 for d in range(1, days + 1)}
        key = lambda d: (d.year, d.month, d.day)   # noqa: E731
    else:
        axis, labels = month_axis({(d.year, d.month) for d, _ in dated}, year,
                                  start=start, end=end)
        index = {k: i for i, k in enumerate(axis)}
        key = lambda d: (d.year, d.month)   # noqa: E731
    series = {t: [0] * len(labels) for t in C.REPORT_TYPE_KEYS}
    by_activity = Counter()
    count = 0
    for d, r in dated:
        count += 1
        if is_activity(r):
            by_activity[r["activity"]] += 1
        i = index.get(key(d))
        if i is not None and r.get("rtype") in series:
            series[r["rtype"]][i] += 1
    by_type = Counter(r.get("rtype") for _, r in dated)
    return {
        "labels": labels,
        "datasets": [{"key": t["key"], "label": t["label"], "data": series[t["key"]]}
                     for t in C.REPORT_TYPES],
        "total": count,
        "by_type": {t: by_type.get(t, 0) for t in C.REPORT_TYPE_KEYS},
        "by_activity": [(a, by_activity.get(a, 0)) for a in C.ACTIVITY_NAMES],
    }


def district_progress(reports, district, year=None, start=None, end=None):
    """Month-wise activity progress for one district (or all if district is
    empty), for a calendar year (January–December), a custom period or all years."""
    acts = [r for r in reports if is_activity(r)
            and (not year or report_year(r) == int(year))
            and (not district or in_district(r, district))]
    axis, labels = month_axis({activity_month(r) for r in acts}, year, start=start, end=end)
    index = {k: i for i, k in enumerate(axis)}
    matrix = {a: [0] * len(axis) for a in C.ACTIVITY_NAMES}
    totals = Counter()
    participants = 0
    for r in acts:
        totals[r["activity"]] += 1
        i = index.get(activity_month(r))
        if r["activity"] in matrix and i is not None:
            matrix[r["activity"]][i] += 1
        participants += int(r.get("participants_total") or 0)
    monthly = [sum(matrix[a][i] for a in matrix) for i in range(len(axis))]
    return {
        "district": district,
        "year": year,
        "year_label": str(year) if year else "All years",
        "total": len(acts),
        "participants": participants,
        "labels": labels,
        "monthly": monthly,
        "by_activity": [(a, totals.get(a, 0)) for a in C.ACTIVITY_NAMES],
        "matrix": [{"activity": a, "data": matrix[a]} for a in C.ACTIVITY_NAMES],
    }


def district_matrix(reports, year=None):
    """Districts × activity types table for a calendar year (or all years)."""
    rows = []
    for d in C.PERIODIC_DISTRICTS:
        c = Counter(r["activity"] for r in reports
                    if is_activity(r) and in_district(r, d)
                    and (not year or report_year(r) == int(year)))
        rows.append({"district": d, "counts": [c.get(a, 0) for a in C.ACTIVITY_NAMES],
                     "total": sum(c.values())})
    totals = [sum(r["counts"][i] for r in rows) for i in range(len(C.ACTIVITY_NAMES))]
    return {"rows": rows, "totals": totals, "grand": sum(totals)}


def monthly_tracker(reports, year, today=None):
    """Due / Done grid of monthly reports: districts × January–December of a calendar year."""
    today = today or date.today()
    year = int(year)
    done = {}
    for r in reports:
        if r.get("rtype") == "monthly" and r.get("month"):
            y, m = activity_month(r)
            if y == year:
                for d in districts_of(r):
                    done.setdefault((d, m), r)
    rows = []
    for d in C.PERIODIC_DISTRICTS:
        cells = []
        for m in range(1, 13):
            r = done.get((d, m))
            if r:
                cells.append({"state": "done", "id": r["id"], "status": r.get("status")})
            elif (year, m) < (today.year, today.month):
                cells.append({"state": "due"})
            else:
                cells.append({"state": "upcoming"})
        rows.append({"district": d, "cells": cells,
                     "done": sum(c["state"] == "done" for c in cells),
                     "due": sum(c["state"] == "due" for c in cells)})
    return {"year": year, "labels": list(C.MONTHS_SHORT), "rows": rows}


# ─────────────────────────────────────────────
# Report linking: daily reports ↔ monthly / quarterly / half-yearly / annual
# ─────────────────────────────────────────────
def _add_months(y, m, n):
    m0 = m - 1 + n
    return y + m0 // 12, m0 % 12 + 1


def _month_end(y, m):
    ny, nm = _add_months(y, m, 1)
    return date.fromordinal(date(ny, nm, 1).toordinal() - 1)


def period_range(r):
    """(first day, last day) a report covers, or None if unknown."""
    try:
        if r.get("rtype") == "daily":
            d = date.fromisoformat(str(r.get("activity_date"))[:10])
            return d, d
        fy = int(r.get("fy"))
        if is_calendar(r):
            # Calendar year: Q1 = Jan–Mar, H1 = Jan–Jun, annual = Jan–Dec
            first, size = {"monthly": (int(r.get("month") or 0), 1),
                           "quarterly": (3 * (int(r.get("quarter") or 0) - 1) + 1, 3),
                           "halfyearly": (6 * (int(r.get("half") or 0) - 1) + 1, 6),
                           "annual": (1, 12)}[r["rtype"]]
            if not 1 <= first <= 12:
                return None
            ey, em = _add_months(fy, first, size - 1)
            return date(fy, first, 1), _month_end(ey, em)
        if r["rtype"] == "monthly":
            m = int(r["month"])
            y = fy if m >= 4 else fy + 1
            return date(y, m, 1), _month_end(y, m)
        if r["rtype"] == "quarterly":
            y, m = _add_months(fy, 4, 3 * (int(r["quarter"]) - 1))
            ey, em = _add_months(y, m, 2)
            return date(y, m, 1), _month_end(ey, em)
        if r["rtype"] == "halfyearly":
            y, m = _add_months(fy, 4, 6 * (int(r["half"]) - 1))
            ey, em = _add_months(y, m, 5)
            return date(y, m, 1), _month_end(ey, em)
        if r["rtype"] == "annual":
            return date(fy, 4, 1), date(fy + 1, 3, 31)
    except (TypeError, ValueError, KeyError):
        return None
    return None


def _covers(periodic, daily):
    """Head Office reports cover every district, a region report (South
    Bengal) the districts of that region; otherwise the two reports must
    share a district."""
    pd = set(districts_of(periodic))
    if C.HEAD_OFFICE in pd:
        return True
    for region in pd & set(C.REGIONS):
        pd |= set(C.REGIONS[region])
    return bool(pd & set(districts_of(daily)))


def linked_daily(periodic, reports):
    """Daily reports that fall inside a periodic report's period and district."""
    rng = period_range(periodic)
    if not rng or periodic.get("rtype") == "daily":
        return []
    out = []
    for r in reports:
        if r.get("rtype") != "daily" or not _covers(periodic, r):
            continue
        d = period_range(r)
        if d and rng[0] <= d[0] <= rng[1]:
            out.append(r)
    return sorted(out, key=lambda r: str(r.get("activity_date")), reverse=True)


def containing_periodic(daily, reports):
    """Monthly, quarterly, half-yearly and annual reports a daily report belongs to."""
    d = period_range(daily)
    if not d or daily.get("rtype") != "daily":
        return []
    order = {k: i for i, k in enumerate(C.REPORT_TYPE_KEYS)}
    out = []
    for r in reports:
        if r.get("rtype") == "daily" or not _covers(r, daily):
            continue
        rng = period_range(r)
        if rng and rng[0] <= d[0] <= rng[1]:
            out.append(r)
    return sorted(out, key=lambda r: (order.get(r["rtype"], 9), C.HEAD_OFFICE in districts_of(r)))


def link_summary(daily_reports):
    """Totals of linked daily reports (rejected ones left out)."""
    rs = [r for r in daily_reports if r.get("status") != "Rejected"]
    return {
        "count": len(rs),
        "approved": sum(1 for r in rs if r.get("status") == "Approved"),
        "participants": sum(int(r.get("participants_total") or 0) for r in rs),
        "by_activity": Counter(r.get("activity") for r in rs).most_common(),
        "by_issue": Counter(t for r in rs for t in (r.get("tags") or [])).most_common(),
    }


# ─────────────────────────────────────────────
# Issue tracking
# ─────────────────────────────────────────────
def sort_date(r):
    rng = period_range(r)
    return rng[0] if rng else (created_date(r) or date.min)


FOLLOWUP_REPLY = ("Awaiting reply", "No reply after deadline")


def needs_followup(r):
    """A follow-up is noted, or a letter/RTI is still waiting for a reply."""
    d = r.get("details") or {}
    return bool(d.get("followup") or d.get("referrals") or d.get("reply") in FOLLOWUP_REPLY)


def issue_overview(reports, issue_names):
    """One row per issue: activities, approved, districts, latest date, follow-ups."""
    rows = []
    names = list(issue_names) + sorted({t for r in reports for t in (r.get("tags") or [])}
                                       - set(issue_names))
    for name in names:
        rs = [r for r in reports if name in (r.get("tags") or [])]
        acts = [r for r in rs if is_activity(r)]
        latest = max((sort_date(r) for r in rs), default=None)
        rows.append({
            "issue": name, "in_list": name in issue_names, "total": len(rs),
            "activities": len(acts),
            "approved": sum(1 for r in rs if r.get("status") == "Approved"),
            "districts": len({d for r in rs for d in districts_of(r)}),
            "participants": sum(int(r.get("participants_total") or 0) for r in acts),
            "followups": sum(1 for r in rs if needs_followup(r)),
            "latest": latest if latest and latest != date.min else None,
        })
    return rows


def issue_detail(reports, path, subjects, year=None, start=None, end=None):
    """Everything tagged with an issue (or one of its subjects), for one
    calendar year, a custom period (start–end) or all time.

    subjects: [(path, label)] of the next level down, for the breakdown.
    """
    rs = [r for r in reports if path in (r.get("tag_paths") or r.get("tags") or [])]
    if year:
        rs = [r for r in rs if str(report_year(r)) == str(year)]
    if start or end:
        rs = [r for r in rs if in_range(r, start, end)]
    rs.sort(key=sort_date, reverse=True)
    acts = [r for r in rs if is_activity(r)]
    # Monthly volume: January–December of one year, the custom period, or
    # every month that has data (at most the last 24)
    counts = Counter((sort_date(r).year, sort_date(r).month) for r in acts)
    axis, labels = month_axis(counts.keys(), year, start=start, end=end)
    monthly = [counts.get(k, 0) for k in axis]
    timeline = OrderedDict()
    for r in rs:
        d = sort_date(r)
        timeline.setdefault(f"{C.MONTHS[d.month - 1]} {d.year}" if d != date.min else "—", []).append(r)
    by_activity = Counter(r.get("activity") for r in acts)
    by_district = Counter(d for r in rs for d in districts_of(r))
    status = Counter(r.get("status") for r in rs)
    return {
        "reports": rs, "total": len(rs), "activities": len(acts),
        "approved": status.get("Approved", 0),
        "pending": sum(status.get(s, 0) for s in C.REVIEW_STATUSES + C.RETURNED_STATUSES),
        "participants": sum(int(r.get("participants_total") or 0) for r in acts),
        "districts": len(by_district),
        "followups": [r for r in rs if needs_followup(r)],
        "timeline": timeline,
        "subjects": [(p, label, sum(1 for r in rs if p in (r.get("tag_paths") or [])))
                     for p, label in subjects],
        "charts": {
            "monthly": {"labels": labels, "data": monthly},
            "activity": {"labels": [a for a, _ in by_activity.most_common()],
                         "data": [n for _, n in by_activity.most_common()]},
            "district": {"labels": [d for d, _ in by_district.most_common()],
                         "data": [n for _, n in by_district.most_common()]},
            "status": {"labels": [C.STATUS_LABEL[s] for s in C.STATUSES],
                       "data": [status.get(s, 0) for s in C.STATUSES]},
        },
    }


# ─────────────────────────────────────────────
# Rejected reports, month by month (client review 18.11.2026)
# ─────────────────────────────────────────────
def _rejections(r):
    """Every rejection of a report: [(date, by, reason)], oldest first."""
    out = []
    for h in r.get("history") or []:
        if h.get("action") == "Rejected":
            try:
                d = datetime.fromisoformat(str(h.get("at"))[:19]).date()
            except (TypeError, ValueError):
                d = None
            out.append((d, h.get("by") or "", h.get("note") or ""))
    if not out and r.get("status") == "Rejected":
        # Rejected before the history was kept: use the last change
        d = created_date({"created_at": r.get("updated_at") or r.get("created_at")})
        reason = next((c.get("text") for c in reversed(r.get("comments") or [])
                       if c.get("kind") == "reject"), "")
        out.append((d, "", reason or ""))
    return out


def rejected_by_month(reports, ever=False, year=None, start=None, end=None):
    """Rejected reports grouped by the month they were (last) rejected, newest
    first. ever=False: only reports that are still rejected; ever=True: every
    rejection, also of reports corrected and resubmitted since."""
    rows = []
    for r in reports:
        if not ever and r.get("status") != "Rejected":
            continue
        rej = _rejections(r)
        if not rej:
            continue
        for d, by, reason in (rej if ever else rej[-1:]):
            if year and (not d or d.year != int(year)):
                continue
            if (start and (not d or d < start)) or (end and (not d or d > end)):
                continue
            rows.append({"report": r, "date": d, "by": by, "reason": reason})
    rows.sort(key=lambda x: (x["date"] or date.min, x["report"]["id"]), reverse=True)
    months = OrderedDict()
    for row in rows:
        d = row["date"]
        key = (d.year, d.month) if d else (0, 0)
        if key not in months:
            months[key] = {"label": f"{C.MONTHS[d.month - 1]} {d.year}" if d else "—",
                           "month": d.month if d else None, "year": d.year if d else None,
                           "rows": []}
        months[key]["rows"].append(row)
    return {"months": list(months.values()), "total": len(rows)}
