"""Letters to departments and companies: allotment of rooms, and regret."""

from __future__ import annotations

from collections import Counter
from io import BytesIO
from xml.sax.saxutils import escape

from django.utils import timezone
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, Spacer

from apps.billing.pdf import BODY, H1, SMALL, _doc, _grid, _inr
from apps.system.models import OrganisationProfile

TEXT = ParagraphStyle("letter", parent=BODY, fontSize=10, leading=14.5, spaceAfter=7)
CENTRE = ParagraphStyle("centre", parent=SMALL, alignment=TA_CENTER)
SIGN = ParagraphStyle("sign", parent=TEXT, alignment=TA_RIGHT)


def _p(text: str, style=TEXT):
    return Paragraph(escape(text), style)


def _letter(title: str, ref: str, day, account, contact: str, subject: str, their_ref: str, body: list, signer) -> bytes:
    buf = BytesIO()
    doc = _doc(buf, title)
    org = OrganisationProfile.objects.filter(is_active=True).first()
    name = org.legal_name if org else "StayHub"
    head = ParagraphStyle("lh", parent=H1, alignment=TA_CENTER)
    story = [_p(name, head), Spacer(1, 1.5 * mm),
             _grid([[_p(f"GSTIN {org.gstin}" if org and org.gstin else "", CENTRE)]], [doc.width], header=False),
             Spacer(1, 4 * mm),
             _grid([[_p(f"No. {ref}"), _p(f"Date: {day:%d %b %Y}", SIGN)]], [doc.width / 2] * 2, header=False,
                   extra=[("LINEBELOW", (0, 0), (-1, -1), 0, colors.white)]),
             _p("To,"),
             Paragraph("<br/>".join(escape(x) for x in [contact, account.name, *account.billing_address.splitlines()]
                                    if x.strip()), TEXT),
             Paragraph(f"<b>Subject: {escape(subject)}</b>", TEXT)]
    if their_ref:
        story.append(_p(f"Reference: {their_ref}"))
    story.append(_p("Sir / Madam,"))
    story += body
    story += [Spacer(1, 14 * mm),
              Paragraph(f"{escape(signer.get_full_name()) if signer else ''}<br/>For {escape(name)}", SIGN),
              Spacer(1, 6 * mm), _p(f"Made by StayHub on {timezone.localtime():%d %b %Y, %H:%M}", SMALL)]
    doc.build(story)
    return buf.getvalue()


def _contact(account) -> str:
    c = account.contacts.filter(is_active=True).order_by("-can_authorise_bookings", "id").first()
    return (c.designation or c.name) if c else ""


def allotment_letter(b) -> bytes:
    req = getattr(b, "requisition", None)
    prop = b.property
    their = f"Your letter no. {b.requisition_ref}" if b.requisition_ref else ""
    if req and their:
        their += f" dated {req.letter_date:%d %b %Y}"
    lines = list(b.rooms.select_related("room_category"))
    kinds = Counter((ln.room_category.name, ln.net_rate, ln.room_category.sold_per_bed) for ln in lines)
    rooms = [["Accommodation", "Number", "Rate per night (Rs)", "Nights"]]
    for (name, rate, bed), n in kinds.items():
        rooms.append([_p(name, BODY), f"{n} bed{'s' if n > 1 else ''}" if bed else str(n),
                      "Complimentary" if b.rate_type == "free" else _inr(rate), str(b.nights)])
    width = 182 * mm
    body = [_p(f"The following accommodation is allotted at {prop.name} from {b.check_in:%d %b %Y} "
               f"to {b.check_out:%d %b %Y}" + (f" for {b.purpose}" if b.purpose else "") + "."),
            _grid(rooms, [width * x for x in (0.4, 0.2, 0.25, 0.15)], extra=[("ALIGN", (1, 0), (-1, -1), "RIGHT")]),
            Spacer(1, 4 * mm)]
    people = [["", "Name", "Designation"], ["1", _p(b.guest.full_name, BODY), _p(b.guest.designation, BODY)]]
    for n, m in enumerate(b.members.all(), 2):
        people.append([str(n), _p(m.name, BODY), _p(m.designation, BODY)])
    body += [_grid(people, [width * x for x in (0.06, 0.5, 0.44)]), Spacer(1, 4 * mm)]
    points = [f"Booking number: {b.booking_no}. Please quote it on arrival.",
              f"Check-in from {prop.check_in_time:%I:%M %p}, check-out by {prop.check_out_time:%I:%M %p}."]
    if b.guest_category.needs_id:
        points.append("Please carry an identity proof.")
    if b.meal_plan_id:
        points.append(f"Meals: {b.meal_plan.name}.")
    if b.rate_type == "free" and not b.total_amount:
        points.append("The stay is complimentary. Extra services are charged.")
    elif b.account_id and not b.pay_at_desk:
        points.append(f"Estimated bill Rs {_inr(b.total_amount)} with GST. It will be sent to your office after the "
                      f"stay and is payable within {b.account.payment_terms_days} days of the bill.")
    else:
        points.append(f"Estimated bill Rs {_inr(b.total_amount)} with GST, to be paid at the guest house before "
                      "check-out.")
    points.append("If the visit is cancelled or changed, please tell us in writing as early as possible.")
    body += [_p(f"{n}. {t}") for n, t in enumerate(points, 1)]
    if prop.phone:
        body.append(_p(f"Guest house phone: {prop.phone}"))
    signer = req.decided_by if req else b.created_by
    account = b.account or (req.account if req else None)
    day = timezone.localtime(req.decided_at if req and req.decided_at else b.created_at).date()
    if account is None:  # a requisition number typed on a booking the guest pays for
        from apps.guests.models import Account

        account = Account(name=b.guest.full_name)
        contact = b.guest.designation
    else:
        contact = _contact(account)
    return _letter(f"Allotment {b.booking_no}", f"ALT/{b.booking_no}", day, account, contact,
                   f"Allotment of accommodation at {prop.name}", their, body, signer)


def regret_letter(req) -> bytes:
    body = [_p(f"Your request for accommodation at {req.property.name} from {req.check_in:%d %b %Y} to "
               f"{req.check_out:%d %b %Y} has been considered. We regret that it cannot be accepted."),
            _p(f"Reason: {req.reply_note}"),
            _p("You are welcome to write to us again with other dates or another guest house.")]
    return _letter(f"Reply {req.req_no}", req.req_no, timezone.localtime(req.decided_at).date(), req.account,
                   _contact(req.account), f"Request for accommodation at {req.property.name}",
                   f"Your letter no. {req.letter_no} dated {req.letter_date:%d %b %Y}", body, req.decided_by)
