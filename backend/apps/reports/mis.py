"""
Management figures: occupancy, room rate, revenue, commission.

A room night counts as sold when its booking is confirmed, checked in or checked out, the same rule
as the dashboard. Room revenue is the booked price of the night after discount, before GST, so
ADR (revenue / nights sold) and RevPAR (revenue / nights available) are the usual hotel figures.
Food and other revenue comes from guest bills and restaurant bills, also before GST.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal

from django.db.models import Q, Sum

from apps.billing.models import FolioCharge
from apps.billing.services import ZERO, money
from apps.bookings.models import Booking, BookingRoom
from apps.channels.models import BookingSource
from apps.restaurant.models import RestaurantBill
from apps.rooms.models import PropertyRoomCategory

from .scope import ONE, Scope


@dataclass
class Sums:
    nights: int = 0
    revenue: Decimal = ZERO
    commission: Decimal = ZERO
    bookings: set = field(default_factory=set)

    def add(self, rate, commission, booking):
        self.nights += 1
        self.revenue += rate
        self.commission += commission
        self.bookings.add(booking)


class Figures:
    """All sold room nights of a scope, added up in the ways the reports need."""

    def __init__(self, s: Scope):
        self.scope = s
        self.rooms = dict(PropertyRoomCategory.objects.filter(property__in=s.ids, is_active=True).order_by()
                          .values_list("property").annotate(n=Sum("count")))
        self.total_rooms = sum(self.rooms.values())
        self.all = Sums()
        self.by: dict[str, dict] = {k: defaultdict(Sums) for k in ("property", "day", "category", "source", "rate_type")}
        self._nights()
        self.other = other_revenue(s)

    def _nights(self):
        s = self.scope
        lines = (BookingRoom.objects.filter(booking__property__in=s.ids, booking__status__in=Booking.SOLD,
                                            booking__check_in__lte=s.end, booking__check_out__gt=s.start)
                 .values_list("booking", "booking__property", "booking__check_in", "booking__check_out",
                              "booking__discount_percent", "booking__room_amount", "booking__discount_amount",
                              "booking__commission_amount", "booking__source", "booking__source__channel_type",
                              "booking__source__commission_percent", "booking__rate_type", "room_category", "net_rate",
                              "night_rates"))
        for (bid, prop, ci, co, disc, room, off, comm, src, kind, pct, rate_type, cat, net, rates) in lines.iterator():
            if comm is not None:
                share = comm / (room - off) if room > off else ZERO
            else:  # bookings from before the commission was stored
                share = pct / 100 if kind == "ota" else ZERO
            d, last = max(ci, s.start), min(co - ONE, s.end)
            while d <= last:
                booked = rates.get(d.isoformat()) if rates else None
                rate = money(Decimal(booked) * (100 - disc) / 100) if booked is not None else net
                fee = rate * share
                self.all.add(rate, fee, bid)
                for key, k in (("property", prop), ("day", d), ("category", cat), ("source", src),
                               ("rate_type", rate_type)):
                    self.by[key][k].add(rate, fee, bid)
                d += ONE

    def available(self, prop: int | None = None) -> int:
        return (self.total_rooms if prop is None else self.rooms.get(prop, 0)) * self.scope.days

    def kpis(self) -> dict:
        a, av = self.all, self.available()
        direct = sum((v.revenue for k, v in self.by["source"].items() if k in direct_sources()), ZERO)
        return {"occupancy": percent(a.nights, av), "adr": per(a.revenue, a.nights), "revpar": per(a.revenue, av),
                "room_revenue": a.revenue, "other_revenue": sum(self.other.values(), ZERO), "nights": a.nights,
                "available": av, "commission": money(a.commission), "direct": percent(direct, a.revenue)}


def percent(a, b) -> float:
    return round(float(100 * a / b), 1) if b else 0.0


def per(a, b) -> Decimal:
    return money(a / b) if b else ZERO


def direct_sources() -> set[int]:
    """Bookings that cost no commission: own website, walk-in, govt."""
    return set(BookingSource.objects.exclude(channel_type="ota").values_list("id", flat=True))


def folio_extras(s: Scope):
    """Everything on guest bills except the room nights themselves (those come from the bookings)."""
    return (FolioCharge.objects.filter(booking__property__in=s.ids, is_void=False, date__range=(s.start, s.end))
            .exclude(Q(source=FolioCharge.Source.STAY) & Q(charge_head__code="ROOM")).order_by())


def restaurant_bills(s: Scope):
    return RestaurantBill.objects.filter(property__in=s.ids, date__range=(s.start, s.end),
                                         status=RestaurantBill.Status.ISSUED).order_by()


def other_revenue(s: Scope) -> dict[int, Decimal]:
    out: dict[int, Decimal] = defaultdict(lambda: ZERO)
    for p, t in folio_extras(s).values_list("booking__property").annotate(t=Sum("amount")):
        out[p] += t
    for p, t in restaurant_bills(s).values_list("property").annotate(t=Sum("taxable_amount")):
        out[p] += t
    return out
