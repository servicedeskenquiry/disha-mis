"""
Full report downloads (Phase 6).

Every report can be downloaded as a complete, designed document in Word,
PDF or Excel: all the information that was submitted (place, activity
format, participants, issue tags, description, remarks), the review
(status, approval), comments and the edit history.

Attachments are not put inside the document. A report that has attachments
is downloaded as a ZIP file holding the document plus every attachment as a
separate file (photos, videos and PDFs stay as they are). A report without
attachments is downloaded as the plain document. Several reports at once
always come as one ZIP file with a folder per report.
"""
import os
import re
import tempfile
import time
import zipfile
from datetime import datetime
from io import BytesIO
from xml.sax.saxutils import escape

import config as C
import store
import tags as T

FULL_FORMATS = ("docx", "pdf", "xlsx")
LOGO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static", C.LOGO_FILE)

# Corporate colours (DISHA green)
GREEN = "1A7A4A"
GREEN_DARK = "0F4D2E"
GREEN_LIGHT = "E8F5EE"
GREY = "F4F6F5"
BORDER = "D4E4DA"
MUTED = "6B7F75"
STATUS_COLOURS = {"Approved": "1A7A4A", "Pending": "E67E00", "Query": "1A5FA8",
                  "Rejected": "C0392B", "Resubmitted": "7B2FA8"}

# Bulk downloads: attachments are added until one of these limits is reached
# (the rest are listed in READ_ME.txt and can be opened from the report page)
BULK_ATTACH_MAX_MB = 300
BULK_ATTACH_SECONDS = 75


# ─────────────────────────────────────────────
# Content shared by the three formats
# ─────────────────────────────────────────────
def _dt(value, with_time=False):
    if not value:
        return ""
    try:
        d = datetime.fromisoformat(str(value)[:19])
    except ValueError:
        return str(value)
    return d.strftime("%d %b %Y, %H:%M" if with_time else "%d %b %Y")


def _size(n):
    try:
        n = int(n or 0)
    except (TypeError, ValueError):
        return ""
    if not n:
        return ""
    return f"{n / 1024 / 1024:.1f} MB" if n >= 1024 * 1024 else f"{max(1, n // 1024)} KB"


def _safe(name, keep=80):
    name = re.sub(r"[^\w.\- ]+", "_", str(name or "file"), flags=re.UNICODE).strip(" ._") or "file"
    return name[-keep:]


def _kind(f):
    t = (f.get("type") or "").lower()
    ext = (f.get("name") or "").rsplit(".", 1)[-1].lower()
    if t.startswith("image/") or ext in C.IMAGE_EXTENSIONS:
        return "Photo"
    if t.startswith("video/") or ext in C.VIDEO_EXTENSIONS:
        return "Video"
    if "pdf" in t or ext == "pdf":
        return "PDF"
    return "Document"


def attachment_entries(r):
    """[(file record, name inside the ZIP)] for a report's attachments and
    the archive files it references (each stored file once)."""
    out, seen = [], set()
    cats = {c["key"]: c["label"] for c in C.ATTACHMENT_CATEGORIES}
    files = [(f, False) for f in r.get("attachments") or []] + \
            [(f, True) for f in r.get("archive_refs") or []]
    for f, is_ref in files:
        key = f.get("path") or f.get("url") or f.get("name")
        if not key or key in seen:
            continue
        seen.add(key)
        n = len(out) + 1
        zip_name = f"attachments/{n:02d}_{_safe(f.get('name'))}"
        out.append(({**f, "_ref": is_ref, "_cat": cats.get(f.get("category"), "")}, zip_name))
    return out


def content(r, zip_names=None):
    """Everything in a report, as labelled values in reading order."""
    zip_names = zip_names or {}
    status = r.get("status") or ""
    edits = [h for h in r.get("history") or [] if h.get("changes")]
    facts = [
        ("Report type", C.REPORT_TYPE_LABEL.get(r.get("rtype"), r.get("rtype") or "")),
        ("Report number", f"#{r.get('id')}"),
        ("Status", C.STATUS_LABEL.get(status, status)),
        ("Districts" if len(r.get("districts") or []) > 1 else "District",
         ", ".join(r.get("districts") or [r.get("district") or ""])),
        ("Date" if r.get("rtype") == "daily" else "Period", r.get("period") or ""),
        ("Activity type", r.get("activity") or ""),
        ("Block", r.get("block") or ""),
        ("Gram Panchayat (GP)", r.get("gp") or ""),
        ("Village", r.get("village") or ""),
        ("Venue", r.get("location") or ""),
        ("Source of information", r.get("source_channel") or ""),
        ("Submitted by", r.get("submitted_by") or ""),
        ("Submitted on", _dt(r.get("created_at"), True)),
    ]
    if r.get("approved_by"):
        facts += [("Approved by", r["approved_by"]), ("Approved on", _dt(r.get("approved_at"), True))]
    if edits:
        last = edits[-1]
        facts.append(("Last edited", f"{last.get('by') or ''} ({last.get('role') or ''}), "
                                     f"{_dt(last.get('at'), True)}"))
    facts = [(k, v) for k, v in facts if v]

    p = r.get("participants") or {}
    participants = []
    total = p.get("total") or r.get("participants_total") or 0
    if total:
        participants.append(("Total participants", total))
    participants += [(c["label"], p[c["key"]]) for c in C.PARTICIPANT_CATEGORIES if p.get(c["key"])]

    d = r.get("details") or {}
    fields = C.ACTIVITY_FIELDS.get(r.get("activity"), [])
    known = {f["key"] for f in fields}
    details = [(f["label"], d[f["key"]]) for f in fields if d.get(f["key"])]
    details += [(k.replace("_", " ").capitalize(), v) for k, v in d.items() if k not in known and v]

    attachments = []
    for i, (f, zname) in enumerate(attachment_entries(r), 1):
        attachments.append({
            "no": i, "name": f.get("name") or "", "category": f["_cat"],
            "kind": _kind(f), "size": _size(f.get("size")),
            "zip": zip_names.get(zname, zname),
            "from": f"from report #{f.get('report_id')}" if f["_ref"] and f.get("report_id") else "",
        })

    kinds = {"query": "Query", "reject": "Rejected", "resubmit": "Resubmitted", "approve": "Approved"}
    comments = [{"at": _dt(c.get("at"), True), "by": c.get("by") or "",
                 "role": c.get("role") or ("Guest" if c.get("guest") else ""),
                 "kind": kinds.get(c.get("kind"), "Comment"), "text": c.get("text") or ""}
                for c in r.get("comments") or []]
    history = [{"at": _dt(h.get("at"), True), "action": h.get("action") or "",
                "by": h.get("by") or "", "role": h.get("role") or "",
                "changes": ", ".join(C.FIELD_LABELS.get(k, k) for k in h.get("changes") or []),
                "note": h.get("note") or ""}
               for h in r.get("history") or []]
    return {
        "type": C.REPORT_TYPE_LABEL.get(r.get("rtype"), "Report"),
        "id": r.get("id"),
        "status": status,
        "status_label": C.STATUS_LABEL.get(status, status),
        "headline": r.get("activity") or "",
        "subline": " · ".join(x for x in (", ".join(r.get("districts") or [r.get("district") or ""]),
                                          r.get("period")) if x),
        "facts": facts,
        "participants": participants,
        "tags": T.leaf_paths(r.get("tag_paths") or r.get("tags") or []),
        "detail_title": f"Activity format: {r.get('activity')}" if details else "",
        "details": details,
        "description": r.get("description") or "",
        "remarks": r.get("remarks") or "",
        "attachments": attachments,
        "comments": comments,
        "history": history,
    }


def _generated(by):
    s = f"Generated on {datetime.now():%d %b %Y, %H:%M}"
    return s + (f" by {by}" if by else "")


# ─────────────────────────────────────────────
# Word
# ─────────────────────────────────────────────
def to_docx(r, by="", zip_names=None):
    from docx import Document
    from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Cm, Pt, RGBColor

    c = content(r, zip_names)
    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Cm(21), Cm(29.7)
    for side in ("left_margin", "right_margin"):
        setattr(sec, side, Cm(1.9))
    sec.top_margin, sec.bottom_margin = Cm(1.6), Cm(1.6)
    normal = doc.styles["Normal"]
    normal.font.name = "Calibri"
    normal.font.size = Pt(10)
    normal.element.rPr.rFonts.set(qn("w:eastAsia"), "Calibri")
    green = RGBColor.from_string(GREEN)
    muted = RGBColor.from_string(MUTED)

    def shade(cell, colour):
        tc = cell._tc.get_or_add_tcPr()
        shd = OxmlElement("w:shd")
        shd.set(qn("w:val"), "clear")
        shd.set(qn("w:color"), "auto")
        shd.set(qn("w:fill"), colour)
        tc.append(shd)

    def borders(table, colour=BORDER, size="4"):
        tbl = table._tbl.tblPr
        el = OxmlElement("w:tblBorders")
        for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
            b = OxmlElement(f"w:{edge}")
            b.set(qn("w:val"), "single")
            b.set(qn("w:sz"), size)
            b.set(qn("w:color"), colour)
            el.append(b)
        tbl.append(el)

    def para_border_bottom(p, colour=GREEN, size="12"):
        pPr = p._p.get_or_add_pPr()
        pbdr = OxmlElement("w:pBdr")
        b = OxmlElement("w:bottom")
        b.set(qn("w:val"), "single")
        b.set(qn("w:sz"), size)
        b.set(qn("w:space"), "1")
        b.set(qn("w:color"), colour)
        pbdr.append(b)
        pPr.append(pbdr)

    def cell_text(cell, text, bold=False, size=9.5, colour=None, align=None):
        cell.text = ""
        p = cell.paragraphs[0]
        p.paragraph_format.space_after = Pt(1)
        lines = str(text if text is not None else "").split("\n")
        for i, line in enumerate(lines):
            run = p.add_run(line)
            run.bold = bold
            run.font.size = Pt(size)
            if colour:
                run.font.color.rgb = colour
            if i < len(lines) - 1:
                run.add_break()
        if align:
            p.alignment = align

    def heading(text):
        p = doc.add_paragraph()
        p.paragraph_format.space_before = Pt(12)
        p.paragraph_format.space_after = Pt(5)
        run = p.add_run(text.upper())
        run.bold = True
        run.font.size = Pt(11)
        run.font.color.rgb = green
        para_border_bottom(p, GREEN, "8")

    def grid(headers, rows, widths):
        t = doc.add_table(rows=1, cols=len(headers))
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        borders(t)
        for i, h in enumerate(headers):
            cell_text(t.rows[0].cells[i], h, bold=True, size=9, colour=RGBColor(255, 255, 255))
            shade(t.rows[0].cells[i], GREEN)
        for n, row in enumerate(rows):
            cells = t.add_row().cells
            for i, v in enumerate(row):
                cell_text(cells[i], v, size=9)
                if n % 2:
                    shade(cells[i], GREY)
        for row in t.rows:
            for i, w in enumerate(widths):
                row.cells[i].width = Cm(w)
        return t

    # Letterhead
    head = sec.header
    hp = head.paragraphs[0]
    if os.path.exists(LOGO):
        hp.add_run().add_picture(LOGO, height=Cm(1.3))
    run = hp.add_run("   " + C.ORG_NAME)
    run.bold = True
    run.font.size = Pt(9.5)
    run.font.color.rgb = RGBColor.from_string(GREEN_DARK)
    hp2 = head.add_paragraph()
    r2 = hp2.add_run(f"{C.SYSTEM_NAME}")
    r2.font.size = Pt(8.5)
    r2.font.color.rgb = muted
    para_border_bottom(hp2, GREEN, "12")

    fp = sec.footer.paragraphs[0]
    fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    fr = fp.add_run(f"{C.ORG_SHORT} · {c['type']} #{c['id']} · {_generated(by)} · Page ")
    fr.font.size = Pt(8)
    fr.font.color.rgb = muted
    # page number field
    run = fp.add_run()
    run.font.size = Pt(8)
    for tag, text in (("begin", None), (None, "PAGE"), ("end", None)):
        if tag:
            el = OxmlElement("w:fldChar")
            el.set(qn("w:fldCharType"), tag)
        else:
            el = OxmlElement("w:instrText")
            el.set(qn("xml:space"), "preserve")
            el.text = text
        run._r.append(el)

    # Title band
    band = doc.add_table(rows=1, cols=2)
    band.alignment = WD_TABLE_ALIGNMENT.CENTER
    left, right = band.rows[0].cells
    shade(left, GREEN)
    shade(right, GREEN)
    left.width, right.width = Cm(13.2), Cm(4)
    left.text = ""
    p = left.paragraphs[0]
    rr = p.add_run(c["type"].upper())
    rr.bold = True
    rr.font.size = Pt(16)
    rr.font.color.rgb = RGBColor(255, 255, 255)
    p2 = left.add_paragraph()
    rr = p2.add_run(f"Report #{c['id']}  ·  {c['subline']}")
    rr.font.size = Pt(10)
    rr.font.color.rgb = RGBColor.from_string(GREEN_LIGHT)
    if c["headline"]:
        p3 = left.add_paragraph()
        rr = p3.add_run(c["headline"])
        rr.font.size = Pt(10.5)
        rr.bold = True
        rr.font.color.rgb = RGBColor(255, 255, 255)
    cell_text(right, c["status_label"].upper(), bold=True, size=11,
              colour=RGBColor(255, 255, 255), align=WD_ALIGN_PARAGRAPH.CENTER)
    shade(right, STATUS_COLOURS.get(c["status"], GREEN_DARK))
    right.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
    doc.add_paragraph().paragraph_format.space_after = Pt(2)

    # Key facts: label | value | label | value
    heading("Report information")
    facts = c["facts"]
    rows = (len(facts) + 1) // 2
    t = doc.add_table(rows=rows, cols=4)
    borders(t)
    for i, (k, v) in enumerate(facts):
        row, col = i // 2, (i % 2) * 2
        cell_text(t.rows[row].cells[col], k, bold=True, size=8.5, colour=muted)
        shade(t.rows[row].cells[col], GREY)
        cell_text(t.rows[row].cells[col + 1], v, size=9.5)
    for row in t.rows:
        for i, w in enumerate((3.2, 5.4, 3.2, 5.4)):
            row.cells[i].width = Cm(w)

    if c["tags"]:
        heading("Issue › Subject › Sub-subject")
        for p_ in c["tags"]:
            doc.add_paragraph(p_, style="List Bullet")

    if c["participants"]:
        heading("Participant information")
        grid(["Category", "Number"], c["participants"], (12, 5.2))

    if c["details"]:
        heading(c["detail_title"])
        t = doc.add_table(rows=0, cols=2)
        borders(t)
        for k, v in c["details"]:
            cells = t.add_row().cells
            cell_text(cells[0], k, bold=True, size=9, colour=muted)
            shade(cells[0], GREY)
            cell_text(cells[1], v, size=9.5)
        for row in t.rows:
            row.cells[0].width, row.cells[1].width = Cm(5), Cm(12.2)

    heading("Description")
    for line in (c["description"] or "—").split("\n"):
        doc.add_paragraph(line).paragraph_format.space_after = Pt(4)
    if c["remarks"]:
        heading("Remarks")
        for line in c["remarks"].split("\n"):
            doc.add_paragraph(line).paragraph_format.space_after = Pt(4)

    if c["attachments"]:
        heading("Attachments")
        note = doc.add_paragraph()
        nr = note.add_run("The attachments are included as separate files in the ZIP download, "
                          "in the folder shown below.")
        nr.italic = True
        nr.font.size = Pt(8.5)
        nr.font.color.rgb = muted
        grid(["No.", "File name", "Category", "Type", "Size", "File in ZIP"],
             [(a["no"], a["name"] + (f" ({a['from']})" if a["from"] else ""), a["category"],
               a["kind"], a["size"], a["zip"]) for a in c["attachments"]],
             (1, 5, 3.6, 1.6, 1.6, 4.4))

    if c["comments"]:
        heading("Review and comments")
        grid(["Date", "By", "Type", "Comment"],
             [(x["at"], x["by"] + (f" ({x['role']})" if x["role"] else ""), x["kind"], x["text"])
              for x in c["comments"]], (3, 3.8, 2.2, 8.2))

    if c["history"]:
        heading("History (who did what, when)")
        grid(["Date", "Action", "By", "Fields changed / note"],
             [(h["at"], h["action"], h["by"] + (f" ({h['role']})" if h["role"] else ""),
               "\n".join(x for x in (h["changes"], h["note"]) if x)) for h in c["history"]],
             (3, 3.2, 4, 7))

    buf = BytesIO()
    doc.save(buf)
    buf.seek(0)
    return buf


# ─────────────────────────────────────────────
# PDF
# ─────────────────────────────────────────────
def to_pdf(r, by="", zip_names=None):
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import cm
    from reportlab.platypus import (KeepTogether, Paragraph, SimpleDocTemplate, Spacer,
                                    Table, TableStyle)

    c = content(r, zip_names)
    hx = colors.HexColor
    ss = getSampleStyleSheet()
    body = ParagraphStyle("body", parent=ss["BodyText"], fontName="Helvetica", fontSize=9.5,
                          leading=13)
    small = ParagraphStyle("small", parent=body, fontSize=8.5, leading=11)
    label = ParagraphStyle("label", parent=small, textColor=hx("#" + MUTED), fontName="Helvetica-Bold")
    white = ParagraphStyle("white", parent=small, textColor=colors.white, fontName="Helvetica-Bold")
    h2 = ParagraphStyle("h2", parent=body, fontName="Helvetica-Bold", fontSize=11,
                        textColor=hx("#" + GREEN), spaceBefore=12, spaceAfter=5)
    title = ParagraphStyle("title", parent=body, fontName="Helvetica-Bold", fontSize=17,
                           leading=21, textColor=colors.white)
    sub = ParagraphStyle("sub", parent=body, textColor=hx("#" + GREEN_LIGHT), fontSize=10)
    head = ParagraphStyle("head", parent=body, textColor=colors.white,
                          fontName="Helvetica-Bold", fontSize=10.5)
    stat = ParagraphStyle("stat", parent=head, alignment=TA_CENTER, fontSize=10.5)

    def P(text, style=body):
        return Paragraph(escape(str(text if text is not None else "")).replace("\n", "<br/>"), style)

    def section(text):
        t = Table([[P(text.upper(), h2)]], colWidths=[17.4 * cm])
        t.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, -1), 1.2, hx("#" + GREEN)),
                               ("LEFTPADDING", (0, 0), (-1, -1), 0),
                               ("TOPPADDING", (0, 0), (-1, -1), 10),
                               ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]))
        return t

    def grid(headers, rows, widths):
        data = [[P(h, white) for h in headers]] + [[P(v, small) for v in row] for row in rows]
        t = Table(data, colWidths=[w * cm for w in widths], repeatRows=1)
        t.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), hx("#" + GREEN)),
            ("GRID", (0, 0), (-1, -1), 0.4, hx("#" + BORDER)),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, hx("#" + GREY)]),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ]))
        return t

    story = []
    band = Table([[
        [P(c["type"].upper(), title), Spacer(1, 3), P(f"Report #{c['id']}  ·  {c['subline']}", sub)]
        + ([Spacer(1, 3), P(c["headline"], head)] if c["headline"] else []),
        P(c["status_label"].upper(), stat),
    ]], colWidths=[13.4 * cm, 4 * cm])
    band.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (0, 0), hx("#" + GREEN)),
        ("BACKGROUND", (1, 0), (1, 0), hx("#" + STATUS_COLOURS.get(c["status"], GREEN_DARK))),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (0, 0), 12), ("TOPPADDING", (0, 0), (-1, -1), 10),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
    ]))
    story += [band, Spacer(1, 4)]

    story.append(section("Report information"))
    facts = c["facts"]
    rows = []
    for i in range(0, len(facts), 2):
        pair = facts[i:i + 2] + [("", "")] * (2 - len(facts[i:i + 2]))
        rows.append([P(pair[0][0], label), P(pair[0][1]), P(pair[1][0], label), P(pair[1][1])])
    t = Table(rows, colWidths=[3.2 * cm, 5.5 * cm, 3.2 * cm, 5.5 * cm])
    t.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.4, hx("#" + BORDER)),
        ("BACKGROUND", (0, 0), (0, -1), hx("#" + GREY)),
        ("BACKGROUND", (2, 0), (2, -1), hx("#" + GREY)),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]))
    story.append(t)

    if c["tags"]:
        story += [section("Issue › Subject › Sub-subject")]
        story += [P("•  " + p_) for p_ in c["tags"]]
    if c["participants"]:
        story += [KeepTogether([section("Participant information"),
                                grid(["Category", "Number"], c["participants"], (12.4, 5))])]
    if c["details"]:
        rows = [[P(k, label), P(v)] for k, v in c["details"]]
        t = Table(rows, colWidths=[5 * cm, 12.4 * cm])
        t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.4, hx("#" + BORDER)),
                               ("BACKGROUND", (0, 0), (0, -1), hx("#" + GREY)),
                               ("VALIGN", (0, 0), (-1, -1), "TOP")]))
        story += [section(c["detail_title"]), t]
    story += [section("Description"), P(c["description"] or "—")]
    if c["remarks"]:
        story += [section("Remarks"), P(c["remarks"])]
    if c["attachments"]:
        story += [KeepTogether([section("Attachments"),
                  P("The attachments are included as separate files in the ZIP download, "
                    "in the folder shown below.", small), Spacer(1, 4),
                  grid(["No.", "File name", "Category", "Type", "Size", "File in ZIP"],
                       [(a["no"], a["name"] + (f" ({a['from']})" if a["from"] else ""),
                         a["category"], a["kind"], a["size"], a["zip"]) for a in c["attachments"]],
                       (1, 4.8, 3.6, 1.6, 1.6, 4.8))])]
    if c["comments"]:
        story += [KeepTogether([section("Review and comments"),
                  grid(["Date", "By", "Type", "Comment"],
                       [(x["at"], x["by"] + (f" ({x['role']})" if x["role"] else ""), x["kind"],
                         x["text"]) for x in c["comments"]], (3, 3.8, 2.2, 8.4))])]
    if c["history"]:
        story += [KeepTogether([section("History (who did what, when)"),
                  grid(["Date", "Action", "By", "Fields changed / note"],
                       [(h["at"], h["action"], h["by"] + (f" ({h['role']})" if h["role"] else ""),
                         "\n".join(x for x in (h["changes"], h["note"]) if x)) for h in c["history"]],
                       (3, 3.2, 4, 7.2))])]

    footer = f"{C.ORG_SHORT} · {c['type']} #{c['id']} · {_generated(by)}"

    def page(canvas, doc_):
        w, h = A4
        canvas.saveState()
        x = 1.8 * cm
        if os.path.exists(LOGO):
            canvas.drawImage(LOGO, x, h - 2.15 * cm, width=1.25 * cm, height=1.25 * cm,
                             preserveAspectRatio=True, mask="auto")
            x += 1.5 * cm
        canvas.setFillColor(hx("#" + GREEN_DARK))
        canvas.setFont("Helvetica-Bold", 9.5)
        canvas.drawString(x, h - 1.45 * cm, C.ORG_NAME)
        canvas.setFillColor(hx("#" + MUTED))
        canvas.setFont("Helvetica", 8.5)
        canvas.drawString(x, h - 1.9 * cm, C.SYSTEM_NAME)
        canvas.setStrokeColor(hx("#" + GREEN))
        canvas.setLineWidth(1.5)
        canvas.line(1.8 * cm, h - 2.35 * cm, w - 1.8 * cm, h - 2.35 * cm)
        canvas.setLineWidth(0.5)
        canvas.line(1.8 * cm, 1.45 * cm, w - 1.8 * cm, 1.45 * cm)
        canvas.setFont("Helvetica", 7.5)
        canvas.drawString(1.8 * cm, 1.0 * cm, footer)
        canvas.drawRightString(w - 1.8 * cm, 1.0 * cm, f"Page {doc_.page}")
        canvas.restoreState()

    buf = BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=1.8 * cm, rightMargin=1.8 * cm,
                            topMargin=2.8 * cm, bottomMargin=1.9 * cm,
                            title=f"{c['type']} #{c['id']}", author=C.ORG_NAME)
    doc.build(story, onFirstPage=page, onLaterPages=page)
    buf.seek(0)
    return buf


# ─────────────────────────────────────────────
# Excel
# ─────────────────────────────────────────────
def to_xlsx(r, by="", zip_names=None):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

    c = content(r, zip_names)
    wb = Workbook()
    ws = wb.active
    ws.title = f"Report {c['id']}"
    ws.sheet_view.showGridLines = False
    widths = {"A": 26, "B": 30, "C": 22, "D": 18, "E": 12, "F": 34}
    for col, w in widths.items():
        ws.column_dimensions[col].width = w
    fill = lambda hex_: PatternFill("solid", fgColor=hex_)   # noqa: E731
    thin = Side(style="thin", color=BORDER)
    box = Border(left=thin, right=thin, top=thin, bottom=thin)
    wrap = Alignment(wrap_text=True, vertical="top")
    row = [1]

    def put(values, font=None, bg=None, merge_to=None, height=None, border=True):
        rr = row[0]
        for i, v in enumerate(values):
            cell = ws.cell(row=rr, column=i + 1, value=v)
            cell.alignment = wrap
            if font:
                cell.font = font
            if bg:
                cell.fill = fill(bg)
            if border:
                cell.border = box
        if merge_to:
            ws.merge_cells(start_row=rr, start_column=len(values), end_row=rr, end_column=merge_to)
            for col in range(len(values), merge_to + 1):
                ws.cell(row=rr, column=col).border = box if border else Border()
                if bg:
                    ws.cell(row=rr, column=col).fill = fill(bg)
        if height:
            ws.row_dimensions[rr].height = height
        row[0] += 1

    def lines_height(text, chars=95):
        n = sum(max(1, len(line) // chars + 1) for line in str(text or "").split("\n"))
        return min(409, 15 * n + 4)

    # Letterhead and title
    put([C.ORG_NAME], Font(bold=True, size=12, color=GREEN_DARK), merge_to=6, border=False)
    put([C.SYSTEM_NAME], Font(size=9, color=MUTED), merge_to=6, border=False)
    row[0] += 1
    put([c["type"].upper()], Font(bold=True, size=16, color="FFFFFF"), GREEN, merge_to=6,
        height=26, border=False)
    put([f"Report #{c['id']}  ·  {c['subline']}"], Font(size=10, color=GREEN_LIGHT), GREEN,
        merge_to=6, border=False)
    if c["headline"]:
        put([c["headline"]], Font(bold=True, size=11, color="FFFFFF"), GREEN, merge_to=6,
            border=False)
    put([f"STATUS: {c['status_label'].upper()}"], Font(bold=True, color="FFFFFF"),
        STATUS_COLOURS.get(c["status"], GREEN_DARK), merge_to=6, border=False)

    def section(text):
        row[0] += 1
        put([text.upper()], Font(bold=True, size=11, color=GREEN), merge_to=6, border=False)
        cell = ws.cell(row=row[0] - 1, column=1)
        for col in range(1, 7):
            ws.cell(row=row[0] - 1, column=col).border = Border(bottom=Side(style="medium",
                                                                           color=GREEN))
        return cell

    def pairs(items):
        for k, v in items:
            put([k, v], None, None, merge_to=6, height=lines_height(v))
            ws.cell(row=row[0] - 1, column=1).font = Font(bold=True, color=MUTED, size=9)
            ws.cell(row=row[0] - 1, column=1).fill = fill(GREY)

    def table(headers, rows_):
        put(headers, Font(bold=True, color="FFFFFF"), GREEN)
        for n, vals in enumerate(rows_):
            put(list(vals), None, GREY if n % 2 else None,
                height=max(lines_height(v, 30) for v in vals))

    section("Report information")
    pairs(c["facts"])
    if c["tags"]:
        section("Issue › Subject › Sub-subject")
        for p_ in c["tags"]:
            put([p_], merge_to=6)
    if c["participants"]:
        section("Participant information")
        put(["Category", "Number"], Font(bold=True, color="FFFFFF"), GREEN)
        for k, v in c["participants"]:
            put([k, v])
    if c["details"]:
        section(c["detail_title"])
        pairs(c["details"])
    section("Description")
    put([c["description"] or "—"], merge_to=6, height=lines_height(c["description"], 140))
    if c["remarks"]:
        section("Remarks")
        put([c["remarks"]], merge_to=6, height=lines_height(c["remarks"], 140))
    if c["attachments"]:
        section("Attachments (separate files in the ZIP download)")
        table(["No.", "File name", "Category", "Type", "Size", "File in ZIP"],
              [(a["no"], a["name"] + (f" ({a['from']})" if a["from"] else ""), a["category"],
                a["kind"], a["size"], a["zip"]) for a in c["attachments"]])
    if c["comments"]:
        section("Review and comments")
        put(["Date", "By", "Type", "Comment"], Font(bold=True, color="FFFFFF"), GREEN, merge_to=6)
        for n, x in enumerate(c["comments"]):
            put([x["at"], x["by"] + (f" ({x['role']})" if x["role"] else ""), x["kind"], x["text"]],
                None, GREY if n % 2 else None, merge_to=6, height=lines_height(x["text"], 60))
    if c["history"]:
        section("History (who did what, when)")
        put(["Date", "Action", "By", "Fields changed / note"], Font(bold=True, color="FFFFFF"),
            GREEN, merge_to=6)
        for n, h in enumerate(c["history"]):
            text = "\n".join(x for x in (h["changes"], h["note"]) if x)
            put([h["at"], h["action"], h["by"] + (f" ({h['role']})" if h["role"] else ""), text],
                None, GREY if n % 2 else None, merge_to=6, height=lines_height(text, 60))
    row[0] += 1
    put([_generated(by)], Font(italic=True, size=8, color=MUTED), merge_to=6, border=False)
    ws.print_options.horizontalCentered = True
    ws.page_setup.orientation = "portrait"
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True

    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf


BUILDERS = {"docx": to_docx, "pdf": to_pdf, "xlsx": to_xlsx}


def document(fmt, r, by="", zip_names=None):
    return BUILDERS[fmt](r, by=by, zip_names=zip_names)


def file_stem(r):
    return f"Report_{r.get('id')}_{_safe(C.REPORT_TYPE_SHORT.get(r.get('rtype'), 'Report'), 20)}"


# ─────────────────────────────────────────────
# ZIP files
# ─────────────────────────────────────────────
def _add_attachments(z, r, folder, budget=None, missing=None):
    """Write a report's attachments into the ZIP. Returns the zip names used."""
    used = {}
    for f, zname in attachment_entries(r):
        full = f"{folder}{zname}"
        if budget is not None and (time.time() > budget["until"] or budget["bytes"] <= 0):
            missing.append(f"#{r.get('id')}: {f.get('name')} (not included: the download "
                           f"was getting too large; open it from the report page)")
            used[zname] = "(open it from the report page)"
            continue
        try:
            data = store.read_file(f)
        except Exception as e:   # one missing file must not stop the download
            missing.append(f"#{r.get('id')}: {f.get('name')} ({e})")
            used[zname] = "(could not be added)"
            continue
        z.writestr(full, data, compress_type=zipfile.ZIP_STORED)
        if budget is not None:
            budget["bytes"] -= len(data)
        used[zname] = zname
    return used


def single(fmt, r, by="", with_files=True):
    """(file object, download name, mimetype) for one report: the plain
    document, or a ZIP with the document and the attachments."""
    from exports import MIMETYPES
    stem = file_stem(r)
    entries = attachment_entries(r) if with_files else []
    if not entries:
        return document(fmt, r, by), f"DISHA_{stem}.{fmt}", MIMETYPES[fmt]
    out = tempfile.SpooledTemporaryFile(max_size=40 * 1024 * 1024)
    missing = []
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        used = _add_attachments(z, r, "", missing=missing)
        z.writestr(f"{stem}.{fmt}", document(fmt, r, by, used).getvalue())
        if missing:
            z.writestr("READ_ME.txt", "These attachments could not be added:\r\n"
                       + "\r\n".join(missing) + "\r\n")
    out.seek(0)
    return out, f"DISHA_{stem}.zip", "application/zip"


def bulk(fmt, reports, title, summary=None, by="", with_files=True):
    """One ZIP: a summary table of all the reports (if given), then a folder
    per report with its full document and attachments."""
    out = tempfile.SpooledTemporaryFile(max_size=40 * 1024 * 1024)
    missing = []
    budget = {"bytes": BULK_ATTACH_MAX_MB * 1024 * 1024, "until": time.time() + BULK_ATTACH_SECONDS}
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        if summary is not None:
            z.writestr(f"00_Summary_{_safe(title, 60).replace(' ', '_')}.{fmt}", summary.getvalue())
        for r in reports:
            stem = file_stem(r)
            folder = f"{stem}_{_safe(r.get('district'), 30).replace(' ', '_')}/"
            used = _add_attachments(z, r, folder, budget, missing) if with_files else {}
            z.writestr(f"{folder}{stem}.{fmt}", document(fmt, r, by, used).getvalue())
        if missing:
            z.writestr("READ_ME.txt", "These attachments are not in this ZIP file:\r\n"
                       + "\r\n".join(missing) + "\r\n")
    out.seek(0)
    return out
