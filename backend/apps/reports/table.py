"""One shape for every report, and how it becomes JSON, an Excel sheet or a PDF."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from io import BytesIO
from xml.sax.saxutils import escape

from django.utils import timezone
from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

from apps.billing.pdf import BODY, H1, SMALL, SOFT, _grid, _inr
from apps.system.models import OrganisationProfile

NUMBERS = ("int", "money", "percent", "rating")
WIDTH = {"text": 24, "date": 12, "int": 11, "money": 16, "percent": 11, "rating": 11}  # Excel column widths
PDF_ROWS = 1500
# Indian grouping: 12,34,567.00
RUPEES = r'[>=10000000]##\,##\,##\,##0.00;[>=100000]##\,##\,##0.00;##,##0.00'


@dataclass
class Col:
    name: str
    kind: str = "text"  # text, date, int, money, percent, rating (1 to 5, one decimal)
    total: bool = False  # add up in the last row


@dataclass
class Table:
    title: str
    cols: list[Col]
    rows: list[list]
    note: str = ""
    totals: list | None = field(default=None)

    def __post_init__(self):
        if self.totals is None and self.rows and any(c.total for c in self.cols):
            self.totals = [sum((r[i] or 0 for r in self.rows), 0) if c.total else "" for i, c in enumerate(self.cols)]
            if self.totals[0] == "":
                self.totals[0] = "Total"

    def json(self, limit: int | None = None) -> dict:
        return {"title": self.title, "note": self.note, "count": len(self.rows),
                "columns": [{"name": c.name, "kind": c.kind} for c in self.cols],
                "rows": self.rows[:limit] if limit else self.rows, "totals": self.totals}


def _cell(ws, value, kind="text", bold=False):
    if isinstance(value, Decimal):
        value = float(value)
    c = WriteOnlyCell(ws, value=value)
    if isinstance(value, str):
        c.data_type = "s"  # a name that starts with "=" must never run as a formula
    if kind == "money":
        c.number_format = RUPEES
    elif kind in ("percent", "rating"):
        c.number_format = "0.0"
    elif kind == "date" and isinstance(value, date):
        c.number_format = "dd-mm-yyyy"
    if bold:
        c.font = Font(bold=True)
    return c


def add_sheet(wb: Workbook, name: str, t: Table, subtitle: str = "", plain: bool = False) -> None:
    """``plain`` leaves out the title lines, so row 1 is the header (for files another program reads)."""
    ws = wb.create_sheet(name[:31])
    for i, c in enumerate(t.cols, 1):
        ws.column_dimensions[get_column_letter(i)].width = max(WIDTH[c.kind], min(len(c.name) + 3, 30))
    if not plain:
        ws.freeze_panes = "A5"
        head = _cell(ws, t.title)
        head.font = Font(bold=True, size=14)
        ws.append([head])
        ws.append([_cell(ws, subtitle)])
        ws.append([_cell(ws, t.note)] if t.note else [])
    else:
        ws.freeze_panes = "A2"
    header = []
    for c in t.cols:
        h = _cell(ws, c.name, bold=True)
        h.fill = PatternFill("solid", fgColor="E8F0FE")
        h.alignment = Alignment(horizontal="right" if c.kind in NUMBERS else "left", wrap_text=True, vertical="top")
        header.append(h)
    ws.append(header)
    for r in t.rows:
        ws.append([_cell(ws, v, c.kind) for v, c in zip(r, t.cols)])
    if t.totals and not plain:
        ws.append([_cell(ws, v, c.kind, bold=True) for v, c in zip(t.totals, t.cols)])


def workbook(sheets: list[tuple[str, Table]], subtitle: str, plain: bool = False) -> bytes:
    wb = Workbook(write_only=True)
    for name, t in sheets:
        add_sheet(wb, name, t, subtitle, plain)
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def show(v, kind: str) -> str:
    if v is None or v == "":
        return ""
    if kind == "money":
        return _inr(v)
    if kind == "percent":
        return f"{v}%"
    if kind == "date" and isinstance(v, date):
        return f"{v:%d %b %y}"
    return str(v).replace("₹", "Rs ")


CELL = ParagraphStyle("cell", parent=BODY, fontSize=7.5, leading=9)
H2 = ParagraphStyle("rh2", parent=BODY, fontName="Helvetica-Bold", fontSize=10, leading=13, spaceBefore=8,
                    spaceAfter=3)


def grid(t: Table, width: float):
    """The table for a PDF page; text wraps, numbers stay on one line at the right."""
    wide = {"text": 2.0, "date": 1.05, "int": 0.9, "money": 1.35, "percent": 1.0, "rating": 0.9}
    w = [wide[c.kind] for c in t.cols]
    widths = [width * x / sum(w) for x in w]
    head_right = ParagraphStyle("hr", parent=CELL, fontName="Helvetica-Bold", alignment=TA_RIGHT)
    head = ParagraphStyle("hl", parent=CELL, fontName="Helvetica-Bold")
    data = [[Paragraph(escape(c.name), head_right if c.kind in NUMBERS else head) for c in t.cols]]
    for r in t.rows:
        data.append([Paragraph(escape(show(v, c.kind)), CELL) if c.kind == "text" else show(v, c.kind)
                     for v, c in zip(r, t.cols)])
    extra = [("ALIGN", (i, 0), (i, -1), "RIGHT") for i, c in enumerate(t.cols) if c.kind in NUMBERS]
    extra.append(("FONTSIZE", (0, 0), (-1, -1), 7.5))
    if t.totals:
        data.append([show(v, c.kind) for v, c in zip(t.totals, t.cols)])
        extra += [("FONT", (0, -1), (-1, -1), "Helvetica-Bold", 7.5), ("BACKGROUND", (0, -1), (-1, -1), SOFT)]
    return _grid(data, widths, extra=extra)


def pdf(title: str, subtitle: str, tables: list[Table], note: str = "") -> bytes:
    """A landscape A4 report with one or more tables."""
    buf = BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4), leftMargin=12 * mm, rightMargin=12 * mm, topMargin=11 * mm,
                            bottomMargin=14 * mm, title=title, author="StayHub")
    org = OrganisationProfile.objects.filter(is_active=True).first()
    made = f"Made {timezone.localtime():%d %b %Y, %H:%M}"

    def foot(canvas, d):
        canvas.saveState()
        canvas.setFont("Helvetica", 7)
        canvas.drawString(12 * mm, 8 * mm, f"StayHub  |  {made}")
        canvas.drawRightString(landscape(A4)[0] - 12 * mm, 8 * mm, f"Page {d.page}")
        canvas.restoreState()

    story = [Paragraph(escape(org.legal_name if org else "StayHub"), SMALL), Paragraph(escape(title), H1),
             Paragraph(escape(subtitle), BODY), Spacer(1, 6)]
    for t in tables:
        if t.title != title:
            story.append(Paragraph(escape(t.title), H2))
        if t.note:
            story += [Paragraph(escape(t.note), SMALL), Spacer(1, 3)]
        story.append(grid(t, doc.width) if t.rows else Paragraph("Nothing in this period.", BODY))
    if note:
        story += [Spacer(1, 6), Paragraph(escape(note), SMALL)]
    doc.build(story, onFirstPage=foot, onLaterPages=foot)
    return buf.getvalue()
