"""
Room calendar: one guest house, rooms down the side, nights across the top.

    GET /api/bookings/calendar/?property=<id>&start=YYYY-MM-DD&days=14

For every room type the answer has

* ``free`` per night: rooms (beds for a dorm) a public booking could still get,
  and ``free_govt``: what a govt booking could get (quota rooms included),
* ``quota`` per night: rooms still kept for govt that night (0 once released),
* ``rows``: one row per room, plus a "no room yet" row for bookings that have
  not been given a room number (rooms are usually given at check-in).

Each row holds ``lanes``; a lane is a list of bars that do not overlap. A room
normally has one lane; a dormitory, or the "no room yet" row, may need more.
A bar is one booking: ``start`` is the index of its first night on screen and
``span`` the number of nights shown. ``state`` is hold (waiting for approval),
booked, occupied (checked in) or departed (checked out). A bar with state
``blocked`` is a maintenance ticket keeping the room out of order (``ticket``
instead of ``booking``). Each room row also has its housekeeping status
(``status_code``: VI inspected, VC clean, VD dirty, OCC, OOO out of order).
"""

from __future__ import annotations

from collections import defaultdict
from datetime import timedelta

from django.utils import timezone

from apps.rooms.models import PropertyRoomCategory, Room

from . import services as S
from .models import Booking, BookingRoom

MAX_DAYS = 62
STATE = {
    Booking.Status.PENDING: "hold",
    Booking.Status.CONFIRMED: "booked",
    Booking.Status.CHECKED_IN: "occupied",
    Booking.Status.CHECKED_OUT: "departed",
}


def _pack(bars: list[dict]) -> list[list[dict]]:
    """Put bars into as few lanes as possible, none overlapping inside a lane."""
    lanes: list[list[dict]] = []
    ends: list[int] = []
    for bar in sorted(bars, key=lambda b: (b["start"], -b["span"])):
        for i, end in enumerate(ends):
            if bar["start"] >= end:
                lanes[i].append(bar)
                ends[i] = bar["start"] + bar["span"]
                break
        else:
            lanes.append([bar])
            ends.append(bar["start"] + bar["span"])
    return lanes


def room_calendar(prop, start, days: int, today=None) -> dict:
    today = today or timezone.localdate()
    days = max(1, min(MAX_DAYS, days))
    end = start + timedelta(days=days)
    nights = [start + timedelta(days=i) for i in range(days)]

    held, govt_held = S.night_counts(prop, start, end)
    blocked = S.blocked_counts(prop, start, end, today)
    from apps.housekeeping.services import NOT_SELLABLE, VD, blocked_bars
    blocks = blocked_bars(prop, start, end, today)
    quotas = S.active_quotas(prop)
    inventory = list(PropertyRoomCategory.objects.filter(property=prop, is_active=True, count__gt=0)
                     .select_related("room_category").order_by("room_category__display_order"))
    rooms = defaultdict(list)
    for r in Room.objects.filter(property=prop, is_active=True).select_related("status").order_by("room_no"):
        rooms[r.category_id].append(r)

    # One bar per (booking, room) - or (booking, room type) when no room is given yet.
    lines = (BookingRoom.objects.filter(booking__property=prop, booking__status__in=list(STATE),
                                        booking__check_in__lt=end, booking__check_out__gt=start)
             .select_related("booking__guest", "room"))
    groups: dict[tuple, dict] = {}
    for ln in lines:
        b = ln.booking
        key = (b.id, ln.room_category_id, ln.room_id)
        g = groups.get(key)
        if g is None:
            first = max(b.check_in, start)
            last = min(b.check_out, end)
            g = groups[key] = {
                "booking": b.id, "booking_no": b.booking_no, "guest_name": b.guest.full_name,
                "status": b.status, "state": STATE[b.status], "rate_type": b.rate_type,
                "check_in": b.check_in, "check_out": b.check_out, "adults": b.adults,
                "start": (first - start).days, "span": (last - first).days,
                "starts_before": b.check_in < start, "ends_after": b.check_out > end,
                "count": 0, "_cat": ln.room_category_id, "_room": ln.room_id,
            }
        g["count"] += 1

    by_room: dict[int, list] = defaultdict(list)
    unassigned: dict[int, list] = defaultdict(list)
    for g in groups.values():
        cat, room = g.pop("_cat"), g.pop("_room")
        (by_room[room] if room else unassigned[cat]).append(g)

    categories = []
    for prc in inventory:
        cat = prc.room_category
        free, free_govt, quota = [], [], []
        for d in nights:
            left = prc.count - held[cat.id][d] - blocked[cat.id][d]
            reserve = max(0, S.quota_rooms(quotas[cat.id], d, today) - govt_held[cat.id][d])
            free.append(max(0, left - reserve))
            free_govt.append(max(0, left))
            quota.append(min(reserve, max(0, left)))
        rows = [{
            "kind": "room", "room": r.id, "label": r.room_no, "beds": r.beds,
            "status_code": r.status.code if r.status_id else "", "status_name": r.status.name if r.status_id else "",
            "status_colour": r.status.colour if r.status_id else "",
            "out_of_order": bool(r.status_id and r.status.code in NOT_SELLABLE),
            "dirty": bool(r.status_id and r.status.code == VD),
            "lanes": _pack(by_room.get(r.id, []) + blocks.get(r.id, [])) or [[]],
        } for r in rooms[cat.id]]
        if unassigned.get(cat.id):
            rows.append({"kind": "unassigned", "room": None, "label": "No room yet", "beds": None,
                         "status_code": "", "status_name": "", "status_colour": "", "out_of_order": False,
                         "dirty": False,
                         "lanes": _pack(unassigned[cat.id])})
        categories.append({
            "room_category": cat.id, "code": cat.code, "short_name": cat.short_name,
            "sold_per_bed": cat.sold_per_bed, "total": prc.count,
            "govt_quota": max((q.rooms for q in quotas[cat.id]), default=0),
            "free": free, "free_govt": free_govt, "quota": quota, "rows": rows,
        })

    return {
        "property": prop.id, "property_name": prop.name, "start": start, "end": end, "today": today,
        "days": [{"date": d, "weekday": d.strftime("%a"), "is_today": d == today, "is_past": d < today,
                  "is_weekend": d.weekday() >= 5} for d in nights],
        "categories": categories,
    }
