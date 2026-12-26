"""Figures for department and company accounts: what they owe, credit used, statement of account."""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from decimal import Decimal

from django.utils import timezone

from apps.billing import credit as C
from apps.billing.models import Invoice
from apps.billing.services import ZERO, credit_invoices
from apps.bookings.models import Booking, Payment
from apps.core.scoping import scope_queryset
from apps.guests.models import Account
from apps.reports.table import Col, Table


def figures(user) -> dict[int, dict]:
    """
    {account id: {due, overdue, bills, unbilled, used}}.

    due, overdue and unbilled are for the user's own part of the organisation. ``used`` is the credit
    used at every guest house, because the credit limit covers all of them.
    """
    out: dict[int, dict] = defaultdict(lambda: {"due": ZERO, "overdue": ZERO, "bills": 0, "unbilled": ZERO,
                                                "used": ZERO})
    for r in credit_invoices(scope_queryset(Invoice.objects.all(), user)):
        f = out[r["invoice"].account_id]
        f["due"] += r["due"]
        f["bills"] += 1
        if r["overdue"]:
            f["overdue"] += r["due"]
    for acc, amount in C.unbilled(scope_queryset(Booking.objects.all(), user)).items():
        out[acc]["unbilled"] = amount
    for r in credit_invoices(Invoice.objects.filter(account__credit_limit__gt=0)):
        out[r["invoice"].account_id]["used"] += r["due"]
    for acc, amount in C.unbilled(Booking.objects.filter(account__credit_limit__gt=0)).items():
        out[acc]["used"] += amount
    return out


def statement(account: Account, user, start: date, end: date) -> tuple[Table, dict]:
    """
    Bills, credit notes and payments of one account between two dates, with a running balance.

    Money paid before the bill (an advance) counts on the day of the bill, so the closing balance is
    what the account owes on bills. Advances for stays not billed yet are not in it.
    """
    invs = list(scope_queryset(Invoice.objects.filter(account=account, bill_to="account"), user)
                .select_related("property", "booking", "cancels").order_by("date", "id"))
    lines = []  # date, order, document, details, guest house, debit, credit
    live = {}
    for i in invs:
        credit = i.doc_type == "CRN"
        if i.doc_type == "INV" and i.status == Invoice.Status.ISSUED:
            live[i.booking_id] = i
        lines.append((i.date, 1 if credit else 0, i.number,
                      f"Credit note for {i.cancels.number}" if credit else f"{i.guest_name} · {i.stay}",
                      i.property.short_name, ZERO if credit else i.total_amount, i.total_amount if credit else ZERO))
    for p in Payment.objects.filter(booking__in=live, kind__in=["PAYMENT", "REFUND"]).select_related("mode"):
        i = live[p.booking_id]
        back = p.kind == "REFUND"
        early = p.business_date < i.date
        text = f"{'Refund' if back else 'Advance' if early else 'Payment'} for {i.number}, {p.mode.name}" \
               + (f" {p.reference}" if p.reference else "")
        lines.append((max(p.business_date, i.date), 2, p.receipt_no, text, i.property.short_name,
                      p.amount if back else ZERO, ZERO if back else p.amount))
    lines.sort(key=lambda x: x[:3])
    balance = sum((x[5] - x[6] for x in lines if x[0] < start), ZERO)
    opening = balance
    rows = [[start, "", "Opening balance", "", None, None, balance]]
    billed = received = Decimal(0)
    for day, _, no, text, prop, dr, cr in lines:
        if start <= day <= end:
            balance += dr - cr
            billed += dr
            received += cr
            rows.append([day, no, text, prop, dr or None, cr or None, balance])
    cols = [Col("Date", "date"), Col("Document"), Col("Details"), Col("Guest house"), Col("Billed", "money"),
            Col("Received", "money"), Col("Balance", "money")]
    table = Table("Statement of account", cols, rows,
                  totals=["Closing", "", "", "", billed, received, balance])
    return table, {"opening": opening, "billed": billed, "received": received, "closing": balance}


def ageing(account: Account, user, today: date | None = None) -> dict[str, Decimal]:
    out = {k: ZERO for k in ("0-30", "31-60", "61-90", "90+")}
    for r in credit_invoices(scope_queryset(Invoice.objects.filter(account=account), user), today or timezone.localdate()):
        out[r["bucket"]] += r["due"]
    return out
