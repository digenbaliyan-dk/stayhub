"""
Rules about guests: finding one again, and the block list.

A block belongs to the mobile number, not to one spelling of the name: every profile with that number
counts as blocked. A new booking for a blocked guest waits for head office (approval type BLOCKED);
bookings made before the block stay as they are.
"""

from __future__ import annotations

from django.db.models import QuerySet
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied

from apps.core.scoping import FULL, is_super, module_access, user_level

from . import services as S
from .models import ApprovalRequest, Booking, Guest, GuestLog, mobile_key

BLOCKED = "BLOCKED"


def same_number(mobile: str) -> QuerySet[Guest]:
    """Every profile with this mobile number, however it was typed."""
    key = mobile_key(mobile)
    return Guest.objects.filter(mobile_key=key) if key else Guest.objects.none()


def find(mobile: str, name: str) -> Guest | None:
    return same_number(mobile).filter(full_name__iexact=name.strip()).order_by("id").first()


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
