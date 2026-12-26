"""
Load demo reviews, replies and survey links for the demo stays.

    python manage.py seed_feedback             add them
    python manage.py seed_feedback --if-empty  only if there is no feedback yet and the demo data is loaded

Never run this on the live server: the reviews are made up.
"""

from __future__ import annotations

import random
from datetime import datetime, time, timedelta

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from apps.bookings.models import Booking
from apps.users.models import User

from ...models import FeedbackRequest, Review

SAID = {  # mostly from the demo screens
    5: ["Lovely stay, the lake view from the room was beautiful.", "Staff were very helpful and the food was excellent.",
        "Clean rooms and a peaceful location. Will come again.",
        "Beautiful property. Staff were very kind to my parents.", ""],
    4: ["Good stay overall. Breakfast could have more choice.", "Nice property and friendly staff, Wi-Fi was a bit slow.",
        "Comfortable room, check-in took a little long.", "Good value for money. Parking is small for big cars.", ""],
    3: ["Average stay. Room was fine but bathroom needs repair.", "Location is great but the room felt old."],
    2: ["Hot water was not available in the morning.", "Room was not cleaned properly on arrival.",
        "Room was cold at night and the heater took an hour to come. Food was fine."],
    1: ["Booking was not found at check-in, had to wait an hour.", "Heater did not work and nobody came to repair it.",
        "Booked a lake view room but got a room facing the road."],
}
REPLY = {True: "We are sorry about this. The manager has checked it and it is being put right. Please give us another "
               "chance to look after you.",
         False: "Thank you for staying with us. We are happy you liked it and hope to see you again."}
SITES = ("MMT", "GOIBIBO", "BOOKINGCOM", "AGODA", "EXPEDIA")


class Command(BaseCommand):
    help = "Load demo guest reviews and survey links. Not for a live server."

    def add_arguments(self, parser):
        parser.add_argument("--if-empty", action="store_true",
                            help="Do nothing if there is feedback already or the demo data is not loaded.")

    @transaction.atomic
    def handle(self, *args, **o):
        users = {u.username: u for u in User.objects.filter(username__in=["pm.sukhatal", "fd.sukhatal", "ho.admin"])}
        stays = list(Booking.objects.filter(status=Booking.Status.CHECKED_OUT, created_by=None)
                     .select_related("guest", "source", "property").order_by("check_out", "id"))
        if len(users) < 3 or not stays or Review.objects.exists() or FeedbackRequest.objects.exists():
            if not o["if_empty"]:
                self.stdout.write("No demo users or stays, or there is feedback already; nothing changed.")
            return
        rnd, today = random.Random(13), timezone.localdate()
        quality = {}
        reviews, asked = [], []
        for b in stays:
            left = (today - b.check_out).days
            here = b.property.short_name == "Sukhatal"
            if left < 2 or left > 60:
                continue  # the last guests are still to be asked
            q = quality.setdefault(b.property_id, rnd.uniform(-0.6, 0.6))
            x = rnd.random()
            if x < (0.35 if here else 0.12):
                asked.append(b)
                if rnd.random() < 0.55:
                    reviews.append(self._review(rnd, b, "SURVEY", q, today))
            elif x > (0.9 if here else 0.96):
                site = b.source.code if b.source.code in SITES else "GOOGLE"
                reviews.append(self._review(rnd, b, site, q, today))
        for r in reviews:
            if r.rating != 3 and rnd.random() < (0.6 if r.rating <= Review.LOW else 0.35) and (today - r.date).days > 1:
                r.reply = REPLY[r.rating <= Review.LOW]
                r.replied_by = users["pm.sukhatal" if r.property.short_name == "Sukhatal" else "ho.admin"]
                r.replied_at = r.delivered_at = self._at(r.date + timedelta(days=1), 11)
        Review.objects.bulk_create(reviews, batch_size=500)
        links = FeedbackRequest.objects.bulk_create([
            FeedbackRequest(booking=b, asked_by=users["fd.sukhatal"] if b.property.short_name == "Sukhatal" else None)
            for b in asked], batch_size=500)
        for q in links:
            q.asked_at = self._at(q.booking.check_out, 13)
        FeedbackRequest.objects.bulk_update(links, ["asked_at"], batch_size=300)
        self.stdout.write(self.style.SUCCESS(f"Demo feedback loaded: {len(reviews)} reviews, {len(links)} guests asked."))

    @staticmethod
    def _at(day, hour):
        return timezone.make_aware(datetime.combine(day, time(hour)))

    @staticmethod
    def _review(rnd, b, source, q, today) -> Review:
        stars = min(5, max(1, round(rnd.gauss(4.1 + q, 1.05))))
        near = lambda: min(5, max(1, stars + rnd.choice([-1, 0, 0, 0, 1])))  # noqa: E731
        areas = {a: near() for a in Review.AREAS if rnd.random() < 0.85} if source == "SURVEY" else {}
        return Review(property=b.property, booking=b if source == "SURVEY" else None, source=source,
                      guest_name=b.guest.full_name, date=min(today, b.check_out + timedelta(days=rnd.randint(0, 3))),
                      rating=stars, comment=rnd.choice(SAID[stars]), **areas)
