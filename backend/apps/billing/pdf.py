"""
Printable PDFs: GST tax invoice / credit note, and payment receipt / refund voucher.

Made with ReportLab (pure Python, installs on Windows with pip). A4, one page for a normal stay;
long folios flow onto more pages.
"""

from __future__ import annotations

from decimal import Decimal
from io import BytesIO

from django.utils import timezone
from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from apps.system.models import OrganisationProfile

INK = colors.HexColor("#1f2937")
MUTE = colors.HexColor("#6b7280")
LINE = colors.HexColor("#d1d5db")
SOFT = colors.HexColor("#f3f4f6")

_ss = getSampleStyleSheet()
H1 = ParagraphStyle("h1", parent=_ss["Heading1"], fontSize=15, leading=18, textColor=INK, spaceAfter=0)
BODY = ParagraphStyle("body", parent=_ss["BodyText"], fontSize=8.5, leading=11, textColor=INK)
SMALL = ParagraphStyle("small", parent=BODY, fontSize=7.5, leading=9.5, textColor=MUTE)
RIGHT = ParagraphStyle("right", parent=BODY, alignment=TA_RIGHT)
BOLD = ParagraphStyle("bold", parent=BODY, fontName="Helvetica-Bold")

_ONES = ["", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten", "Eleven", "Twelve",
         "Thirteen", "Fourteen", "Fifteen", "Sixteen", "Seventeen", "Eighteen", "Nineteen"]
_TENS = ["", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety"]


def _two(n: int) -> str:
    return _ONES[n] if n < 20 else (_TENS[n // 10] + (" " + _ONES[n % 10] if n % 10 else ""))


def _three(n: int) -> str:
    h, r = divmod(n, 100)
    return " ".join(x for x in [f"{_ONES[h]} Hundred" if h else "", _two(r) if r else ""] if x)


def rupees_in_words(amount: Decimal) -> str:
    """12,34,567.50 -> 'Rupees Twelve Lakh Thirty Four Thousand Five Hundred Sixty Seven and Fifty Paise Only'"""
    amount = Decimal(amount).quantize(Decimal("0.01"))
    rupees, paise = int(amount), int((amount - int(amount)) * 100)
    if rupees == 0 and paise == 0:
        return "Rupees Zero Only"
    parts = []
    crore, rest = divmod(rupees, 10_000_000)
    lakh, rest = divmod(rest, 100_000)
    thousand, rest = divmod(rest, 1000)
    if crore:
        parts.append(f"{_three(crore) if crore < 1000 else rupees_in_words(Decimal(crore))[7:-5]} Crore")
    if lakh:
        parts.append(f"{_two(lakh)} Lakh")
    if thousand:
        parts.append(f"{_two(thousand)} Thousand")
    if rest:
        parts.append(_three(rest))
    words = "Rupees " + " ".join(parts) if parts else "Rupees Zero"
    if paise:
        words += f" and {_two(paise)} Paise"
    return words + " Only"


def _inr(x) -> str:
    """Indian digit grouping: 1234567.5 -> 12,34,567.50"""
    x = Decimal(x or 0).quantize(Decimal("0.01"))
    neg = x < 0
    s = f"{abs(x):.2f}"
    whole, frac = s.split(".")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        whole = ",".join(groups + [tail])
    return f"{'-' if neg else ''}{whole}.{frac}"


def _qty(q: Decimal) -> str:
    q = Decimal(q)
    return str(int(q)) if q == q.to_integral() else f"{q:.2f}"


def _doc(buf, title):
    return SimpleDocTemplate(buf, pagesize=A4, leftMargin=14 * mm, rightMargin=14 * mm, topMargin=12 * mm,
                             bottomMargin=14 * mm, title=title, author="StayHub")


def _grid(data, widths, header=True, extra=()):
    t = Table(data, colWidths=widths, repeatRows=1 if header else 0, hAlign="LEFT")
    style = [("FONT", (0, 0), (-1, -1), "Helvetica", 8), ("TEXTCOLOR", (0, 0), (-1, -1), INK),
             ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, -1), 0.4, LINE),
             ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]
    if header:
        style += [("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 7.5), ("BACKGROUND", (0, 0), (-1, 0), SOFT),
                  ("TEXTCOLOR", (0, 0), (-1, 0), MUTE)]
    t.setStyle(TableStyle(style + list(extra)))
    return t


def invoice_pdf(inv) -> bytes:
    buf = BytesIO()
    doc = _doc(buf, inv.number)
    W = doc.width
    org = OrganisationProfile.objects.filter(is_active=True).first()
    title = "TAX INVOICE" if inv.doc_type == "INV" else "CREDIT NOTE"
    story = []

    head = [[Paragraph(f"<b>{inv.seller_name}</b>", ParagraphStyle("s", parent=BODY, fontSize=11, leading=14)),
             Paragraph(f"<b>{title}</b>", ParagraphStyle("t", parent=H1, alignment=TA_RIGHT))],
            [Paragraph(inv.seller_address.replace("\n", ", "), BODY),
             Paragraph("Original for recipient" if inv.doc_type == "INV" else "Issued against the invoice below",
                       ParagraphStyle("r", parent=SMALL, alignment=TA_RIGHT))],
            [Paragraph(f"GSTIN: <b>{inv.seller_gstin or 'not set (head office to add)'}</b>", BODY), ""]]
    story.append(_grid(head, [W * 0.62, W * 0.38], header=False,
                       extra=[("LINEBELOW", (0, 0), (-1, -1), 0, colors.white)]))
    story.append(Spacer(1, 4 * mm))

    meta_l = [f"<b>Bill to:</b> {inv.buyer_name}"]
    if inv.buyer_address:
        meta_l.append(inv.buyer_address.replace("\n", ", "))
    if inv.buyer_gstin:
        meta_l.append(f"GSTIN: {inv.buyer_gstin}")
    if inv.bill_to == "account" and inv.guest_name:
        meta_l.append(f"Guest: {inv.guest_name}")
    meta_l.append(f"Stay: {inv.stay}")
    meta_r = [f"<b>{'Invoice' if inv.doc_type == 'INV' else 'Credit note'} no.:</b> {inv.number}",
              f"<b>Date:</b> {inv.date:%d %b %Y}",
              f"<b>Booking:</b> {inv.booking.booking_no}",
              f"<b>Place of supply:</b> {inv.place_of_supply or '–'}"
              + (f" ({inv.place_of_supply_code})" if inv.place_of_supply_code else "")]
    if inv.due_date:
        meta_r.append(f"<b>Payment due by:</b> {inv.due_date:%d %b %Y}")
    if inv.cancels_id:
        meta_r.append(f"<b>Against invoice:</b> {inv.cancels.number} of {inv.cancels.date:%d %b %Y}")
        meta_r.append(f"<b>Reason:</b> {inv.cancel_reason}")
    story.append(_grid([[Paragraph("<br/>".join(meta_l), BODY), Paragraph("<br/>".join(meta_r), BODY)]],
                       [W * 0.55, W * 0.45], header=False,
                       extra=[("BOX", (0, 0), (-1, -1), 0.5, LINE), ("LINEBEFORE", (1, 0), (1, 0), 0.5, LINE),
                              ("LEFTPADDING", (0, 0), (-1, -1), 6), ("TOPPADDING", (0, 0), (-1, -1), 5),
                              ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
    story.append(Spacer(1, 4 * mm))

    rows = [["#", "Description", "SAC", "Qty", "Rate", "Taxable", "CGST", "SGST", "Total"]]
    for n, ln in enumerate(inv.lines.all(), 1):
        rows.append([str(n), Paragraph(ln.description, BODY), ln.sac, _qty(ln.quantity), _inr(ln.rate),
                     _inr(ln.taxable_amount),
                     Paragraph(f"{_inr(ln.cgst_amount)}<br/><font color='#6b7280' size='6.5'>{ln.cgst_percent:g}%</font>",
                               RIGHT),
                     Paragraph(f"{_inr(ln.sgst_amount)}<br/><font color='#6b7280' size='6.5'>{ln.sgst_percent:g}%</font>",
                               RIGHT),
                     _inr(ln.total)])
    rows.append(["", Paragraph("<b>Total</b>", BODY), "", "", "", _inr(inv.taxable_amount), _inr(inv.cgst_amount),
                 _inr(inv.sgst_amount), _inr(inv.total_amount)])
    widths = [W * x for x in (0.04, 0.34, 0.07, 0.06, 0.1, 0.11, 0.09, 0.09, 0.1)]
    story.append(_grid(rows, widths, extra=[("ALIGN", (3, 0), (-1, -1), "RIGHT"),
                                            ("FONT", (0, -1), (-1, -1), "Helvetica-Bold", 8),
                                            ("BACKGROUND", (0, -1), (-1, -1), SOFT)]))
    story.append(Spacer(1, 3 * mm))

    # Tax summary by rate (as GST invoices show it).
    by_rate: dict = {}
    for ln in inv.lines.all():
        k = (ln.sac, ln.cgst_percent + ln.sgst_percent)
        r = by_rate.setdefault(k, [Decimal(0), Decimal(0), Decimal(0)])
        r[0] += ln.taxable_amount
        r[1] += ln.cgst_amount
        r[2] += ln.sgst_amount
    tax_rows = [["SAC", "GST rate", "Taxable value", "CGST", "SGST", "Total tax"]]
    for (sac, pct), (tv, c, s) in sorted(by_rate.items()):
        tax_rows.append([sac, f"{pct:g}%", _inr(tv), _inr(c), _inr(s), _inr(c + s)])
    tw = [W * x for x in (0.1, 0.1, 0.2, 0.15, 0.15, 0.15)]
    summary = [[Paragraph(f"<b>Amount in words:</b> {rupees_in_words(inv.total_amount)}", BODY),
                Paragraph(f"<b>Grand total: Rs {_inr(inv.total_amount)}</b>",
                          ParagraphStyle("g", parent=BODY, fontSize=10.5, leading=13, alignment=TA_RIGHT))]]
    story.append(_grid(tax_rows, tw, extra=[("ALIGN", (2, 0), (-1, -1), "RIGHT")]))
    story.append(Spacer(1, 3 * mm))
    story.append(_grid(summary, [W * 0.62, W * 0.38], header=False,
                       extra=[("BOX", (0, 0), (-1, -1), 0.5, LINE), ("TOPPADDING", (0, 0), (-1, -1), 6),
                              ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
    story.append(Spacer(1, 3 * mm))

    if inv.doc_type == "INV":
        paid = inv.booking.paid_amount
        story.append(Paragraph(f"Paid Rs {_inr(paid)} · Balance Rs {_inr(inv.total_amount - paid)}"
                               + (" (billed to the account above)" if inv.bill_to == "account" else ""), BODY))
    story.append(Paragraph("Tax is not payable on reverse charge. Accommodation is supplied where the guest house is, "
                           "so CGST and SGST apply.", SMALL))
    story.append(Spacer(1, 14 * mm))
    sign = [[Paragraph(org.invoice_footer if org and org.invoice_footer else "", SMALL),
             Paragraph(f"For {inv.seller_name}<br/><br/><br/>Authorised signatory", RIGHT)]]
    story.append(_grid(sign, [W * 0.55, W * 0.45], header=False,
                       extra=[("LINEBELOW", (0, 0), (-1, -1), 0, colors.white)]))
    story.append(Spacer(1, 4 * mm))
    story.append(Paragraph(f"Made by StayHub on {timezone.localtime():%d %b %Y %H:%M}"
                           + (f" by {inv.created_by.get_full_name()}" if inv.created_by_id else ""), SMALL))
    doc.build(story)
    return buf.getvalue()


def receipt_pdf(p) -> bytes:
    buf = BytesIO()
    b = p.booking
    is_in = p.kind in ("PAYMENT", "DEPOSIT")
    title = {"PAYMENT": "PAYMENT RECEIPT", "DEPOSIT": "SECURITY DEPOSIT RECEIPT", "REFUND": "REFUND VOUCHER",
             "DEP_RET": "DEPOSIT RETURN VOUCHER"}[p.kind]
    doc = _doc(buf, p.receipt_no or title)
    W = doc.width
    org = OrganisationProfile.objects.filter(is_active=True).first()
    story = [
        _grid([[Paragraph(f"<b>{org.legal_name if org else 'StayHub'}</b><br/>{b.property.name}"
                          + (f", {b.property.address}" if b.property.address else ""), BODY),
                Paragraph(f"<b>{title}</b>", ParagraphStyle("t", parent=H1, fontSize=13, alignment=TA_RIGHT))]],
              [W * 0.6, W * 0.4], header=False, extra=[("LINEBELOW", (0, 0), (-1, -1), 0, colors.white)]),
        Spacer(1, 5 * mm),
    ]
    rows = [
        ["Number", p.receipt_no or "–"],
        ["Date", f"{timezone.localtime(p.created_at):%d %b %Y %H:%M}"],
        ["Booking", f"{b.booking_no} · {b.check_in:%d %b} to {b.check_out:%d %b %Y}"],
        ["Received from" if is_in else "Paid to", b.guest.full_name + (f" ({b.account.name})" if b.account_id else "")],
        ["Amount", f"Rs {_inr(p.amount)}"],
        ["In words", rupees_in_words(p.amount)],
        ["Mode", p.mode.name + (f" · {p.reference}" if p.reference else "")],
    ]
    if p.note:
        rows.append(["Note", p.note])
    story.append(_grid([[k, Paragraph(v, BODY)] for k, v in rows], [W * 0.22, W * 0.78], header=False,
                       extra=[("TEXTCOLOR", (0, 0), (0, -1), MUTE), ("BOX", (0, 0), (-1, -1), 0.5, LINE),
                              ("LEFTPADDING", (0, 0), (-1, -1), 6), ("TOPPADDING", (0, 0), (-1, -1), 5),
                              ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]))
    story.append(Spacer(1, 16 * mm))
    story.append(_grid([[Paragraph("Guest signature" if not is_in else "", SMALL),
                         Paragraph(f"{'Received by' if is_in else 'Paid by'}: "
                                   f"{p.received_by.get_full_name() if p.received_by_id else ''}", RIGHT)]],
                       [W * 0.5, W * 0.5], header=False, extra=[("LINEBELOW", (0, 0), (-1, -1), 0, colors.white)]))
    doc.build(story)
    return buf.getvalue()
