"""
Night audit rules: what must be sorted out before a day can close, the day's figures, the cash
count, closing, and reopening.

Who may do what (rights come from the role, see ``apps/core/scoping.py``):

* Night audit VIEW (Accounts): look at the day, past days and the reports.
* Night audit FULL (property manager and above by default): mark no-shows, extend stays, close the day.
* Head office (level 2 and above, Night audit FULL): reopen the last closed day.

Room nights are already on the folio from check-in, so the audit does not post them again. It checks
that every guest in house has one for the night, and adds a night for a guest who stayed on.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal

from django.db import transaction
from django.db.models import Max, Min, Q, Sum
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.billing import services as B
from apps.billing.models import FolioCharge, GatewayOrder, Invoice
from apps.bookings import services as BS
from apps.bookings.models import Booking, BookingRoom, Payment
from apps.core.scoping import FULL, can_view as module_view, is_super, module_access, user_level
from apps.org.models import Property
from apps.restaurant.models import Order, RestaurantBill, RestaurantPayment
from apps.rooms.models import PropertyRoomCategory, Room

from . import dates as D
from .models import DayClose

ZERO = Decimal("0.00")
ST = Booking.Status
NOTES = (500, 200, 100, 50, 20, 10)  # counted by piece; the rest is entered as one sum


# Rights ----------------------------------------------------------------------------------------

def can_view(user) -> bool:
    return module_view(user, "NIGHTAUDIT")


def can_close(user) -> bool:
    return is_super(user) or module_access(user, "NIGHTAUDIT") == FULL


def can_reopen(user) -> bool:
    return can_close(user) and user_level(user) <= 2


# Which day is next -------------------------------------------------------------------------------

def _first_activity(prop, start: date, end: date) -> date | None:
    """First day from ``start`` to ``end`` with a guest, money or a bill. Days without any need no audit."""
    found = []
    stays = Booking.objects.filter(property=prop, status__in=[ST.CONFIRMED, ST.CHECKED_IN, ST.CHECKED_OUT],
                                   check_in__lte=end)
    if stays.filter(Q(check_out__gt=start) | Q(status=ST.CHECKED_IN), check_in__lte=start).exists():
        return start
    found.append(stays.filter(check_in__gt=start).aggregate(d=Min("check_in"))["d"])
    for qs, f in ((Payment.objects.filter(booking__property=prop), "business_date"),
                  (RestaurantPayment.objects.filter(bill__property=prop), "business_date"),
                  (Order.objects.filter(property=prop), "date"),
                  (Invoice.objects.filter(property=prop), "business_date"),
                  (FolioCharge.objects.filter(booking__property=prop, is_void=False), "date")):
        found.append(qs.filter(**{f"{f}__gte": start, f"{f}__lte": end}).aggregate(d=Min(f))["d"])
    return min((d for d in found if d), default=None)


def next_day(prop, at: datetime | None = None, last: date | None = None) -> date:
    """
    The day to close next. Days are closed in order; days with no guests and no money (a guest
    house shut for the winter) are passed over. A guest house new to the night audit starts yesterday.
    """
    at = at or D.now()
    last = last or D.last_closed(prop)
    first = last + D.ONE if last else at.date() - D.ONE
    end = D.hotel_night(at)
    if first >= end:
        return first
    return _first_activity(prop, first, end) or end


# Checks before closing ---------------------------------------------------------------------------

def arrivals_open(prop, day: date):
    """Confirmed guests due by ``day`` who have not come."""
    return Booking.objects.filter(property=prop, status=ST.CONFIRMED, check_in__lte=day)


def overstays(prop, day: date):
    """Guests due to leave on or before ``day`` who are still checked in."""
    return Booking.objects.filter(property=prop, status=ST.CHECKED_IN, check_out__lte=day)


def may_keep(b: Booking, at: datetime | None = None) -> bool:
    """A late guest can be kept only while the stay still has a night left to check in for."""
    return b.check_out > D.hotel_night(at)


def _rooms_of(b: Booking) -> str:
    nos = sorted({ln.room.room_no for ln in b.rooms.all() if ln.room_id})
    if nos:
        return ", ".join(nos)
    count: dict[str, int] = defaultdict(int)
    for ln in b.rooms.all():
        count[ln.room_category.short_name] += 1
    return ", ".join(f"{n} x {name}" if n > 1 else name for name, n in count.items())


def _stay_row(b: Booking, **extra) -> dict:
    return {"booking": b.id, "booking_no": b.booking_no, "guest_name": b.guest.full_name,
            "guest_mobile": b.guest.mobile, "rooms": _rooms_of(b), "check_in": b.check_in, "check_out": b.check_out,
            **extra}


def _full(qs):
    return qs.select_related("guest", "property").prefetch_related("rooms__room", "rooms__room_category")


def checks(prop, day: date, at: datetime | None = None) -> dict:
    """``arrivals``, ``overstays`` and ``orders`` stop the day from closing; ``warnings`` do not."""
    arrivals = [_stay_row(b, paid=b.paid_amount, may_keep=may_keep(b, at))
                for b in _full(arrivals_open(prop, day)).order_by("check_in", "id")]
    over = [_stay_row(b, balance=b.balance) for b in _full(overstays(prop, day)).order_by("check_out", "id")]
    orders = [{"id": o.id, "order_no": o.order_no, "place": o.place, "date": o.date, "customer_name": o.customer_name}
              for o in Order.objects.filter(property=prop, status=Order.Status.OPEN, date__lte=day)
              .select_related("table", "room").order_by("id")]
    return {"arrivals": arrivals, "overstays": over, "orders": orders, "warnings": _warnings(prop, day)}


def _names(items: list[str], limit: int = 6) -> str:
    return ", ".join(items[:limit]) + (f" and {len(items) - limit} more" if len(items) > limit else "")


def _warnings(prop, day: date) -> list[dict]:
    out = []

    def add(text, link):
        out.append({"text": text, "link": link})

    def plural(n, one, many=None):
        return f"{n} {one if n == 1 else many or one + 's'}"

    waiting = list(Booking.objects.filter(property=prop, status=ST.PENDING, check_in__lte=day)
                   .values_list("booking_no", flat=True))
    if waiting:
        add(f"{plural(len(waiting), 'booking')} due by this day still waiting for approval: {_names(waiting)}.",
            "/approvals")
    unbilled = list(Booking.objects.filter(property=prop, status=ST.CHECKED_OUT, checked_out_at__date__gte=day,
                                           checked_out_at__date__lte=day + D.ONE, charges__is_void=False,
                                           charges__invoice=None).distinct().values_list("booking_no", flat=True))
    if unbilled:
        add(f"{plural(len(unbilled), 'guest')} checked out without an invoice for all charges: {_names(unbilled)}.",
            "/front-desk")
    online = GatewayOrder.objects.filter(booking__property=prop, status=GatewayOrder.Status.CREATED,
                                         created_at__date__lte=day).count()
    if online:
        add(f"{plural(online, 'online payment')} started but not marked paid or failed.", "/front-desk")
    in_house = Booking.objects.filter(property=prop, status=ST.CHECKED_IN, check_in__lte=day, check_out__gt=day)
    charged = FolioCharge.objects.filter(booking__in=in_house, date=day, is_void=False, charge_head__code="ROOM")
    missing = list(in_house.exclude(pk__in=charged.values("booking")).values_list("booking_no", flat=True))
    if missing:
        add(f"{plural(len(missing), 'guest')} in house with no room charge for this night: {_names(missing)}.",
            "/front-desk")
    # Room board against the guest list, as it stands now.
    now_in = set(BookingRoom.objects.filter(booking__property=prop, booking__status=ST.CHECKED_IN, room__isnull=False)
                 .values_list("room", flat=True))
    rooms = Room.objects.filter(property=prop, is_active=True).select_related("status")
    empty = [r.room_no for r in rooms if r.status_id and r.status.code == "OCC" and r.id not in now_in]
    wrong = [r.room_no for r in rooms if r.status_id and r.status.code != "OCC" and r.id in now_in]
    if empty:
        add(f"Shown as occupied but no guest is checked in: room {_names(sorted(empty))}.", "/housekeeping")
    if wrong:
        add(f"A guest is checked in but the room is not shown as occupied: room {_names(sorted(wrong))}.",
            "/housekeeping")
    dirty = sum(1 for r in rooms if r.status_id and r.status.code == "VD")
    if dirty:
        add(f"{plural(dirty, 'room')} still to clean. They carry over to the next day.", "/housekeeping")
    return out


# Sorting out arrivals and guests who stayed on ---------------------------------------------------------

def _audit_day(prop) -> date:
    day = next_day(prop)
    if not D.may_close(day):
        raise ValidationError({"detail": f"The audit of {day:%d %b} opens at {D.setting('night_audit_from'):%H:%M}."})
    return day


def _picked(qs, ids: list[int], what: str) -> list[Booking]:
    rows = list(qs.filter(pk__in=ids).select_for_update().order_by("id")) if ids else []
    if not rows or len(rows) != len(set(ids)):
        raise ValidationError({"detail": f"Choose from the {what} listed. The list may have changed: refresh it."})
    return rows


@transaction.atomic
def mark_no_shows(prop, ids: list[int], user) -> int:
    rows = _picked(arrivals_open(prop, _audit_day(prop)), ids, "guests still to arrive")
    for b in rows:
        BS.mark_no_show(b, user)
    return len(rows)


@transaction.atomic
def extend_stays(prop, ids: list[int], user) -> int:
    """Guests who did not leave: add the nights up to the audited one, at the rate card's price."""
    day = _audit_day(prop)
    rows = _picked(overstays(prop, day), ids, "guests due to leave")
    for b in rows:
        extend_stay(b, day + D.ONE, user)
    return len(rows)


def extend_stay(b: Booking, new_check_out: date, user) -> None:
    if b.status != ST.CHECKED_IN or new_check_out <= b.check_out:
        raise ValidationError({"detail": f"{b.booking_no} cannot be extended to {new_check_out:%d %b}."})
    grade = b.govt_grade
    if grade is not None and (new_check_out - b.check_in).days > grade.max_nights and user_level(user) > 4:
        raise PermissionDenied(f"{grade.name} may stay up to {grade.max_nights} nights. Ask the property manager.")
    rooms: dict[int, int] = defaultdict(int)
    for ln in b.rooms.all():
        rooms[ln.room_category_id] += 1
    free = BS.availability(b.property, b.check_out, new_check_out, exclude_booking=b, govt=True)
    for cat, qty in rooms.items():
        # The guest is in the room, so a quota does not matter here, only bookings that need the room.
        if cat in free and free[cat]["free"] < qty:
            raise ValidationError({"detail": f"{b.booking_no}: every {free[cat]['short_name']} is taken on these "
                                             "nights by other bookings. Sort out the late arrivals first, or change "
                                             "or cancel a booking that is waiting."})
    B.ensure_stay_charges(b)
    q = BS.price(b.property, b.check_out, new_check_out, dict(rooms), b.guest_category, b.adults, b.children,
                 b.meal_plan, b.discount_percent, b.govt_grade)
    if q.errors:
        raise ValidationError(q.errors)
    nights = BS.nights_between(b.check_out, new_check_out)
    b.check_out = new_check_out
    for f in ("room_amount", "discount_amount", "extra_amount", "meal_amount", "tax_amount", "total_amount"):
        setattr(b, f, getattr(b, f) + getattr(q, f))
    b.updated_by = user
    b.save()
    new = {ln["room_category"]: ln["nights"] for ln in q.lines}
    for ln in b.rooms.all():  # the added nights at today's price; the booked nights keep theirs
        ln.night_rates = {**{n.isoformat(): str(ln.rate_on(n)) for n in BS.nights_between(b.check_in, nights[0])},
                          **new[ln.room_category_id]}
        ln.save(update_fields=["night_rates"])
    B.post_stay_charges(b, user, nights=nights, quote=q)


# The day's figures --------------------------------------------------------------------------------------

def in_house_on(prop, day: date) -> list[Booking]:
    """Guests who slept here on the night of ``day`` (not those who left early)."""
    qs = _full(Booking.objects.filter(property=prop, status__in=[ST.CHECKED_IN, ST.CHECKED_OUT], check_in__lte=day,
                                      check_out__gt=day)).order_by("id")
    cutoff = timezone.make_aware(datetime.combine(day + D.ONE, D.setting("night_audit_cutoff")))
    return [b for b in qs if b.checked_out_at is None or b.checked_out_at >= cutoff]


def prepare(prop, day: date) -> None:
    """Guests checked in before billing existed get their room nights on the folio first."""
    for b in Booking.objects.filter(property=prop, status=ST.CHECKED_IN, check_in__lte=day) \
            .exclude(charges__source=FolioCharge.Source.STAY):
        B.ensure_stay_charges(b)


def _owed(ids: list[int], day: date) -> dict[int, Decimal]:
    """Charges up to the day less money paid up to the day, per booking."""
    owed: dict[int, Decimal] = defaultdict(lambda: ZERO)
    for r in FolioCharge.objects.filter(booking__in=ids, is_void=False, date__lte=day).order_by() \
            .values("booking").annotate(t=Sum("total")):
        owed[r["booking"]] += r["t"]
    for r in Payment.objects.filter(booking__in=ids, business_date__lte=day, kind__in=["PAYMENT", "REFUND"]) \
            .order_by().values("booking", "kind").annotate(t=Sum("amount")):
        owed[r["booking"]] += -r["t"] if r["kind"] == "PAYMENT" else r["t"]
    return owed


def figures(prop, day: date) -> dict:
    """Everything the day-end report shows. Stored on the ``DayClose`` when the day is closed."""
    stays = in_house_on(prop, day)
    ids = [b.id for b in stays]
    lines = [ln for b in stays for ln in b.rooms.all()]
    total = PropertyRoomCategory.objects.filter(property=prop, is_active=True).aggregate(n=Sum("count"))["n"] or 0
    ooo = sum(n.get(day, 0) for n in BS.blocked_counts(prop, day, day + D.ONE, today=day).values())
    sold = len(lines)

    # Revenue by charge head. Stays from before billing have no folio: their booked rate is used.
    heads: dict[str, dict] = {}

    def add(code, name, taxable, tax):
        h = heads.setdefault(code, {"code": code, "name": name, "taxable": ZERO, "gst": ZERO, "total": ZERO})
        h["taxable"] += taxable
        h["gst"] += tax
        h["total"] += taxable + tax

    for r in FolioCharge.objects.filter(booking__property=prop, date=day, is_void=False).order_by() \
            .values("charge_head__code", "charge_head__name") \
            .annotate(a=Sum("amount"), c=Sum("cgst_amount"), s=Sum("sgst_amount")):
        add(r["charge_head__code"], r["charge_head__name"], r["a"], r["c"] + r["s"])
    billed = set(FolioCharge.objects.filter(booking__in=ids, source=FolioCharge.Source.STAY)
                 .values_list("booking", flat=True))
    tax_at: dict[Decimal, Decimal] = {}
    for b in stays:
        if b.id in billed:
            continue
        for ln in b.rooms.all():
            if ln.net_rate not in tax_at:
                tax_at[ln.net_rate] = B.money(ln.net_rate * BS.tax_for(ln.net_rate, "room") / 100)
            add("ROOM", "Room", ln.net_rate, tax_at[ln.net_rate])
    bills = RestaurantBill.objects.filter(property=prop, status=RestaurantBill.Status.ISSUED, pk__in=(
        RestaurantPayment.objects.filter(business_date=day, kind="PAYMENT").values("bill")))
    r = bills.aggregate(a=Sum("taxable_amount"), c=Sum("cgst_amount"), s=Sum("sgst_amount"))
    if r["a"]:
        add("RESTAURANT", "Restaurant bills", r["a"], r["c"] + r["s"])
    room_revenue = heads.get("ROOM", {}).get("taxable", ZERO)

    cash = B.cash_report(Payment.objects.filter(booking__property=prop), Invoice.objects.filter(property=prop), day,
                         RestaurantPayment.objects.filter(bill__property=prop),
                         RestaurantBill.objects.filter(property=prop))
    owed = _owed(ids, day)
    guests = sorted(({"booking": b.id, "booking_no": b.booking_no, "guest_name": b.guest.full_name,
                      "rooms": _rooms_of(b), "check_out": b.check_out,
                      "owed": owed[b.id] if b.id in billed else ZERO} for b in stays),
                    key=lambda g: g["rooms"])
    of_day = Booking.objects.filter(property=prop)
    voids = [{"booking_no": c.booking.booking_no, "description": c.description, "total": c.total,
              "reason": c.void_reason, "by": c.voided_by.get_full_name() if c.voided_by_id else ""}
             for c in FolioCharge.objects.filter(booking__property=prop, is_void=True, voided_at__date=day)
             .select_related("booking", "voided_by")]
    revenue = sorted(heads.values(), key=lambda h: (h["code"] != "ROOM", h["name"]))
    totals = {k: sum((h[k] for h in revenue), ZERO) for k in ("taxable", "gst", "total")}
    month = month_before(prop, day)
    return {
        "rooms": {
            "total": total, "sold": sold, "out_of_order": ooo, "free": max(0, total - sold - ooo),
            "occupancy": round(100 * sold / total, 1) if total else 0,
            "complimentary": sum(len(b.rooms.all()) for b in stays if b.rate_type == "free"),
            "govt": sum(len(b.rooms.all()) for b in stays if b.rate_type == "govt"),
            "guests": sum(b.adults + b.children for b in stays),
        },
        "movement": {
            "arrived": of_day.filter(status__in=[ST.CHECKED_IN, ST.CHECKED_OUT], check_in=day).count(),
            "left": of_day.filter(status=ST.CHECKED_OUT, check_out=day).count(),
            "no_shows": of_day.filter(status=ST.NO_SHOW, check_in=day).count(),
            "cancelled": of_day.filter(status=ST.CANCELLED, cancelled_at__date=day).count(),
        },
        "revenue": revenue, "revenue_total": totals,
        "adr": B.money(room_revenue / sold) if sold else ZERO,
        "revpar": B.money(room_revenue / total) if total else ZERO,
        "month": {"days": month["days"] + 1, "room_revenue": month["room_revenue"] + room_revenue,
                  "revenue": month["revenue"] + totals["taxable"], "rooms_sold": month["rooms_sold"] + sold},
        "money": {k: cash[k] for k in ("modes", "totals", "cashiers", "invoices", "restaurant")},
        "cash_net": cash["cash_in_hand"],
        "guests": guests,
        "guests_owe": sum((g["owed"] for g in guests if g["owed"] > 0), ZERO),
        "voids": voids,
    }


def month_before(prop, day: date) -> dict:
    """Totals of the closed days of the same month before ``day``."""
    out = {"days": 0, "room_revenue": ZERO, "revenue": ZERO, "rooms_sold": 0}
    for f in DayClose.objects.filter(property=prop, status=DayClose.Status.CLOSED, date__gte=day.replace(day=1),
                                     date__lt=day).values_list("figures", flat=True):
        out["days"] += 1
        out["room_revenue"] += sum((Decimal(h["taxable"]) for h in f["revenue"] if h["code"] == "ROOM"), ZERO)
        out["revenue"] += Decimal(f["revenue_total"]["taxable"])
        out["rooms_sold"] += f["rooms"]["sold"]
    return out


def cash_after(prop, day: date) -> Decimal:
    """Cash already taken that belongs to a later day: it is in the drawer but not in this count."""
    out = ZERO
    for qs in (Payment.objects.filter(booking__property=prop, adjustment=False),
               RestaurantPayment.objects.filter(bill__property=prop)):
        for r in qs.filter(business_date__gt=day, mode__code="CASH").order_by().values("kind") \
                .annotate(t=Sum("amount")):
            out += r["t"] if r["kind"] in Payment.MONEY_IN else -r["t"]
    return out


# Closing -----------------------------------------------------------------------------------------------

def last_close(prop) -> DayClose | None:
    return DayClose.objects.filter(property=prop, status=DayClose.Status.CLOSED).order_by("-date").first()


def make_close(prop, day: date, user, fig: dict, opening: Decimal, counted: Decimal, deposited: Decimal = ZERO,
               at: datetime | None = None, **text) -> DayClose:
    expected = opening + fig["cash_net"]
    return DayClose.objects.create(
        property=prop, date=day, opening_cash=opening, cash_net=fig["cash_net"], expected_cash=expected,
        counted_cash=counted, difference=counted - expected, deposited=deposited, closing_cash=counted - deposited,
        figures=fig, closed_by=user, closed_at=at or timezone.now(), **text)


@transaction.atomic
def close_day(prop, data: dict, user) -> DayClose:
    """
    ``data``: date, counted_cash, expected_cash (as shown on screen), opening_cash (first audit only),
    notes_count, deposited, deposit_reference, difference_reason, note, keep (late arrivals to keep).
    """
    prepare(prop, data["date"])
    Property.objects.select_for_update().get(pk=prop.pk)  # one closing at a time
    D.lock_day(prop)
    at = D.now()
    day = next_day(prop, at)
    if data["date"] != day:
        raise ValidationError({"detail": f"The next day to close is {day:%d %b %Y}. Refresh the page."})
    if not D.may_close(day, at):
        raise ValidationError({"detail": f"{day:%d %b} can be closed from "
                                         f"{D.setting('night_audit_from'):%H:%M}."})
    keep = set(data.get("keep") or [])
    late = [b for b in arrivals_open(prop, day) if b.id not in keep or not may_keep(b, at)]
    if late:
        raise ValidationError({"detail": f"Still to arrive: {_names([b.booking_no for b in late])}. Check them in, "
                                         "mark them no-show, or keep those who will come late."})
    over = list(overstays(prop, day).values_list("booking_no", flat=True))
    if over:
        raise ValidationError({"detail": f"Due to leave but still checked in: {_names(over)}. Check them out or "
                                         "extend their stay."})
    orders = list(Order.objects.filter(property=prop, status=Order.Status.OPEN, date__lte=day)
                  .values_list("order_no", flat=True))
    if orders:
        raise ValidationError({"detail": f"Restaurant order still open: {_names(orders)}. Bill or cancel it first."})
    fig = figures(prop, day)
    prev = last_close(prop)
    opening = prev.closing_cash if prev else (data.get("opening_cash") or ZERO)
    expected = opening + fig["cash_net"]
    if data["expected_cash"] != expected:
        raise ValidationError({"detail": f"Cash for this day changed while you were counting: Rs {expected:,.2f} is "
                                         "expected now. Refresh the page and check the count."})
    counted, deposited = data["counted_cash"], data.get("deposited") or ZERO
    if deposited > counted:
        raise ValidationError({"deposited": "This is more than the cash counted."})
    if counted != expected and not data.get("difference_reason"):
        raise ValidationError({"difference_reason": "Say why the cash does not match."})
    return make_close(prop, day, user, fig, opening, counted, deposited,
                      notes_count=data.get("notes_count") or {}, deposit_reference=data.get("deposit_reference", ""),
                      difference_reason=data.get("difference_reason", "") if counted != expected else "",
                      note=data.get("note", ""))


@transaction.atomic
def reopen(c: DayClose, user, reason: str) -> DayClose:
    """Undo the last close, for example after a wrong cash count. The old row is kept as a record."""
    if not can_reopen(user):
        raise PermissionDenied("Only head office may reopen a closed day.")
    if not reason:
        raise ValidationError({"reason": "Say why the day is reopened."})
    D.lock_day(c.property)
    c = DayClose.objects.select_for_update().get(pk=c.pk)
    if c.status != DayClose.Status.CLOSED or last_close(c.property).pk != c.pk:
        raise ValidationError({"detail": "Only the last closed day can be reopened."})
    c.status, c.reopened_by, c.reopened_at, c.reopen_reason = DayClose.Status.REOPENED, user, timezone.now(), reason
    c.save(update_fields=["status", "reopened_by", "reopened_at", "reopen_reason"])
    return c


# All guest houses -----------------------------------------------------------------------------------------

def overview(props, at: datetime | None = None) -> list[dict]:
    """Which guest houses have closed their day, for the cluster and head office."""
    at = at or D.now()
    due_by = D.hotel_night(at) - D.ONE  # last night's audit should be done by the morning cut-off
    if at.time() >= D.setting("night_audit_from"):
        tonight = at.date()
    else:
        tonight = None
    props = list(props.select_related("cluster__org_unit"))
    latest = dict(DayClose.objects.filter(property__in=props, status=DayClose.Status.CLOSED).order_by()
                  .values_list("property").annotate(d=Max("date")))
    rows = {(c.property_id, c.date): c for c in DayClose.objects.filter(
        property__in=props, status=DayClose.Status.CLOSED, date__in=set(latest.values()))}
    out = []
    for p in props:
        last = latest.get(p.id)
        nxt = None
        if last is None:
            state = "NEW"
        elif last >= due_by:
            state = "TONIGHT" if tonight and last < tonight else "CLOSED"
        else:
            nxt = next_day(p, at, last)
            state = "LATE" if nxt <= due_by else "CLOSED"
        c = rows.get((p.id, last)) if last else None
        out.append({
            "property": p.id, "property_name": p.name, "cluster": str(p.cluster), "state": state, "last_closed": last,
            "days_late": (due_by - nxt).days + 1 if state == "LATE" else 0,
            "occupancy": c.figures["rooms"]["occupancy"] if c else None,
            "revenue": c.figures["revenue_total"]["taxable"] if c else None,
            "collected": c.figures["money"]["totals"]["net"] if c else None,
            "difference": c.difference if c else None, "close": c.id if c else None,
        })
    order = {"LATE": 0, "TONIGHT": 1, "NEW": 2, "CLOSED": 3}
    out.sort(key=lambda r: (order[r["state"]], -r["days_late"], r["property_name"]))
    return out

