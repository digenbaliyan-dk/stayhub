"""
Dashboard API: KPI tiles and chart data for the signed-in user's scope.

The skeleton has no bookings yet, so occupancy, revenue and channel numbers are
SAMPLE values generated from the real room inventory (the response says
``"sample": true``). Properties, clusters, rooms and categories are real data
from the masters. When the Bookings module is built, replace ``_sample_day``
with real queries and the charts keep working unchanged.
"""

from __future__ import annotations

import hashlib
from collections import defaultdict
from datetime import timedelta

from django.db.models import Sum
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework.decorators import api_view
from rest_framework.response import Response

from apps.channels.models import BookingSource
from apps.org.models import Property
from apps.rooms.models import PropertyRoomCategory

from .scoping import scope_queryset


def _rand(*parts) -> float:
    """Repeatable pseudo-random number between 0 and 1 for the given inputs."""
    h = hashlib.sha256("|".join(map(str, parts)).encode()).digest()
    return int.from_bytes(h[:4], "big") / 0xFFFFFFFF


def _sample_day(prop_id: int, rooms: int, day) -> tuple[int, int]:
    """(rooms sold, revenue in Rs) for one property on one day. Sample data."""
    weekend = 0.12 if day.weekday() >= 4 else 0
    season = 0.15 if day.month in (5, 6, 10, 12) else 0
    occ = min(0.97, 0.30 + 0.35 * _rand(prop_id, day) + weekend + season)
    sold = round(rooms * occ)
    adr = 2200 + 1800 * _rand("adr", prop_id)
    return sold, round(sold * adr)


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

    trend, by_cluster, by_prop = [], defaultdict(lambda: [0, 0, 0]), []
    total_rooms = sum(p.inventory or 0 for p in props)
    for i in range(days - 1, -1, -1):
        day = today - timedelta(days=i)
        sold = rev = 0
        for p in props:
            s, r = _sample_day(p.id, p.inventory or 0, day)
            sold += s
            rev += r
            if i == 0:
                c = by_cluster[str(p.cluster)]
                c[0] += s
                c[1] += p.inventory or 0
                c[2] += 1
                by_prop.append({"name": p.short_name, "cluster": str(p.cluster),
                                "occupancy": round(100 * s / p.inventory) if p.inventory else 0, "revenue": r})
        trend.append({"date": day.isoformat(), "revenue": rev,
                      "occupancy": round(100 * sold / total_rooms, 1) if total_rooms else 0})

    tonight = trend[-1]
    sold_tonight = round(tonight["occupancy"] * total_rooms / 100)
    month_rev = sum(t["revenue"] for t in trend)
    prev = trend[-8] if len(trend) > 7 else trend[0]

    channels = []
    for ch in BookingSource.objects.filter(is_active=True).order_by("name"):
        share = 0.4 + _rand("ch", ch.code)
        channels.append({"name": ch.name, "type": ch.get_channel_type_display(), "colour": ch.colour,
                         "commission": float(ch.commission_percent), "value": share})
    total_share = sum(c["value"] for c in channels) or 1
    for c in channels:
        c["value"] = round(month_rev * c["value"] / total_share)

    return Response(
        {
            "sample": True,
            "scope": request.user.org_unit.name if request.user.org_unit_id else "All units",
            "kpis": {
                "properties": len(props),
                "clusters": len({p.cluster_id for p in props}),
                "rooms": total_rooms,
                "occupancy_tonight": tonight["occupancy"],
                "occupancy_change": round(tonight["occupancy"] - prev["occupancy"], 1),
                "rooms_free_tonight": total_rooms - sold_tonight,
                "revenue_today": tonight["revenue"],
                "revenue_period": month_rev,
                "adr": round(tonight["revenue"] / sold_tonight) if sold_tonight else 0,
                "revpar": round(tonight["revenue"] / total_rooms) if total_rooms else 0,
                "pending_approvals": round(3 + 9 * _rand("appr", today, len(props))) if props else 0,
                "arrivals_today": round(sold_tonight * 0.28),
                "departures_today": round(sold_tonight * 0.25),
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
