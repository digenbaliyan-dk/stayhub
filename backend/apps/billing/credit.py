"""
Credit of departments and companies: how much of an account's limit is used, and what happens above it.

A booking billed to an account uses its credit from the day it is booked, not only from the day the
invoice is made. Used credit = unpaid invoices + stays booked or in house that are not invoiced yet.
Above the limit the booking waits for head office (approval type CREDIT). A limit of 0 means no limit.
"""

from __future__ import annotations

from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal

from django.db.models import Max, Q, Sum
from django.utils import timezone

from apps.bookings import services as BS
from apps.bookings.models import ApprovalRequest, Booking
from apps.core.scoping import is_super

from .models import FolioCharge
from .services import SETTLED, ZERO, account_outstanding, active_invoice, paid_by_booking

CREDIT = "CREDIT"


def unbilled(qs=None) -> dict[int, Decimal]:
    """{account id: what its stays without an invoice will add to its bills}. Stays paid at the desk are left out."""
    st = Booking.Status
    rows = list((qs if qs is not None else Booking.objects.all())
                .filter(account__isnull=False, pay_at_desk=False)
                .filter(Q(status__in=Booking.HOLDING)
                        | Q(status=st.CHECKED_OUT, charges__is_void=False, charges__invoice=None))
                .order_by().distinct().values_list("id", "account_id", "status", "total_amount"))
    here = [r[0] for r in rows if r[2] in (st.CHECKED_IN, st.CHECKED_OUT)]
    folio = dict(FolioCharge.objects.filter(booking__in=here, is_void=False).order_by().values("booking")
                 .annotate(t=Sum("total")).values_list("booking", "t"))
    paid = paid_by_booking([r[0] for r in rows])
    out: dict[int, Decimal] = defaultdict(Decimal)
    for bid, acc, _, total in rows:
        out[acc] += max(ZERO, folio.get(bid, total) - paid.get(bid, ZERO))
    return out


def position(account, amount: Decimal, exclude: Booking | None = None) -> dict:
    """Where the account stands if ``amount`` more is billed to it."""
    qs = Booking.objects.filter(account=account)
    if exclude is not None:
        qs = qs.exclude(pk=exclude.pk)
    owed, booked = account_outstanding(account), unbilled(qs).get(account.id, ZERO)
    after = owed + booked + amount
    return {"limit": account.credit_limit, "owed": owed, "booked": booked, "after": after,
            "over": bool(account.credit_limit and amount > SETTLED and after > account.credit_limit)}


def reason(account, pos: dict) -> str:
    after, limit = (pos[k].quantize(Decimal(1), ROUND_HALF_UP) for k in ("after", "limit"))  # as on the screen
    text = f"{account.name}: this takes it to Rs {after:,} against a credit limit of Rs {limit:,}."
    return text if len(text) <= 250 else text[-250:]


def may_exceed(user, amount: Decimal) -> bool:
    """May this user go above a credit limit by themselves (Super admin, or a role with a CREDIT limit)?"""
    if is_super(user):
        return True
    lim = BS._limit(user, CREDIT)
    return lim is not None and (lim.max_amount is None or amount <= lim.max_amount)


def approved_amount(b: Booking) -> Decimal:
    """Credit above the limit that was approved for this booking."""
    return b.approvals.filter(approval_type__code=CREDIT, status=ApprovalRequest.Status.APPROVED) \
        .aggregate(m=Max("amount"))["m"] or ZERO


def check_booking(b: Booking, user) -> None:
    """
    After a booking is made or changed: ask for approval if it goes above the account's credit limit,
    and take back an earlier request that no longer applies.
    """
    if not b.account_id or active_invoice(b):
        return
    waiting = ApprovalRequest.Status.PENDING
    amount = ZERO if b.pay_at_desk else b.balance
    pos = position(b.account, amount, exclude=b)
    b.approvals.filter(approval_type__code=CREDIT, status=waiting).update(
        status=ApprovalRequest.Status.WITHDRAWN, note="Booking changed")
    if pos["over"] and amount > approved_amount(b):
        BS.create_approvals(b, user, [{"type": CREDIT, "amount": amount, "percent": None,
                                       "reason": reason(b.account, pos)}])
        if may_exceed(user, amount):  # allowed by their own right; kept on record
            b.approvals.filter(approval_type__code=CREDIT, status=waiting).update(
                status=ApprovalRequest.Status.APPROVED, decided_by=user, decided_at=timezone.now(),
                note="Within the booker's own right")
        elif b.status != Booking.Status.PENDING:
            b.status = Booking.Status.PENDING
            b.save(update_fields=["status", "updated_at"])
    BS.after_decision(b)
