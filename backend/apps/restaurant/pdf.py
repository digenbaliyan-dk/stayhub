"""
Slips for an 80 mm (3 inch) receipt printer: the kitchen ticket and the GST bill.
The page is as long as its content. On an ordinary printer they come out as a narrow slip on A4.
"""

from __future__ import annotations

from io import BytesIO
from xml.sax.saxutils import escape

from django.utils import timezone
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import HRFlowable, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from apps.billing.pdf import _inr

WIDTH, SIDE = 80 * mm, 4 * mm
T = ParagraphStyle("t", fontName="Helvetica", fontSize=8, leading=10.5, textColor=colors.black)
B = ParagraphStyle("b", parent=T, fontName="Helvetica-Bold")
C = ParagraphStyle("c", parent=T, alignment=TA_CENTER)
R = ParagraphStyle("r", parent=T, alignment=TA_RIGHT)
RB = ParagraphStyle("rb", parent=B, alignment=TA_RIGHT)
BIG = ParagraphStyle("big", parent=B, fontSize=13, leading=16, alignment=TA_CENTER)
ITEM = ParagraphStyle("item", parent=B, fontSize=11, leading=14)


def _p(text, style=T):
    return Paragraph(escape(str(text)), style)


def _rule():
    return HRFlowable(width="100%", thickness=0.6, color=colors.black, spaceBefore=3, spaceAfter=3, dash=(2, 2))


def _rows(rows, widths):
    t = Table(rows, colWidths=widths, hAlign="LEFT")
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                           ("RIGHTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 1),
                           ("BOTTOMPADDING", (0, 0), (-1, -1), 1)]))
    return t


def _build(story, title: str) -> bytes:
    w = WIDTH - 2 * SIDE
    tall = sum(f.wrap(w, 10_000 * mm)[1] + f.getSpaceBefore() + f.getSpaceAfter() for f in story)
    buf = BytesIO()
    SimpleDocTemplate(buf, pagesize=(WIDTH, max(tall + 2 * SIDE + 8 * mm, WIDTH)), leftMargin=SIDE - 6,
                      rightMargin=SIDE - 6, topMargin=SIDE, bottomMargin=SIDE, title=title, author="StayHub").build(story)
    return buf.getvalue()


def kot_pdf(k) -> bytes:
    o, w = k.order, WIDTH - 2 * SIDE
    story = [_p(f"KOT {k.number}", BIG), _p(o.place, BIG), _p(k.property.name, C),
             _p(f"{o.order_no} · {timezone.localtime(k.created_at):%d %b %Y %H:%M}", C), _rule()]
    rows = []
    for i in k.items.all():
        name = escape(i.name) + (f"<br/><font size='8.5'>{escape(i.note)}</font>" if i.note else "")
        if i.is_void:
            name = f"<strike>{name}</strike> CANCELLED"
        rows.append([_p(i.quantity, ITEM), Paragraph(name, ITEM)])
    story.append(_rows(rows, [w * 0.14, w * 0.86]))
    story.append(_rule())
    if o.note:
        story.append(_p(f"Note: {o.note}", B))
    if k.sent_by_id:
        story.append(_p(f"Sent by {k.sent_by.get_full_name()}"))
    return _build(story, f"KOT {k.number}")


def bill_pdf(b, credit_note: bool = False) -> bytes:
    o, w = b.order, WIDTH - 2 * SIDE
    story = [_p(b.seller_name, ParagraphStyle("n", parent=BIG, fontSize=10.5, leading=13)), _p(b.seller_address, C),
             _p(f"GSTIN: {b.seller_gstin or 'not set (head office to add)'}", C),
             _p("CREDIT NOTE" if credit_note else "TAX INVOICE", BIG)]
    if b.status == "CANCELLED" and not credit_note:
        story.append(_p(f"CANCELLED, credit note {b.credit_note_no}", ParagraphStyle("x", parent=B, alignment=TA_CENTER)))
    story.append(_rule())
    if credit_note:
        story += [_p(f"Credit note no.: {b.credit_note_no}", B), _p(f"Date: {b.credit_note_date:%d %b %Y}"),
                  _p(f"Against bill: {b.number} of {b.date:%d %b %Y}"), _p(f"Reason: {b.cancel_reason}")]
    else:
        story += [_p(f"Bill no.: {b.number}", B),
                  _p(f"Date: {b.date:%d %b %Y} {timezone.localtime(b.created_at):%H:%M}")]
    story.append(_p(f"{o.place} · Order {o.order_no}"))
    if b.buyer_name:
        story.append(_p(f"Name: {b.buyer_name}"))
    if b.buyer_gstin:
        story.append(_p(f"Buyer GSTIN: {b.buyer_gstin}"))
    story.append(_rule())
    rows = [[_p("Item", B), _p("Qty", RB), _p("Rate", RB), _p("Amount", RB)]]
    for i in o.items.all():
        if not i.is_void:
            rows.append([_p(i.name), _p(i.quantity, R), _p(_inr(i.price), R), _p(_inr(i.amount), R)])
    story.append(_rows(rows, [w * 0.46, w * 0.1, w * 0.2, w * 0.24]))
    story.append(_rule())
    totals = [[_p(f"Taxable value (SAC {b.sac})"), _p(_inr(b.taxable_amount), R)],
              [_p(f"CGST {b.cgst_percent:g}%"), _p(_inr(b.cgst_amount), R)],
              [_p(f"SGST {b.sgst_percent:g}%"), _p(_inr(b.sgst_amount), R)],
              [_p("Total Rs", ITEM), _p(_inr(b.total_amount), ParagraphStyle("rt", parent=ITEM, alignment=TA_RIGHT))]]
    story.append(_rows(totals, [w * 0.6, w * 0.4]))
    story.append(_rule())
    for p in b.payments.select_related("mode"):
        if (p.kind == "REFUND") == credit_note:
            story.append(_p(f"{'Refunded' if credit_note else 'Paid'} by {p.mode.name}: Rs {_inr(p.amount)}"
                            + (f" ({p.reference})" if p.reference else "")))
    story.append(Spacer(1, 2 * mm))
    if not credit_note:
        story.append(_p("Thank you. Visit again.", C))
    return _build(story, b.credit_note_no if credit_note else b.number)
