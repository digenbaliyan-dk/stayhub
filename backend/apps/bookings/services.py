"""
Booking rules in one place: availability, prices, approvals, refunds.

The API (``api.py``) and the demo data command both call these functions, so
a booking made from the screen and one made by a script follow the same rules.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.db.models import Count, Q
from django.utils import timezone

from apps.core.scoping import FULL, is_super, module_access, scope_queryset, user_level
from apps.finance.models import TaxRule
from apps.rooms.models import PropertyRoomCategory, RoomCategory
from apps.tariffs.models import BookingRule, CancellationPolicy, CancellationReason, ExtraBedPolicy
from apps.tariffs.services import RateBook, meal_price
from apps.users.models import ApprovalLimit, ApprovalType

from .models import ApprovalRequest, Booking, BookingRoom, GovtQuota

ZERO = Decimal(0)


def money(x) -> Decimal:
    return Decimal(x).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def nights_between(check_in: date, check_out: date) -> list[date]:
    return [check_in + timedelta(days=i) for i in range((check_out - check_in).days)]


# Availability --------------------------------------------------------------------------------

GOVT_RATES = ("govt", "free")


def is_govt_rate(rate_type: str) -> bool:
    return rate_type in GOVT_RATES


def quota_rooms(quotas, night: date, today: date) -> int:
    """Rooms kept for govt on ``night`` by these quota rows, unless the release window has started."""
    n = 0
    for q in quotas:
        if q.covers(night) and not (q.release_days and (night - today).days < q.release_days):
            n = max(n, q.rooms)
    return n


def night_counts(prop, start: date, end: date, exclude_booking=None) -> tuple[dict, dict]:
    """Rooms held per category per night, all bookings and govt-rate bookings: ({cat: {night: n}}, same for govt)."""
    lines = BookingRoom.objects.filter(
        booking__property=prop, booking__status__in=Booking.HOLDING,
        booking__check_in__lt=end, booking__check_out__gt=start,
    )
    if exclude_booking is not None:
        lines = lines.exclude(booking=exclude_booking)
    held: dict[int, dict[date, int]] = defaultdict(lambda: defaultdict(int))
    govt: dict[int, dict[date, int]] = defaultdict(lambda: defaultdict(int))
    for row in lines.values("room_category", "booking__check_in", "booking__check_out", "booking__rate_type") \
            .annotate(n=Count("id")):
        for d in nights_between(max(row["booking__check_in"], start), min(row["booking__check_out"], end)):
            held[row["room_category"]][d] += row["n"]
            if is_govt_rate(row["booking__rate_type"]):
                govt[row["room_category"]][d] += row["n"]
    return held, govt


def blocked_counts(prop, start: date, end: date, today=None) -> dict:
    """Rooms per category per night that maintenance tickets keep off sale (see housekeeping)."""
    from apps.housekeeping.services import blocked_counts as hk_blocked

    return hk_blocked(prop, start, end, today)


def active_quotas(prop) -> dict[int, list]:
    out: dict[int, list] = defaultdict(list)
    for q in GovtQuota.objects.filter(property=prop, is_active=True):
        out[q.room_category_id].append(q)
    return out


def free_by_night(prop, start: date, end: date, exclude_booking=None, today=None) -> dict[int, dict[date, tuple]]:
    """Per room category and night: (rooms not taken, how many of those are kept for govt)."""
    today = today or timezone.localdate()
    held, govt_held = night_counts(prop, start, end, exclude_booking)
    blocked = blocked_counts(prop, start, end, today)
    quotas = active_quotas(prop)
    return {cat_id: {d: (count - held[cat_id][d] - blocked[cat_id][d],
                         max(0, quota_rooms(quotas[cat_id], d, today) - govt_held[cat_id][d]))
                     for d in nights_between(start, end)}
            for cat_id, count in PropertyRoomCategory.objects.filter(property=prop, is_active=True, count__gt=0)
            .values_list("room_category", "count")}


def availability(prop, check_in: date, check_out: date, exclude_booking=None, govt: bool = False,
                 today=None) -> dict[int, dict]:
    """
    Free rooms (beds for a dormitory) per room category for the stay.

    ``free`` is the lowest number free on any night of the stay, because a guest
    needs the same room type every night. Bookings waiting for approval hold rooms too.
    Rooms a maintenance ticket puts out of order are not sold on those nights.

    Govt room quotas: on each night, quota rooms not yet taken by govt bookings are
    kept back from everyone else (``govt=False``). A govt booking (``govt=True``)
    may use them, and any other free room. ``kept_for_govt`` says how many rooms a
    non-govt booker cannot have on the busiest night because of the quota.
    """
    today = today or timezone.localdate()
    inventory = {
        p.room_category_id: p for p in PropertyRoomCategory.objects.filter(property=prop, is_active=True, count__gt=0)
        .select_related("room_category")
    }
    by_night = free_by_night(prop, check_in, check_out, exclude_booking, today)
    quotas = active_quotas(prop)
    out = {}
    for cat_id, prc in inventory.items():
        free_all = free_public = prc.count
        kept = 0
        for left, reserve in by_night[cat_id].values():
            free_all = min(free_all, left)
            if left - reserve < free_public:
                free_public, kept = left - reserve, min(reserve, max(0, left))
        free_all, free_public = max(0, free_all), max(0, free_public)
        out[cat_id] = {"room_category": cat_id, "code": prc.room_category.code,
                       "name": prc.room_category.name, "short_name": prc.room_category.short_name,
                       "sold_per_bed": prc.room_category.sold_per_bed, "max_occupancy": prc.room_category.max_occupancy,
                       "total": prc.count, "free": free_all if govt else free_public,
                       "kept_for_govt": 0 if govt else kept,
                       "govt_quota": max((q.rooms for q in quotas[cat_id]), default=0)}
    return out


# Prices --------------------------------------------------------------------------------------

def rate_type_for(guest_category, govt_grade=None) -> str:
    if govt_grade is not None and govt_grade.rate_type == "free":
        return "free"
    return guest_category.tariff_basis


def tax_for(amount_per_night: Decimal, charge_type: str) -> Decimal:
    """GST percent (CGST + SGST) for a room or food charge, from the Tax rule master."""
    for rule in TaxRule.objects.filter(charge_type=charge_type, is_active=True).order_by("tariff_from"):
        if amount_per_night >= rule.tariff_from and (rule.tariff_to is None or amount_per_night <= rule.tariff_to):
            return rule.cgst_percent + rule.sgst_percent
    return ZERO


@dataclass
class Quote:
    lines: list[dict] = field(default_factory=list)  # {room_category, rate, net_rate}
    room_amount: Decimal = ZERO
    discount_amount: Decimal = ZERO
    extra_amount: Decimal = ZERO
    meal_amount: Decimal = ZERO
    tax_amount: Decimal = ZERO
    total_amount: Decimal = ZERO
    rate_type: str = "public"
    errors: dict = field(default_factory=dict)

    def as_dict(self):
        return {"lines": [{**ln, "rate": str(ln["rate"]), "net_rate": str(ln["net_rate"])} for ln in self.lines],
                **{k: str(money(getattr(self, k))) for k in ("room_amount", "discount_amount", "extra_amount",
                                                       "meal_amount", "tax_amount", "total_amount")},
                "rate_type": self.rate_type}


def price(prop, check_in, check_out, rooms: dict[int, int], guest_category, adults=1, children=0, meal_plan=None,
          discount_percent=ZERO, govt_grade=None) -> Quote:
    """
    Work out the bill for a stay. ``rooms`` maps room category id -> how many rooms (beds for a dorm).

    Room rate per night comes from the rate card and any rate change for that night. Govt and public guests get their own rows;
    a complimentary stay is free. Extra adults beyond the rooms' occupancy pay the rate card's
    extra-adult charge. Meals are per person per night. GST comes from the Tax rule master.
    """
    q = Quote(rate_type=rate_type_for(guest_category, govt_grade))
    nights = nights_between(check_in, check_out)
    discount_percent = Decimal(discount_percent or 0)
    cats = {c.id: c for c in RoomCategory.objects.filter(pk__in=rooms)}
    capacity = 0
    room_tax = ZERO
    extra_rate = ZERO
    book = RateBook(prop, check_in, check_out)
    for cat_id, qty in rooms.items():
        cat = cats.get(cat_id)
        if cat is None or qty <= 0:
            continue
        capacity += (1 if cat.sold_per_bed else cat.max_occupancy) * qty
        total = ZERO
        tax = ZERO
        by_night = {}
        for night in nights:
            t = book.night(cat_id, guest_category, q.rate_type, night)
            if t is None:
                q.errors["rooms"] = f"No rate is set for {cat.short_name} at this guest house. Ask head office."
                return q
            r = ZERO if q.rate_type == "free" else t.rate
            by_night[night.isoformat()] = str(money(r))
            total += r
            extra_rate = max(extra_rate, ZERO if q.rate_type == "free" else t.extra_adult)
            net_night = money(r * (100 - discount_percent) / 100)
            tax += money(net_night * tax_for(net_night, "room") / 100)
        avg = money(total / len(nights)) if nights else ZERO
        net = money(avg * (100 - discount_percent) / 100)
        for _ in range(qty):
            q.lines.append({"room_category": cat.id, "code": cat.code, "name": cat.short_name, "rate": avg,
                            "net_rate": net, "nights": by_night})
        q.room_amount += total * qty
        room_tax += tax * qty
    q.discount_amount = money(q.room_amount * discount_percent / 100)

    policy = ExtraBedPolicy.objects.filter(Q(property=prop) | Q(property=None), is_active=True) \
        .order_by("property").first()
    extra_beds = (policy.max_extra_beds if policy else 1) * len([ln for ln in q.lines if not cats[ln["room_category"]].sold_per_bed])
    extra_adults = max(0, adults - capacity)
    if extra_adults > extra_beds:
        q.errors["adults"] = (f"{adults} adults do not fit: these rooms take {capacity}, plus {extra_beds} "
                              "on extra beds. Add a room.")
    q.extra_amount = money(extra_rate * extra_adults * len(nights))
    room_tax += money(q.extra_amount * tax_for(extra_rate, "room") / 100) if extra_rate else ZERO

    if meal_plan is not None and q.rate_type != "free":
        per_person, offered = meal_price(prop, meal_plan, rooms)
        if not offered:
            q.errors["meal_plan"] = f"{meal_plan.name} is not offered here for these rooms."
        q.meal_amount = money(per_person * (adults + children) * len(nights))
    meal_tax = money(q.meal_amount * tax_for(q.meal_amount, "food") / 100) if q.meal_amount else ZERO
    q.tax_amount = money(room_tax + meal_tax)
    q.total_amount = money(q.room_amount - q.discount_amount + q.extra_amount + q.meal_amount + q.tax_amount)
    return q


# Rules ---------------------------------------------------------------------------------------

def commission_for(source, q) -> Decimal | None:
    """What the booking site keeps on this quote (None for direct bookings)."""
    if source.channel_type != "ota":
        return None
    return money((q.room_amount - q.discount_amount + q.extra_amount + q.meal_amount) * source.commission_percent / 100)


def booking_rule(prop) -> BookingRule | None:
    return (BookingRule.objects.filter(Q(property=prop) | Q(property=None), is_active=True)
            .order_by("property").first())


def check_stay(prop, check_in, check_out, rooms: dict[int, int], govt_grade=None, today=None,
               exclude_booking=None, allow_past=False, rate_type: str = "public", officers: int = 1) -> dict:
    """
    Return problems with the stay as {field: message}; empty when it can be booked.

    ``officers`` is the number of people named in a group. A grade's room limit is per officer,
    so a party of 5 named officers may have 5 times as many rooms as one.
    """
    today = today or timezone.localdate()
    errors = {}
    if not prop.is_active or not prop.open_for_booking:
        errors["property"] = f"{prop.name} is not open for booking."
    if check_out <= check_in:
        errors["check_out"] = "Check-out must be after check-in."
        return errors
    if check_in < today and not allow_past:
        errors["check_in"] = "Check-in cannot be in the past."
    n = (check_out - check_in).days
    rule = booking_rule(prop)
    if rule:
        if n < rule.min_nights:
            errors["check_out"] = f"The minimum stay is {rule.min_nights} nights."
        if n > rule.max_nights:
            errors["check_out"] = f"The longest stay that can be booked is {rule.max_nights} nights."
        if (check_in - today).days > rule.advance_window_days:
            errors["check_in"] = f"Bookings open {rule.advance_window_days} days ahead."
    if not any(q > 0 for q in rooms.values()):
        errors["rooms"] = "Choose at least one room."
    if govt_grade is not None:
        allowed = set(govt_grade.allowed_room_categories.values_list("id", flat=True))
        if allowed and any(c not in allowed for c, q in rooms.items() if q > 0):
            errors["rooms"] = f"{govt_grade.name} may stay only in: " + ", ".join(
                govt_grade.allowed_room_categories.values_list("short_name", flat=True)) + "."
        if n > govt_grade.max_nights:
            errors["check_out"] = f"{govt_grade.name} may stay up to {govt_grade.max_nights} nights."
        if sum(rooms.values()) > govt_grade.max_rooms * max(1, officers):
            errors["rooms"] = (f"{govt_grade.name} may book up to {govt_grade.max_rooms} room(s) for each officer. "
                               "For a group, enter the names of the others.")
    free = availability(prop, check_in, check_out, exclude_booking, govt=is_govt_rate(rate_type), today=today)
    short = []
    for cat_id, qty in rooms.items():
        if qty <= 0:
            continue
        info = free.get(cat_id)
        if info is None:
            short.append("a room type this guest house does not have")
        elif info["free"] < qty:
            kept = f", {info['kept_for_govt']} more kept for govt bookings" if info["kept_for_govt"] else ""
            short.append(f"{info['short_name']} ({info['free']} free{kept})")
    if short:
        errors["rooms"] = "Not enough rooms on these dates: " + ", ".join(short) + "."
    return errors


# Approvals -----------------------------------------------------------------------------------

def _limit(user, type_code) -> ApprovalLimit | None:
    if not getattr(user, "role_id", None):
        return None
    return ApprovalLimit.objects.filter(approval_type__code=type_code, role_id=user.role_id, is_active=True).first()


def own_discount_limit(user) -> Decimal:
    """Highest discount % the user may give without asking anyone."""
    if is_super(user):
        return Decimal(100)
    lim = _limit(user, "DISCOUNT")
    if lim is None:
        return ZERO
    return lim.max_percent if lim.max_percent is not None else Decimal(100)


def own_refund_limit(user) -> Decimal | None:
    """Highest refund (Rs) the user may give without asking. None = no limit."""
    if is_super(user):
        return None
    lim = _limit(user, "REFUND")
    if lim is None:
        return ZERO
    return lim.max_amount


def approvals_needed(user, rate_type: str, discount_percent: Decimal, discount_type=None,
                     guest_category=None) -> list[dict]:
    """Approval requests a new booking needs, given who is booking it."""
    needed = []
    if rate_type in ("govt", "free") and not (is_super(user) or user.govt_rate_eligible):
        label = "Complimentary stay" if rate_type == "free" else "Govt rate"
        needed.append({"type": "GOVT", "percent": None, "amount": None,
                       "reason": f"{label} for {guest_category.name if guest_category else 'guest'}: "
                                 "booker is not govt-rate eligible."})
    discount_percent = Decimal(discount_percent or 0)
    if discount_percent > 0:
        must_ask = bool(discount_type and discount_type.needs_approval)
        over = discount_percent > own_discount_limit(user)
        if (must_ask or over) and not is_super(user):
            why = f"{discount_type.name} always needs approval" if must_ask and not over else \
                f"above your limit of {own_discount_limit(user):g}%"
            needed.append({"type": "DISCOUNT", "percent": discount_percent, "amount": None,
                           "reason": f"Discount {discount_percent:g}%: {why}."})
    return needed


def can_decide(user, req: ApprovalRequest) -> tuple[bool, str]:
    """May ``user`` approve or reject this request? Returns (yes/no, why not)."""
    if req.status != ApprovalRequest.Status.PENDING:
        return False, "Already decided."
    if not is_super(user):
        if module_access(user, "APPROVALS") != FULL:
            return False, "Your role has no access to approvals."
        if req.requested_by_id == user.id:
            return False, "You cannot approve your own request."
        if not scope_queryset(Booking.objects.filter(pk=req.booking_id), user).exists():
            return False, "This guest house is outside your part of the organisation."
        code = req.approval_type.code
        has_right = user.approval_rights.filter(code=code).exists()
        lim = _limit(user, code)
        if not has_right and lim is None:
            return False, f"You do not have the right to approve {req.approval_type.name.lower()} requests."
        if lim is not None and not has_right:
            if req.percent is not None and lim.max_percent is not None and req.percent > lim.max_percent:
                return False, f"Above your limit of {lim.max_percent:g}%."
            if req.amount is not None and lim.max_amount is not None and req.amount > lim.max_amount:
                return False, f"Above your limit of Rs {lim.max_amount:,.0f}."
        if req.booking.created_by_id and req.booking.created_by_id == user.id and user_level(user) > 2:
            return False, "You cannot approve a booking you made."
    return True, ""


def create_approvals(booking: Booking, user, needed: list[dict]) -> None:
    types = {t.code: t for t in ApprovalType.objects.filter(code__in=[n["type"] for n in needed])}
    for n in needed:
        ApprovalRequest.objects.create(booking=booking, approval_type=types[n["type"]], percent=n["percent"],
                                       amount=n["amount"], reason=n["reason"], requested_by=user)


def after_decision(booking: Booking) -> None:
    """Move a waiting booking on once its approvals are decided."""
    reqs = list(booking.approvals.exclude(status=ApprovalRequest.Status.WITHDRAWN).select_related("approval_type"))
    if booking.status == Booking.Status.PENDING:
        stay = [r for r in reqs if r.approval_type.code != "REFUND"]
        if any(r.status == ApprovalRequest.Status.REJECTED for r in stay):
            booking.status = Booking.Status.REJECTED
            booking.save(update_fields=["status", "updated_at"])
            booking.approvals.filter(status=ApprovalRequest.Status.PENDING).update(
                status=ApprovalRequest.Status.WITHDRAWN, note="Booking rejected")
        elif all(r.status == ApprovalRequest.Status.APPROVED for r in stay):
            booking.status = Booking.Status.CONFIRMED
            booking.save(update_fields=["status", "updated_at"])


def mark_no_show(booking: Booking, user) -> None:
    """The guest never came: free the rooms. Money already paid stays on the booking."""
    booking.status = Booking.Status.NO_SHOW
    booking.cancel_reason = CancellationReason.objects.filter(code="NOSHOW").first()
    booking.updated_by = user
    booking.save()


# Cancellation --------------------------------------------------------------------------------

def refund_for(booking: Booking, reason=None, today=None) -> tuple[Decimal, int]:
    """(refund in Rs, refund %) of what was paid, from the cancellation policy slabs."""
    today = today or timezone.localdate()
    paid = booking.paid_amount
    if paid <= 0:
        return ZERO, 0
    if reason is not None and reason.full_refund:
        return money(paid), 100
    policy = (CancellationPolicy.objects.filter(is_active=True, guest_category=booking.guest_category).first()
              or CancellationPolicy.objects.filter(is_active=True, channel=booking.source).first()
              or CancellationPolicy.objects.filter(is_active=True, guest_category=None, channel=None).first())
    if policy is None:
        return money(paid), 100
    days = (booking.check_in - today).days
    pct = 0
    for slab in sorted(policy.slabs, key=lambda s: -s.get("days_before", 0)):
        if days >= slab.get("days_before", 0):
            pct = slab.get("refund_percent", 0)
            break
    return money(paid * pct / 100), pct
