"""
Simple Excel and PDF downloads of tables (Phase 11).

Used by Outcome Reporting, Case Studies / Schemes / News lists and the
Beneficiary & Welfare Support module. A download is a title, a subtitle
and a list of sections; each section is a heading plus a table.

    section = {"name": "Beneficiaries", "headers": [...], "rows": [[...], ...],
               "widths": [8, 30, ...]}       # widths in Excel characters
"""
from datetime import datetime
from io import BytesIO

import config as C

GREEN = "1A7A4A"
MIMETYPES = {
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "pdf": "application/pdf",
}


def _stamp():
    return datetime.now().strftime("%d %b %Y, %H:%M")


def _sheet_name(name, used):
    bad = '[]:*?/\\'
    base = "".join("-" if ch in bad else ch for ch in name)[:31] or "Sheet"
    out, n = base, 2
    while out in used:
        out = f"{base[:28]} {n}"
        n += 1
    used.add(out)
    return out


def to_xlsx(title, subtitle, sections):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    wb.remove(wb.active)
    used = set()
    fill = PatternFill("solid", fgColor=GREEN)
    for sec in sections:
        ws = wb.create_sheet(_sheet_name(sec["name"], used))
        ws.append([title])
        ws["A1"].font = Font(bold=True, size=14)
        ws.append([f"{sec['name']} · {subtitle}"])
        ws.append([f"{C.ORG_NAME} · Generated {_stamp()} · {len(sec['rows'])} rows"])
        ws.append([])
        ws.append(sec["headers"])
        for c in ws[5]:
            c.font = Font(bold=True, color="FFFFFF")
            c.fill = fill
            c.alignment = Alignment(wrap_text=True, vertical="top")
        for r in sec["rows"]:
            ws.append(["" if v is None else v for v in r])
        for i, w in enumerate(sec.get("widths") or [], 1):
            ws.column_dimensions[get_column_letter(i)].width = w
        for row_cells in ws.iter_rows(min_row=6):
            for c in row_cells:
                c.alignment = Alignment(wrap_text=True, vertical="top")
        ws.freeze_panes = "A6"
    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf


def to_pdf(title, subtitle, sections, summary=None):
    """summary: optional list of (label, value) shown as tiles at the top."""
    from xml.sax.saxutils import escape

    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import cm
    from reportlab.platypus import (KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table,
                                    TableStyle)

    buf = BytesIO()
    page_w, _ = landscape(A4)
    margin = 1.2 * cm
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4), leftMargin=margin, rightMargin=margin,
                            topMargin=margin, bottomMargin=margin, title=title)
    ss = getSampleStyleSheet()
    small = ss["BodyText"].clone("small", fontSize=7.5, leading=9.5)
    head = ss["BodyText"].clone("head", fontSize=7.5, leading=9.5, textColor=colors.white,
                                fontName="Helvetica-Bold")
    h2 = ss["Heading2"].clone("h2", textColor=colors.HexColor("#" + GREEN), spaceBefore=10)
    green = colors.HexColor("#" + GREEN)
    story = [Paragraph(escape(C.ORG_NAME), ss["Normal"]),
             Paragraph(escape(title), ss["Title"]),
             Paragraph(escape(f"{subtitle} · Generated {_stamp()}"), ss["Normal"]),
             Spacer(1, 8)]
    if summary:
        tile = ss["BodyText"].clone("tile", fontSize=8, leading=10, alignment=1)
        big = ss["BodyText"].clone("big", fontSize=14, leading=17, alignment=1,
                                   textColor=green, fontName="Helvetica-Bold")
        cells = [[Paragraph(escape(str(v)), big) for _, v in summary],
                 [Paragraph(escape(k), tile) for k, _ in summary]]
        w = (page_w - 2 * margin) / len(summary)
        t = Table(cells, colWidths=[w] * len(summary))
        t.setStyle(TableStyle([
            ("BOX", (0, 0), (-1, -1), 0.4, colors.HexColor("#D4E4DA")),
            ("INNERGRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#D4E4DA")),
            ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F3F7F5")),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ]))
        story += [t, Spacer(1, 6)]
    avail = page_w - 2 * margin
    for sec in sections:
        widths = sec.get("widths") or [1] * len(sec["headers"])
        scale = avail / sum(widths)
        data = [[Paragraph(escape(str(h)), head) for h in sec["headers"]]]
        for r in sec["rows"]:
            data.append([Paragraph(escape("" if v is None else str(v)), small) for v in r])
        if len(data) == 1:
            data.append([Paragraph("No records.", small)] + [""] * (len(sec["headers"]) - 1))
        t = Table(data, colWidths=[w * scale for w in widths], repeatRows=1)
        t.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), green),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#D4E4DA")),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F3F7F5")]),
        ]))
        story.append(KeepTogether([Paragraph(escape(sec["name"]), h2), Spacer(1, 2)]))
        story.append(t)
    doc.build(story)
    buf.seek(0)
    return buf


def money(v):
    """₹ amount as text, e.g. 1,25,000 (Indian grouping)."""
    try:
        n = round(float(v))
    except (TypeError, ValueError):
        return ""
    s = str(abs(n))
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        if head:
            parts.insert(0, head)
        s = ",".join(parts) + "," + tail
    return ("-" if n < 0 else "") + s
