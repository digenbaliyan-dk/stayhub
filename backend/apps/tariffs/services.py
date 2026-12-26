"""
Room prices for each night: the rate card, seasons and rate changes in one place.

How the price of one night is found:

1. Rate card: the guest house's price for the room type and kind of guest. A season price is used
   when the night falls in that season, else the all-year price.
2. Head office price: the rate card with the latest head office change that covers the night.
3. Selling price: the head office price with the latest cluster or guest house change on top.

Percent results are rounded to the nearest Rs 10.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.core.scoping import FULL, is_super, module_access, scope_queryset, user_level, user_path
from apps.org.models import OrgUnit, Property
from apps.rooms.models import PropertyRoomCategory, RoomCategory
from apps.users.models import ApprovalLimit

from .models import MealPlan, MealPlanOverride, RateChange, RateLog, Tariff

HO = 2  # changes made at this level or above form the head office price
TEN = Decimal(10)
MAX_RISE, MAX_CUT = Decimal(300), Decimal(-90)
MAX_DAYS = 731


def round10(x) -> Decimal:
    return (Decimal(x) / TEN).quantize(Decimal(1), rounding=ROUND_HALF_UP) * TEN


def days(start: date, end: date) -> list[date]:
    """Nights from ``start`` to ``end``, both included."""
    return [start + timedelta(days=i) for i in range((end - start).days + 1)]


def path_and_above(path: str) -> list[str]:
    parts = path.split(".")
    return [".".join(parts[:i]) for i in range(1, len(parts) + 1)]


@dataclass
class Night:
    card: Decimal  # rate card
    head_office: Decimal  # after head office changes
    rate: Decimal  # what the guest pays, before discount and GST
    extra_adult: Decimal


def _apply(change: RateChange | None, base: Decimal) -> Decimal:
    if change is None:
        return base
    return change.value if change.mode == "set" else round10(base * (100 + change.value) / 100)


class RateBook:
    """Prices of one guest house for the nights from ``start`` up to (not including) ``end``."""

    def __init__(self, prop, start: date, end: date, extra_change: RateChange | None = None):
        self.cards: dict[int, list[Tariff]] = {}
        for t in Tariff.objects.filter(property=prop, is_active=True).select_related("guest_category", "season") \
                .prefetch_related("season__clusters").order_by("id"):
            if t.season_id and (not t.season.is_active or (
                    t.season.clusters.all() and prop.cluster_id not in {c.pk for c in t.season.clusters.all()})):
                continue
            self.cards.setdefault(t.room_category_id, []).append(t)
        # Latest first, so the first one that covers a night wins.
        self.changes = list(RateChange.objects.filter(
            org_unit__path__in=path_and_above(prop.org_unit.path), status=RateChange.Status.ACTIVE,
            start_date__lt=end, end_date__gte=start).order_by("-applied_at", "-id"))
        if extra_change is not None:
            self.changes.insert(0, extra_change)
        self._ranked: dict[tuple, list[list[Tariff]]] = {}

    def _rows(self, cat_id, guest_category, rate_type) -> list[list[Tariff]]:
        """Rate card rows that may apply, best match first: this guest category, same rate type, any, public."""
        key = (cat_id, guest_category.pk, rate_type)
        if key not in self._ranked:
            ranks: list[list[Tariff]] = [[], [], [], []]
            for t in self.cards.get(cat_id, []):
                gc = t.guest_category
                if t.guest_category_id == guest_category.pk:
                    ranks[0].append(t)
                elif gc is None:
                    ranks[2].append(t)
                elif gc.tariff_basis == rate_type:
                    ranks[1].append(t)
                elif gc.tariff_basis == "public":
                    ranks[3].append(t)
            self._ranked[key] = [r for r in ranks if r]
        return self._ranked[key]

    def card(self, cat_id, guest_category, rate_type, night: date) -> Tariff | None:
        for rows in self._rows(cat_id, guest_category, rate_type):
            for t in rows:
                if t.season_id and t.season.start_date <= night <= t.season.end_date:
                    return t
            for t in rows:
                if not t.season_id:
                    return t
        return None

    def _change(self, cat_id, basis, night, head_office: bool) -> RateChange | None:
        for c in self.changes:
            if (c.level <= HO) == head_office and c.applies_to == basis and c.start_date <= night <= c.end_date \
                    and c.room_category_id in (None, cat_id):
                return c
        return None

    def night(self, cat_id, guest_category, rate_type, night: date) -> Night | None:
        t = self.card(cat_id, guest_category, rate_type, night)
        if t is None:
            return None
        # A govt guest without a govt rate pays the public card, so public changes apply then.
        basis = "govt" if t.guest_category_id and t.guest_category.tariff_basis == "govt" else "public"
        ho = _apply(self._change(cat_id, basis, night, True), t.base_rate)
        return Night(t.base_rate, ho, _apply(self._change(cat_id, basis, night, False), ho), t.extra_adult)


# Meals ---------------------------------------------------------------------------------------------

def meal_price(prop, plan: MealPlan, rooms: dict[int, int]) -> tuple[Decimal, bool]:
    """(price per person per night, offered?) for these rooms; the average when room types differ."""
    own = {o.room_category_id: o for o in MealPlanOverride.objects.filter(property=prop, meal_plan=plan, is_active=True)}
    total, count, offered = Decimal(0), 0, True
    for cat_id, qty in rooms.items():
        if qty > 0:
            o = own.get(cat_id)
            total += (o.price_per_person if o else plan.price_per_person) * qty
            offered = offered and (o.offered if o else plan.offered)
            count += qty
    price = total / count if count else plan.price_per_person
    return price.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP), offered


# Rights --------------------------------------------------------------------------------------------

def is_head_office(user) -> bool:
    return is_super(user) or (user_level(user) <= HO and module_access(user, "RATES") == FULL)


def may_change(user) -> bool:
    return is_super(user) or (user_level(user) <= RateChange.EDIT_LEVEL and module_access(user, "RATES") == FULL)


def _limit_row(user):
    return ApprovalLimit.objects.filter(approval_type__code="RATE", role_id=user.role_id, is_active=True).first()


def own_limit(user) -> Decimal | None:
    """Largest percent up or down the user may set alone. None = no limit."""
    if is_head_office(user):
        return None
    row = _limit_row(user)
    if row is None:
        return Decimal(0)
    return row.max_percent


def unit_in_scope(user, unit_id) -> OrgUnit:
    qs = OrgUnit.objects.filter(is_active=True)
    unit = scope_queryset(qs, user).filter(pk=unit_id).first() if str(unit_id or "").isdigit() else None
    if unit is None:
        raise ValidationError({"unit": "Choose a place in your part of the organisation."})
    return unit


def properties_of(unit: OrgUnit):
    return Property.objects.filter(Q(org_unit__path=unit.path) | Q(org_unit__path__startswith=f"{unit.path}."),
                                   is_active=True).select_related("org_unit", "cluster")


def visible(qs, user):
    """Rows of the user's own area, and those set above it that reach them."""
    if is_super(user):
        return qs
    path = user_path(user)
    if not path:
        return qs.none()
    return qs.filter(Q(org_unit__path__startswith=f"{path}.") | Q(org_unit__path__in=path_and_above(path)))


def log(user, unit: OrgUnit, text: str) -> None:
    RateLog.objects.create(user=user, org_unit=unit, text=text[:300])


def _tell_channels(unit: OrgUnit) -> None:
    from apps.channels.services import touch

    touch(properties_of(unit).values_list("pk", flat=True))


# Rate changes ---------------------------------------------------------------------------------------

def build_change(user, d: dict) -> RateChange:
    """Check a requested change and return it unsaved."""
    if not may_change(user):
        raise PermissionDenied("Your role may not change rates.")
    head = is_head_office(user)
    c = RateChange(org_unit=d["unit"], room_category=d.get("room_category"), applies_to=d["applies_to"],
                   mode=d["mode"], value=d["value"], start_date=d["start_date"], end_date=d["end_date"],
                   reason=d.get("reason", ""), level=HO if head else user_level(user), created_by=user, updated_by=user)
    if not head:
        if c.applies_to == "govt":
            raise PermissionDenied("Only head office may change govt rates.")
        if c.mode == "set":
            raise PermissionDenied("Only head office may set a fixed price. Use a percent.")
    if c.start_date < timezone.localdate():
        raise ValidationError({"start_date": "The first night cannot be in the past."})
    if c.end_date < c.start_date:
        raise ValidationError({"end_date": "The last night is before the first night."})
    if (c.end_date - c.start_date).days > MAX_DAYS:
        raise ValidationError({"end_date": "At most two years. Change the rate card for a lasting price."})
    if c.mode == "set":
        if c.room_category is None:
            raise ValidationError({"room_category": "Choose the room type for a fixed price."})
        if c.value < 1:
            raise ValidationError({"value": "Enter the price per night in rupees."})
    elif not MAX_CUT <= c.value <= MAX_RISE or c.value == 0:
        raise ValidationError({"value": f"Enter a percent from {MAX_CUT} to +{MAX_RISE}, not 0."})
    limit = own_limit(user)
    c.limit_percent = limit
    c.status = RateChange.Status.PENDING if limit is not None and abs(c.value) > limit else RateChange.Status.ACTIVE
    return c


def _basis_category(basis: str):
    from apps.guests.models import GuestCategory

    qs = GuestCategory.objects.filter(tariff_basis=basis, is_active=True)
    return qs.filter(code={"public": "PUBLIC", "govt": "GOVT_DUTY"}[basis]).first() or qs.first()


def preview(change: RateChange) -> dict:
    """Old and new price range per guest house and room type, and where GST moves to another slab."""
    from apps.bookings.services import tax_for

    gc = _basis_category(change.applies_to)
    nights = days(change.start_date, change.end_date)
    rows, slab = [], 0
    names = {c.pk: c for c in RoomCategory.objects.all()}
    tax: dict[Decimal, Decimal] = {}

    def gst(x):
        if x not in tax:
            tax[x] = tax_for(x, "room")
        return tax[x]

    for prop in properties_of(change.org_unit).order_by("name"):
        now = RateBook(prop, change.start_date, change.end_date + timedelta(days=1))
        new = RateBook(prop, change.start_date, change.end_date + timedelta(days=1), extra_change=change)
        for cat_id in PropertyRoomCategory.objects.filter(property=prop, is_active=True, count__gt=0) \
                .order_by("room_category__display_order").values_list("room_category", flat=True):
            if change.room_category_id not in (None, cat_id):
                continue
            pairs = [(a.rate, b.rate) for n in nights
                     if (a := now.night(cat_id, gc, gc.tariff_basis, n)) and (b := new.night(cat_id, gc, gc.tariff_basis, n))]
            if not pairs:
                continue
            more_tax = any(gst(b) > gst(a) for a, b in pairs)
            slab += more_tax
            rows.append({"property": prop.pk, "property_name": prop.short_name, "room_category": cat_id,
                         "room_name": names[cat_id].short_name, "now_min": min(a for a, _ in pairs),
                         "now_max": max(a for a, _ in pairs), "new_min": min(b for _, b in pairs),
                         "new_max": max(b for _, b in pairs), "higher_gst": more_tax})
    if not rows:
        raise ValidationError({"room_category": "No guest house here sells this room type with a rate."})
    return {"rows": rows, "higher_gst": slab, "needs_approval": change.status == RateChange.Status.PENDING,
            "limit": change.limit_percent}


def make_change(user, d: dict) -> RateChange:
    c = build_change(user, d)
    if not properties_of(c.org_unit).exists():
        raise ValidationError({"unit": "There is no guest house here."})
    if c.status == RateChange.Status.PENDING and not c.reason:
        raise ValidationError({"reason": f"This is above your limit of {float(c.limit_percent):g}%. "
                                         "Say why, so it can be approved."})
    if c.status == RateChange.Status.ACTIVE:
        c.applied_at = timezone.now()
    c.save()
    who = " (govt rates)" if c.applies_to == "govt" else ""
    log(user, c.org_unit, f"{c}{who}, {c.org_unit.name}" +
        (": sent for approval" if c.status == RateChange.Status.PENDING else ""))
    if c.status == RateChange.Status.ACTIVE:
        _tell_channels(c.org_unit)
    return c


def can_decide(user, c: RateChange) -> tuple[bool, str]:
    if c.status != RateChange.Status.PENDING:
        return False, "Already decided."
    if is_super(user):
        return True, ""
    if module_access(user, "APPROVALS") != FULL:
        return False, "Your role has no access to approvals."
    if c.created_by_id == user.pk:
        return False, "You cannot approve your own request."
    if not scope_queryset(OrgUnit.objects.filter(pk=c.org_unit_id), user).exists():
        return False, "This is outside your part of the organisation."
    if user.approval_rights.filter(code="RATE").exists():
        return True, ""
    row = _limit_row(user)
    if row is None or user_level(user) >= c.level:
        return False, "You do not have the right to approve rate changes."
    if row.max_percent is not None and abs(c.value) > row.max_percent:
        return False, f"Above your limit of {float(row.max_percent):g}%."
    return True, ""


def decide(user, c: RateChange, approve: bool, note: str) -> RateChange:
    ok, why = can_decide(user, c)
    if not ok:
        raise PermissionDenied(why)
    if not approve and not note:
        raise ValidationError({"note": "Say why you reject it."})
    if approve and c.end_date < timezone.localdate():
        raise ValidationError({"detail": "These nights have passed. Reject the request instead."})
    c.status = RateChange.Status.ACTIVE if approve else RateChange.Status.REJECTED
    c.decided_by, c.decided_at, c.note, c.updated_by = user, timezone.now(), note[:250], user
    c.applied_at = c.decided_at if approve else None
    c.save()
    log(user, c.org_unit, f"{c}, {c.org_unit.name}: {'approved' if approve else 'rejected'}")
    if approve:
        _tell_channels(c.org_unit)
    return c


def can_stop(user, c: RateChange) -> bool:
    if c.status == RateChange.Status.PENDING:
        return is_super(user) or c.created_by_id == user.pk
    return (c.status == RateChange.Status.ACTIVE and c.end_date >= timezone.localdate() and may_change(user)
            and (is_super(user) or (user_level(user) <= c.level
                                    and scope_queryset(OrgUnit.objects.filter(pk=c.org_unit_id), user).exists())))


def stop(user, c: RateChange) -> RateChange:
    """Take a change back. Nights already booked keep their price."""
    if not can_stop(user, c):
        raise PermissionDenied("You cannot stop this change.")
    active = c.status == RateChange.Status.ACTIVE
    c.status = RateChange.Status.STOPPED if active else RateChange.Status.WITHDRAWN
    c.updated_by = user
    c.save()
    log(user, c.org_unit, f"{c}, {c.org_unit.name}: {'stopped' if active else 'request withdrawn'}")
    if active:
        _tell_channels(c.org_unit)
    return c
