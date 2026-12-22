"""
Load demo night audits so the screens have something to show.

    python manage.py seed_night_audit              the last days closed at every guest house
    python manage.py seed_night_audit --if-empty   only if no day is closed yet and demo users exist

At TRH Sukhatal the last week is closed and yesterday is left for you to close, with one guest who
never came and one who stayed on. A few other guest houses are late. Never run this on the live server.
"""

from __future__ import annotations

import random
from datetime import datetime, time, timedelta
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from apps.billing import services as B
from apps.bookings import services as BS
from apps.bookings.models import Booking, BookingRoom, Guest, Payment
from apps.channels.models import BookingSource
from apps.finance.models import PaymentMode
from apps.guests.models import GuestCategory
from apps.housekeeping import services as HK
from apps.org.models import Property
from apps.rooms.models import Room
from apps.users.models import User

from ... import services as S
from ...models import DayClose

FLOAT = Decimal(2000)
LATE = {"Bhowali": 2, "Ramgarh": 3, "Bageshwar": 2, "Champawat": 4}  # days behind


class Command(BaseCommand):
    help = "Load demo night audits. Not for a live server."

    def add_arguments(self, parser):
        parser.add_argument("--if-empty", action="store_true",
                            help="Do nothing if a day is already closed or the demo users are not loaded.")

    @transaction.atomic
    def handle(self, *args, **o):
        users = {u.username: u for u in User.objects.filter(
            username__in=["pm.sukhatal", "fd.sukhatal", "clm.nainital", "clm.almora", "ho.admin"])}
        if "pm.sukhatal" not in users:
            if not o["if_empty"]:
                self.stdout.write("No demo users: run seed_demo first.")
            return
        if DayClose.objects.exists():
            if not o["if_empty"]:
                self.stdout.write("Some days are already closed; nothing changed.")
            return
        rnd = random.Random(5)
        yesterday = timezone.localdate() - timedelta(days=1)
        by_cluster = {"Nainital": users.get("clm.nainital"), "Almora": users.get("clm.almora")}
        made = 0
        for prop in Property.objects.filter(is_active=True).select_related("cluster__org_unit"):
            if prop.short_name == "Sukhatal":
                days, end, who = 7, yesterday - timedelta(days=1), users["pm.sukhatal"]
            else:
                days, end = 2, yesterday - timedelta(days=LATE.get(prop.short_name, 0))
                who = next((u for k, u in by_cluster.items() if k in str(prop.cluster)), None) or users.get("ho.admin")
            made += self._close(prop, end, days, who, rnd)
        self._loose_ends(yesterday, users["fd.sukhatal"])
        self.stdout.write(self.style.SUCCESS(f"Demo night audits loaded: {made} closed days."))

    def _close(self, prop, end, days, who, rnd) -> int:
        opening = FLOAT
        for back in range(days - 1, -1, -1):
            day = end - timedelta(days=back)
            fig = S.figures(prop, day)
            expected = opening + fig["cash_net"]
            short = Decimal(rnd.choice([10, 50, 100])) if rnd.random() < 0.08 and expected > 100 else Decimal(0)
            counted = max(Decimal(0), expected - short)
            at = timezone.make_aware(datetime.combine(day, time(23, rnd.randint(5, 55))))
            c = S.make_close(prop, day, who, fig, opening, counted, max(Decimal(0), counted - FLOAT), at=at,
                             difference_reason="Change given wrongly, being checked" if counted != expected else "",
                             note="Demo data")
            opening = c.closing_cash
        return days

    def _loose_ends(self, yesterday, fd):
        """For yesterday at TRH Sukhatal: a guest who never came, and one due to leave who is still here."""
        prop = Property.objects.filter(short_name="Sukhatal").first()
        public, walkin = GuestCategory.objects.get(code="PUBLIC"), BookingSource.objects.get(code="WALKIN")
        for name, mobile, start, end, came in [
            ("Harish Pant", "9876501101", yesterday, yesterday + timedelta(days=2), False),
            ("Meena Joshi", "9876501102", yesterday - timedelta(days=2), yesterday, True),
        ]:
            # Room for the guest until tomorrow, so the stay can be extended.
            free = [a for a in BS.availability(prop, start, yesterday + timedelta(days=2)).values()
                    if a["free"] > 0 and not a["sold_per_bed"]]
            room = None
            if came:
                taken = BookingRoom.objects.filter(booking__property=prop, booking__status="CHECKED_IN",
                                                   room__isnull=False).values("room")
                room = Room.objects.filter(property=prop, is_active=True, status__code__in=HK.READY,
                                           category__in=[a["room_category"] for a in free]).exclude(pk__in=taken) \
                    .order_by("room_no").first()
            if not free or (came and room is None):
                continue
            cat = room.category_id if room else free[-1]["room_category"]
            q = BS.price(prop, start, end, {cat: 1}, public, 2)
            guest = Guest.objects.create(full_name=name, mobile=mobile, city="Haldwani", id_proof_no="XXXX-XXXX-1101")
            b = Booking.objects.create(
                property=prop, guest=guest, guest_category=public, source=walkin, check_in=start, check_out=end, adults=2,
                room_amount=q.room_amount, tax_amount=q.tax_amount, total_amount=q.total_amount, created_by=fd,
                status=Booking.Status.CHECKED_IN if came else Booking.Status.CONFIRMED)
            BookingRoom.objects.create(booking=b, room_category_id=cat, room=room, rate=q.lines[0]["rate"],
                                       net_rate=q.lines[0]["net_rate"])
            if came:
                b.checked_in_at = timezone.make_aware(datetime.combine(start, time(14)))
                b.save(update_fields=["checked_in_at"])
                HK.room_occupied(room, b, fd)
                B.post_stay_charges(b, fd)
                p = B.record_payment(b, "PAYMENT", q.total_amount, PaymentMode.objects.get(code="UPI"), fd,
                                     reference="UPI110200")
                Payment.objects.filter(pk=p.pk).update(business_date=yesterday)
