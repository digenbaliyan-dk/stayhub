"""
Load demo guest notes, VIPs, a block list, a foreign guest with a Form C, and one booking that waits because its guest is blocked.

    python manage.py seed_guests             add them
    python manage.py seed_guests --if-empty  only if no guest was marked yet and the demo data is loaded

Never run this on the live server: it marks and blocks guests.
"""

from __future__ import annotations

import random
from datetime import timedelta
from types import SimpleNamespace

from django.core.management.base import BaseCommand
from django.db import transaction
from django.db.models import Count
from django.utils import timezone

from apps.bookings import guests as G
from apps.bookings.api import create_booking
from apps.bookings.management.commands.seed_bookings import CITIES, FIRST, LAST
from apps.bookings.models import Booking, FormC, Guest, GuestLog, mobile_key
from apps.bookings.services import availability
from apps.channels.models import BookingSource
from apps.geography.models import IdProofType, Nationality
from apps.org.models import Property
from apps.users.models import User

from ...models import GuestBlockReason, GuestCategory

A = GuestLog.Action
NOTES = ["Prefers a ground floor room. Vegetarian.", "Comes every season with family. Likes a lake-view room.",
         "Needs an early breakfast, leaves by 6 am."]


class Command(BaseCommand):
    help = "Load demo guest notes, VIPs and a block list. Not for a live server."

    def add_arguments(self, parser):
        parser.add_argument("--if-empty", action="store_true",
                            help="Do nothing if a guest was marked before or the demo data is not loaded.")

    @transaction.atomic
    def handle(self, *args, **o):
        users = {u.username: u for u in User.objects.filter(username__in=["pm.sukhatal", "fd.sukhatal", "ho.admin"])}
        if len(users) < 3 or not Booking.objects.exists() or GuestLog.objects.exists():
            if not o["if_empty"]:
                self.stdout.write("No demo users or bookings, or guests are already marked; nothing changed.")
            return
        self._spread()
        pm, fd, ho = users["pm.sukhatal"], users["fd.sukhatal"], users["ho.admin"]
        here = self._regulars("Sukhatal", 4)
        for g, note in zip(here[:3], NOTES):
            g.staff_note = note
            G.log(g, A.NOTE, fd)
            if note != NOTES[2]:
                g.is_vip = True
                G.log(g, A.VIP, pm)
            g.save()
        blocked = here[3:4] + self._regulars("Almora", 1)
        for g, by, code, note in zip(blocked, (pm, ho), ("NONPAY", "MISCONDUCT"),
                                     ("Left without paying Rs 4,500 for food and laundry", "Shouted at the night staff")):
            g.is_blocked, g.block_note = True, note
            g.block_reason = GuestBlockReason.objects.filter(code=code).first()
            g.blocked_at, g.blocked_by = timezone.now(), by
            g.save()
            G.log(g, A.BLOCK, by, G.block_text(g))
        if len(here) > 3:
            self._book(here[3], fd)
        self._foreign(fd)
        self.stdout.write(self.style.SUCCESS(f"Demo guests marked: {Guest.objects.filter(is_vip=True).count()} VIP, "
                                             f"{len(blocked)} blocked."))

    def _foreign(self, user) -> None:
        """A guest in house with an OCI card, and a Form C still to be sent."""
        b = Booking.objects.filter(property__short_name="Sukhatal", status="CHECKED_IN", account=None,
                                   checked_in_at__isnull=False).select_related("guest").order_by("-checked_in_at").first()
        if b is None:
            return
        g = b.guest
        g.nationality = Nationality.objects.filter(code="OTHER").first()
        g.id_proof_type, g.id_proof_no = IdProofType.objects.filter(is_for_foreigners=True).first(), "A00000000"
        g.save()
        FormC.objects.create(booking=b, full_name=g.full_name, nationality="American", phone_india=g.mobile,
                             passport_no="A00000000", visa_no="OCI A000000", visa_type="OCI card", purpose="Tourism",
                             arrived_from="Delhi", next_destination="Almora", created_by=user, updated_by=user)
        G.log(g, A.FORM_C, user, f"{g.full_name}, {b.booking_no}: added")

    def _regulars(self, place, n) -> list[Guest]:
        """Guests with the most stays at one guest house."""
        return list(Guest.objects.filter(bookings__property__short_name=place, bookings__status="CHECKED_OUT",
                                         bookings__account=None, is_blocked=False, is_vip=False)
                    .annotate(n=Count("bookings")).order_by("-n", "id")[:n])

    def _book(self, g: Guest, user) -> None:
        prop = Property.objects.get(short_name="Sukhatal")
        start = timezone.localdate() + timedelta(days=5)
        cat = next((c for c, x in availability(prop, start, start + timedelta(days=1)).items()
                    if x["free"] and not x["sold_per_bed"]), None)
        if cat:
            create_booking({
                "property": prop.id, "check_in": start, "check_out": start + timedelta(days=1), "adults": 2,
                "rooms": [{"room_category": cat, "quantity": 1}],
                "guest_category": GuestCategory.objects.get(code="PUBLIC").id,
                "source": BookingSource.objects.get(code="WALKIN").id,
                "guest": {"full_name": g.full_name, "mobile": g.mobile},
            }, SimpleNamespace(user=user))

    def _spread(self) -> None:
        """
        Older demo data shared 14,000 bookings among 400 guests, so everybody looked like a regular.
        Give most of the finished demo stays (never one entered or billed by a user) a guest of their own.
        """
        if Guest.objects.count() > 1000:
            return
        stays = Booking.objects.filter(status="CHECKED_OUT", created_by=None, updated_by=None, invoices=None,
                                       account=None, from_channel=False, guest__id_proof_no__startswith="XXXX-XXXX-")
        if stays.count() < 5000:
            return
        rnd = random.Random(12)
        new = [Guest(full_name=f"{rnd.choice(FIRST)} {rnd.choice(LAST)}", mobile=f"9{rnd.randrange(10**8, 10**9)}",
                     city=rnd.choice(CITIES), id_proof_no=f"XXXX-XXXX-{rnd.randrange(1000, 9999)}")
               for _ in range(6000)]
        for g in new:
            g.mobile_key = mobile_key(g.mobile)
        new = Guest.objects.bulk_create(new, batch_size=500)
        rows = [b for b in stays.only("id", "guest") if rnd.random() < 0.95]
        for b in rows:
            b.guest = new[int(len(new) * rnd.random() ** 1.5)]
        Booking.objects.bulk_update(rows, ["guest"], batch_size=300)
