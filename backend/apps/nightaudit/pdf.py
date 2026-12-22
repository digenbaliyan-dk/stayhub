"""The printable day-end report of one closed day (A4), signed by the guest house and kept on file."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from io import BytesIO
from xml.sax.saxutils import escape

from django.utils import timezone
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, Spacer, Table, TableStyle

from apps.billing.pdf import BODY, H1, SMALL, SOFT, _doc, _grid, _inr
from apps.system.models import OrganisationProfile

from .models import DayClose

H2 = ParagraphStyle("h2", parent=BODY, fontName="Helvetica-Bold", fontSize=9.5, leading=12, spaceBefore=8, spaceAfter=3)
TITLE = ParagraphStyle("title", parent=H1, fontSize=13, alignment=TA_RIGHT)


def _p(text, style=BODY):
    # The standard PDF font has no rupee sign.
    return Paragraph(escape(str(text).replace("₹", "Rs ")), style)


def _money(head: str, rows: list[list], width: float, total: list | None = None):
    """A table with the first column wide and money columns on the right."""
    cols = head.split("|")
    data = [cols] + rows + ([total] if total else [])
    first = width * (0.34 if len(cols) > 3 else 0.5)
    rest = (width - first) / (len(cols) - 1)
    extra = [("ALIGN", (1, 0), (-1, -1), "RIGHT")]
    if total:
        extra += [("FONT", (0, -1), (-1, -1), "Helvetica-Bold", 8), ("BACKGROUND", (0, -1), (-1, -1), SOFT)]
    return _grid(data, [first] + [rest] * (len(cols) - 1), extra=extra)


def _pair(left: list, right: list, w: float):
    t = Table([[left, right]], colWidths=[w / 2, w / 2], hAlign="LEFT")
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (0, 0), 0),
                           ("RIGHTPADDING", (1, 0), (1, 0), 0), ("TOPPADDING", (0, 0), (-1, -1), 0),
                           ("BOTTOMPADDING", (0, 0), (-1, -1), 0)]))
    return t


def day_end_pdf(c: DayClose) -> bytes:
    f = c.figures
    buf = BytesIO()
    doc = _doc(buf, f"Day-end report {c.property.name} {c.date}")
    w = doc.width
    half = w / 2 - 6
    org = OrganisationProfile.objects.filter(is_active=True).first()
    rooms, move, month = f["rooms"], f["movement"], f["month"]
    story = [
        _grid([[Paragraph(f"<b>{escape(org.legal_name if org else 'StayHub')}</b><br/>{escape(c.property.name)}", BODY),
                Paragraph("DAY-END REPORT", TITLE)],
               [_p(f"Business day: {c.date:%A, %d %B %Y}"), _p(c.number, ParagraphStyle("r", parent=SMALL,
                                                                                         alignment=TA_RIGHT))]],
              [w * 0.6, w * 0.4], header=False),
    ]
    if c.status == DayClose.Status.REOPENED:
        story.append(_p(f"NOT VALID: this day was reopened on {timezone.localtime(c.reopened_at):%d %b %Y %H:%M}. "
                        f"Reason: {c.reopen_reason}", H2))
    story.append(Spacer(1, 3 * mm))
    story.append(_pair(
        [_p("Rooms", H2), _money("|Number", [
            ["Rooms and beds", rooms["total"]], ["Sold", rooms["sold"]], ["Of which govt rate", rooms["govt"]],
            ["Of which complimentary", rooms["complimentary"]], ["Out of order", rooms["out_of_order"]],
            ["Free", rooms["free"]], ["Occupancy", f"{rooms['occupancy']}%"], ["Guests in house", rooms["guests"]]],
            half)],
        [_p("Guests and rates", H2), _money("|Value", [
            ["Bookings arrived", move["arrived"]], ["Bookings left", move["left"]], ["No-shows", move["no_shows"]],
            ["Cancelled", move["cancelled"]], ["Average room rate (Rs)", _inr(f["adr"])],
            ["Revenue per available room (Rs)", _inr(f["revpar"])],
            [f"Month so far: {month['days']} day{'s' if month['days'] != 1 else ''} closed (Rs)",
             _inr(month["revenue"])],
            ["Month so far: room revenue (Rs)", _inr(month["room_revenue"])]], half)], w))
    t = f["revenue_total"]
    story += [_p("Revenue of the day (Rs)", H2),
              _money("Charge|Taxable value|GST|Total",
                     [[_p(h["name"]), _inr(h["taxable"]), _inr(h["gst"]), _inr(h["total"])] for h in f["revenue"]], w,
                     ["Total", _inr(t["taxable"]), _inr(t["gst"]), _inr(t["total"])])]
    m = f["money"]
    s = m["totals"]
    story += [_p("Money by payment mode (Rs)", H2),
              _money("Mode|Payments|Deposits|Refunds|Deposits back|Net",
                     [[x["mode"], _inr(x["received"]), _inr(x["deposits"]), _inr(x["refunds"]),
                       _inr(x["deposits_returned"]), _inr(x["net"])] for x in m["modes"] if x["count"]], w,
                     ["Total", _inr(s["received"]), _inr(s["deposits"]), _inr(s["refunds"]),
                      _inr(s["deposits_returned"]), _inr(s["net"])])]
    inv, food = m["invoices"], m["restaurant"]
    cash = [["In the drawer at the start", _inr(c.opening_cash)], ["Cash received less paid out", _inr(c.cash_net)],
            ["Expected", _inr(c.expected_cash)], ["Counted", _inr(c.counted_cash)],
            ["Difference" + (" (short)" if c.difference < 0 else " (extra)" if c.difference > 0 else ""),
             _inr(c.difference)],
            ["To the bank or handed over", _inr(c.deposited)]]
    papers = [[f"Tax invoices ({inv['count']})", _inr(inv["total"])],
              ["Of which on department credit", _inr(inv["billed_to_accounts"])],
              [f"Credit notes ({inv['credit_notes']})", _inr(inv["credit_notes_total"])],
              [f"Restaurant bills ({food['count']})", _inr(food["total"])],
              [f"Restaurant bills cancelled ({food['credit_notes']})", _inr(food["credit_notes_total"])],
              ["Owed by guests in house", _inr(f["guests_owe"])]]
    story.append(Spacer(1, 3 * mm))
    story.append(_pair([_p("Cash count", H2), _money("|Rs", cash, half, ["Left in the drawer", _inr(c.closing_cash)])],
                       [_p("Invoices and dues", H2), _money("|Rs", papers, half)], w))
    lines = [f"{label}: {text}" for label, text in (
        ("Why the cash differs", c.difference_reason), ("Deposit reference", c.deposit_reference),
        ("Notes counted", ", ".join(f"{n} x Rs {k}" for k, n in sorted(c.notes_count.items(), key=lambda x: -int(x[0])))),
        ("Note", c.note)) if text]
    story += [Spacer(1, 2 * mm)] + [_p(x) for x in lines]
    if f["voids"]:
        story += [_p("Charges removed from folios", H2),
                  _grid([["Booking", "Charge", "Reason", "By", "Rs"]] +
                        [[v["booking_no"], _p(v["description"]), _p(v["reason"]), _p(v["by"]), _inr(v["total"])]
                         for v in f["voids"]], [w * x for x in (0.13, 0.35, 0.25, 0.15, 0.12)],
                        extra=[("ALIGN", (4, 0), (4, -1), "RIGHT")])]
    if f["guests"]:
        story += [_p("Guests in house", H2),
                  _grid([["Room", "Guest", "Booking", "Leaves", "Owed so far (Rs)"]] +
                        [[_p(g["rooms"]), _p(g["guest_name"]), g["booking_no"], f"{date.fromisoformat(str(g['check_out'])):%d %b}",
                          _inr(Decimal(str(g["owed"])))] for g in f["guests"]],
                        [w * x for x in (0.22, 0.32, 0.16, 0.12, 0.18)], extra=[("ALIGN", (4, 0), (4, -1), "RIGHT")])]
    who = c.closed_by.get_full_name() if c.closed_by_id else ""
    story += [Spacer(1, 14 * mm),
              _grid([["Counted by", "Checked by (manager)"]], [w / 2, w / 2], header=False),
              Spacer(1, 2 * mm),
              _p(f"Closed in StayHub on {timezone.localtime(c.closed_at):%d %b %Y %H:%M}" + (f" by {who}" if who else "")
                 + ". Revenue is before GST where it says taxable value.", SMALL)]
    doc.build(story)
    return buf.getvalue()
