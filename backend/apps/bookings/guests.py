"""
Rules about guests: finding one again, who is a VIP, and the block list.

A block belongs to the mobile number, not to one spelling of the name: every profile with that number
counts as blocked. A new booking for a blocked guest waits for head office (approval type BLOCKED);
bookings made before the block stay as they are.
"""

from __future__ import annotations

from decimal import Decimal

from django.db.models import (Count, DecimalField, DurationField, ExpressionWrapper, F, Max, OuterRef, Q, QuerySet,
                              Subquery, Sum, Value)
from django.db.models.functions import Coalesce
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied

from apps.billing.models import FolioCharge
from apps.core.scoping import FULL, is_super, module_access, scope_queryset, user_level
from apps.system.models import GeneralSetting

from . import services as S
from .models import ApprovalRequest, Booking, Guest, GuestLog, mobile_key

BLOCKED = "BLOCKED"
ZERO = Decimal(0)
MONEY = DecimalField(max_digits=14, decimal_places=2)
STAYED = (Booking.Status.CHECKED_IN, Booking.Status.CHECKED_OUT)


def same_number(mobile: str) -> QuerySet[Guest]:
    """Every profile with this mobile number, however it was typed."""
    key = mobile_key(mobile)
    return Guest.objects.filter(mobile_key=key) if key else Guest.objects.none()


def find(mobile: str, name: str) -> Guest | None:
    return same_number(mobile).filter(full_name__iexact=name.strip()).order_by("id").first()


def vip_spend() -> Decimal:
    """A guest who spent this much is a VIP (general setting guest_vip_spend, 0 = off)."""
    value = GeneralSetting.objects.filter(key="guest_vip_spend", is_active=True).values_list("value", flat=True).first()
    try:
        return Decimal(int(value)) if value is not None else Decimal(40000)
    except ValueError:
        return Decimal(40000)


def figures(user):
    """One row per guest with a booking in the user's scope: stays, nights, spend, last stay."""
    stayed = Q(status__in=STAYED)
    own = stayed & (Q(account=None) | Q(pay_at_desk=True))
    folio = (FolioCharge.objects.filter(booking=OuterRef("pk"), is_void=False).order_by().values("booking")
             .annotate(t=Sum("total")).values("t"))
    return (scope_queryset(Booking.objects.all(), user).order_by()
            .annotate(length=ExpressionWrapper(F("check_out") - F("check_in"), output_field=DurationField()),
                      cost=Coalesce(Subquery(folio, output_field=MONEY), F("total_amount"), output_field=MONEY))
            .values("guest")
            .annotate(stays=Count("id", filter=stayed), nights=Sum("length", filter=stayed),
                      spend=Coalesce(Sum("cost", filter=own), Value(ZERO), output_field=MONEY),
                      last=Max("check_in", filter=stayed),
                      in_house=Count("id", filter=Q(status=Booking.Status.CHECKED_IN))))


def vip_filter(limit: Decimal) -> Q:
    q = Q(guest__is_vip=True)
    return q | Q(spend__gte=limit) if limit else q


def vips(ids, user) -> set[int]:
    """Which of these guests are VIPs: marked by a manager, or by what they spent in the user's scope."""
    marked = set(Guest.objects.filter(pk__in=ids, is_vip=True).values_list("pk", flat=True))
    limit = vip_spend()
    if not limit:
        return marked
    return marked | set(figures(user).filter(guest__in=ids, spend__gte=limit).values_list("guest", flat=True))


def block_of(guest: Guest) -> Guest | None:
    """The blocked profile that stops this guest: their own, or another one with the same number."""
    if guest.is_blocked:
        return guest
    return same_number(guest.mobile).filter(is_blocked=True).order_by("id").first()


def block_text(blocked: Guest) -> str:
    why = blocked.block_reason.name if blocked.block_reason_id else "no reason given"
    return f"{why}: {blocked.block_note}" if blocked.block_note else why


def may_allow(user) -> bool:
    """May this user book a blocked guest without asking (Super admin, or a role or person with the BLOCKED right)?"""
    return is_super(user) or S._limit(user, BLOCKED) is not None or user.approval_rights.filter(code=BLOCKED).exists()


def may_block(user) -> bool:
    """Guest house manager and above."""
    return is_super(user) or (module_access(user, "GUESTS") == FULL and user_level(user) <= 4)


def may_unblock(user, guest: Guest) -> bool:
    """Whoever may allow a blocked guest, or the role named on the block reason."""
    if not guest.is_blocked:
        return False
    role = guest.block_reason.unblock_role_id if guest.block_reason_id else None
    return may_allow(user) or bool(role and role == user.role_id and module_access(user, "GUESTS") == FULL)


def check_identity(guest: Guest, data: dict, user) -> None:
    """The name and number of a blocked guest stay as they are, or the block could be walked around."""
    if not guest.is_blocked or may_unblock(user, guest):
        return
    if mobile_key(data.get("mobile", guest.mobile)) != guest.mobile_key \
            or data.get("full_name", guest.full_name).strip().lower() != guest.full_name.lower():
        raise PermissionDenied("This guest is on the block list, so the name and mobile number cannot be changed. "
                               "Ask head office.")


def log(guest: Guest, action: str, user, text: str = "") -> None:
    GuestLog.objects.create(guest=guest, action=action, user=user, text=text[:300])


def check_booking(b: Booking, user) -> None:
    """A booking for a blocked guest waits for approval, once. Call after its other approvals are made."""
    blocked = block_of(b.guest)
    st = ApprovalRequest.Status
    if blocked is None or b.approvals.filter(approval_type__code=BLOCKED, status__in=[st.PENDING, st.APPROVED]).exists():
        return
    text = f"Guest is on the block list ({block_text(blocked)})."
    S.create_approvals(b, user, [{"type": BLOCKED, "amount": None, "percent": None,
                                  "reason": text if len(text) <= 250 else text[:249] + "…"}])
    if may_allow(user):  # allowed by their own right; kept on record
        b.approvals.filter(approval_type__code=BLOCKED, status=st.PENDING).update(
            status=st.APPROVED, decided_by=user, decided_at=timezone.now(), note="Within the booker's own right")
    elif b.status == Booking.Status.CONFIRMED:
        b.status = Booking.Status.PENDING
        b.save(update_fields=["status", "updated_at"])
