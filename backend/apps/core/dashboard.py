"""
Dashboard API: KPI tiles and chart data for the signed-in user's scope.

Every figure comes from real bookings now. A room night counts as sold when its
booking is confirmed, checked in or checked out (waiting, cancelled, rejected
and no-show bookings do not count). Revenue is room revenue after discount,
before tax, which is how ADR and RevPAR are normally worked out.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import timedelta

from django.db.models import Sum
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework.decorators import api_view
from rest_framework.response import Response

from apps.bookings.models import ApprovalRequest, Booking, BookingRoom
from apps.channels.models import BookingSource
from apps.org.models import Property
from apps.tariffs.models import RateChange
from apps.rooms.models import PropertyRoomCategory

from .scoping import can_view, scope_queryset


@extend_schema(responses=OpenApiTypes.OBJECT)
@api_view(["GET"])
def dashboard_summary(request):
    days = max(7, min(int(request.query_params.get("days", 30)), 90))
    today = timezone.localdate()
    props = list(
        scope_queryset(Property.objects.filter(is_active=True), request.user)
        .select_related("cluster__org_unit")
        .annotate(inventory=Sum("room_categories__count"))
    )
    inv = (
        scope_queryset(PropertyRoomCategory.objects.filter(is_active=True), request.user)
        .values("room_category__name", "room_category__display_order")
        .annotate(total=Sum("count"))
        .order_by("room_category__display_order")
    )

    prop_ids = [p.id for p in props]
    start = today - timedelta(days=days - 1)
    lines = (BookingRoom.objects.filter(booking__property_id__in=prop_ids, booking__status__in=Booking.SOLD,
                                        booking__check_in__lte=today, booking__check_out__gt=start)
             .values_list("booking__property_id", "booking__check_in", "booking__check_out", "net_rate",
                          "booking__source_id"))
    sold_day, rev_day = defaultdict(int), defaultdict(float)
    sold_prop, rev_prop = defaultdict(int), defaultdict(float)
    rev_source = defaultdict(float)
    for prop_id, ci, co, rate, source in lines:
        d = max(ci, start)
        last = min(co - timedelta(days=1), today)
        while d <= last:
            sold_day[d] += 1
            rev_day[d] += float(rate)
            rev_source[source] += float(rate)
            if d == today:
                sold_prop[prop_id] += 1
                rev_prop[prop_id] += float(rate)
            d += timedelta(days=1)

    total_rooms = sum(p.inventory or 0 for p in props)
    trend = []
    for i in range(days - 1, -1, -1):
        day = today - timedelta(days=i)
        trend.append({"date": day.isoformat(), "revenue": round(rev_day[day]),
                      "occupancy": round(100 * sold_day[day] / total_rooms, 1) if total_rooms else 0})
    by_cluster, by_prop = defaultdict(lambda: [0, 0, 0]), []
    for p in props:
        c = by_cluster[str(p.cluster)]
        c[0] += sold_prop[p.id]
        c[1] += p.inventory or 0
        c[2] += 1
        by_prop.append({"name": p.short_name, "cluster": str(p.cluster),
                        "occupancy": round(100 * sold_prop[p.id] / p.inventory) if p.inventory else 0,
                        "revenue": round(rev_prop[p.id])})

    tonight = trend[-1]
    sold_tonight = sold_day[today]
    month_rev = sum(t["revenue"] for t in trend)
    prev = trend[-8] if len(trend) > 7 else trend[0]

    channels = []
    for ch in BookingSource.objects.filter(is_active=True).order_by("name"):
        channels.append({"name": ch.name, "type": ch.get_channel_type_display(), "colour": ch.colour,
                         "commission": float(ch.commission_percent), "value": round(rev_source[ch.id])})

    bookings = Booking.objects.filter(property_id__in=prop_ids)
    st = Booking.Status
    arrivals = bookings.filter(check_in=today, status__in=[st.CONFIRMED, st.CHECKED_IN]).count()
    departures = bookings.filter(check_out=today, status__in=[st.CHECKED_IN, st.CHECKED_OUT]).count()
    pending = scope_queryset(ApprovalRequest.objects.filter(status=ApprovalRequest.Status.PENDING),
                             request.user).count()
    pending += scope_queryset(RateChange.objects.filter(status=RateChange.Status.PENDING), request.user).count()
    # Rooms out of order tonight (maintenance tickets) and rooms waiting for housekeeping.
    from apps.housekeeping.models import MaintenanceTicket
    from apps.rooms.models import Room

    out_of_order = 0
    for t in MaintenanceTicket.objects.filter(property_id__in=prop_ids, blocks_room=True, room__isnull=False,
                                              status__in=MaintenanceTicket.OPEN_STATES,
                                              block_from__lte=today).select_related("room__category"):
        if t.blocked_nights(today, today + timedelta(days=1), today) and t.room.status_id and \
                t.room.status.code == "OOO":
            out_of_order += t.room.beds if t.room.category.sold_per_bed else 1
    dirty = Room.objects.filter(property_id__in=prop_ids, is_active=True, status__code="VD").count()

    from apps.feedback.services import NEEDS_REPLY, counted

    unanswered = 0
    if can_view(request.user, "FEEDBACK"):
        unanswered = counted().filter(NEEDS_REPLY, property_id__in=prop_ids, date__gte=today - timedelta(days=29)).count()

    return Response(
        {
            "sample": False,
            "scope": request.user.org_unit.name if request.user.org_unit_id else "All units",
            "kpis": {
                "properties": len(props),
                "clusters": len({p.cluster_id for p in props}),
                "rooms": total_rooms,
                "occupancy_tonight": tonight["occupancy"],
                "occupancy_change": round(tonight["occupancy"] - prev["occupancy"], 1),
                "rooms_free_tonight": max(0, total_rooms - sold_tonight - out_of_order),
                "rooms_out_of_order": out_of_order,
                "rooms_dirty": dirty,
                "revenue_today": tonight["revenue"],
                "revenue_period": month_rev,
                "adr": round(tonight["revenue"] / sold_tonight) if sold_tonight else 0,
                "revpar": round(tonight["revenue"] / total_rooms) if total_rooms else 0,
                "pending_approvals": pending,
                "low_reviews_waiting": unanswered,  # last 30 days, as the Feedback screen opens
                "arrivals_today": arrivals,
                "departures_today": departures,
            },
            "trend": trend,
            "occupancy_by_cluster": [
                {"cluster": k, "occupancy": round(100 * v[0] / v[1]) if v[1] else 0, "properties": v[2]}
                for k, v in sorted(by_cluster.items())
            ],
            "top_properties": sorted(by_prop, key=lambda x: -x["occupancy"])[:10],
            "room_mix": [{"name": r["room_category__name"], "value": r["total"]} for r in inv],
            "channel_mix": channels,
        }
    )
