"""
Load demo rates and booking sites (test mode: nothing goes to a real site).

    python manage.py seed_channels             map the 49 guest houses to the 5 sites, add sample changes
    python manage.py seed_channels --if-empty  only if no guest house is mapped yet and demo users exist

Never run this on the live server: the room codes are made up.
"""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from apps.org.models import OrgUnit, Property
from apps.rooms.models import PropertyRoomCategory, RoomCategory
from apps.system.models import IntegrationSetting
from apps.tariffs import services as R
from apps.tariffs.models import MealPlan
from apps.users.models import User

from ... import services as S
from ...models import BookingSource, ChannelListing, ChannelMapping, ChannelRule


class Command(BaseCommand):
    help = "Load demo rate changes and booking sites in test mode. Not for a live server."

    def add_arguments(self, parser):
        parser.add_argument("--if-empty", action="store_true",
                            help="Do nothing if a guest house is already mapped or the demo users are not loaded.")

    def handle(self, *args, **o):
        users = {u.username: u for u in User.objects.filter(username__in=["ho.admin", "pm.sukhatal", "clm.almora"])}
        setting, _ = IntegrationSetting.objects.get_or_create(kind="channel_manager", defaults={"is_active": False})
        if len(users) < 3 or ChannelListing.objects.exists() or setting.is_active or setting.provider:
            if not o["if_empty"]:
                self.stdout.write("No demo users, or booking sites are already set up; nothing changed.")
            return
        with transaction.atomic():
            self._map()
            self._rates(users)
            setting.provider, setting.is_active = "TEST", True
            setting.save()
            S.touch(ChannelListing.objects.values_list("property", flat=True).distinct())
        r = S.process_queue()
        self._bookings(users["ho.admin"])
        self.stdout.write(self.style.SUCCESS(
            f"Demo booking sites loaded in test mode: {ChannelMapping.objects.count()} rooms mapped at "
            f"{r['done']} guest houses."))

    def _map(self):
        sites = list(BookingSource.objects.filter(channel_type="ota", is_active=True))
        plans = list(MealPlan.objects.filter(code__in=["EP", "CP"], is_active=True))
        listings, maps = [], []
        for prc in PropertyRoomCategory.objects.filter(is_active=True, count__gt=0, property__is_active=True) \
                .select_related("room_category"):
            for c in sites:
                code = f"{c.code[:3]}-R{prc.property_id:03d}{prc.room_category.code}"
                maps += [ChannelMapping(channel=c, property_id=prc.property_id, room_category=prc.room_category,
                                        meal_plan=p, ota_room_id=code, ota_rate_id=p.code) for p in plans]
        for p in Property.objects.filter(is_active=True):
            listings += [ChannelListing(channel=c, property=p, hotel_code=f"{c.code[:3]}-{10000 + p.pk}") for c in sites]
        ChannelListing.objects.bulk_create(listings)
        ChannelMapping.objects.bulk_create(maps, batch_size=500)

    def _rates(self, users):
        today = timezone.localdate()
        sat = today + timedelta(days=(5 - today.weekday()) % 7 or 7)

        def change(who, unit, pct, start, nights, reason, room=None):
            R.make_change(users[who], {
                "unit": OrgUnit.objects.get(code=unit), "room_category": room, "applies_to": "public", "mode": "pct",
                "value": Decimal(pct), "start_date": start, "end_date": start + timedelta(days=nights - 1),
                "reason": reason})

        dlx = RoomCategory.objects.filter(code="DLX").first()
        change("ho.admin", "CL-nainital", 20, today + timedelta(days=9), 8, "Demo: holiday week")
        change("clm.almora", "CL-almora", -10, today + timedelta(days=20), 21, "Demo: quiet weeks")
        change("pm.sukhatal", "TRH-sukhatal", 10, sat, 2, "Demo: weekend", dlx)
        change("pm.sukhatal", "TRH-sukhatal", 25, today + timedelta(days=30), 3, "Demo: local festival, town is full")
        ChannelRule.objects.create(
            org_unit=OrgUnit.objects.get(code="TRH-sukhatal"), kind="MIN", value=2, start_date=today + timedelta(days=9),
            end_date=today + timedelta(days=16), note="Demo: holiday week", created_by=users["pm.sukhatal"])

    def _bookings(self, ho):
        """Two bookings from the sites, and one that failed because its room code is not mapped."""
        prop = Property.objects.get(org_unit__code="TRH-sukhatal")
        rows = ChannelMapping.objects.filter(property=prop, is_active=True, room_category__sold_per_bed=False) \
            .select_related("channel", "property", "room_category").order_by("room_category__display_order", "id")
        ci = timezone.localdate() + timedelta(days=22)
        for site, plan in (("MMT", "CP"), ("BOOKINGCOM", "EP")):
            for m in rows.filter(channel__code=site, meal_plan__code=plan):
                try:
                    S.test_booking(m, ci, 2, ho)
                    break
                except S.ValidationError:
                    continue
        listing = ChannelListing.objects.get(property=prop, channel__code="AGODA")
        S.receive({"type": "NEW", "channel": "AGODA", "hotel_code": listing.hotel_code, "ref": "TEST-AGODA-UNMAPPED",
                   "check_in": str(ci), "check_out": str(ci + timedelta(days=1)), "adults": 2,
                   "guest": {"name": "Test Guest (Agoda)"},
                   "rooms": [{"room_id": "AGO-NEWROOM", "rate_id": "EP",
                              "nights": [{"date": str(ci), "price": "3500"}]}]}, ho)
