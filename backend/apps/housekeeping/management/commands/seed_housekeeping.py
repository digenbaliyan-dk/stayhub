"""
Load demo housekeeping data so the housekeeping screens have something to show.

    python manage.py seed_housekeeping              today's cleaning lists, a few tickets, linen and lost property
    python manage.py seed_housekeeping --if-empty   only if there are no housekeeping tasks or tickets yet and demo users exist

Also adds the demo logins hk2.sukhatal (attendant) and hks.sukhatal (housekeeping supervisor)
to demo computers set up before housekeeping existed. Never run this on the live server.
"""

from __future__ import annotations

import os
import random
from datetime import timedelta

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from apps.org.models import OrgUnit, Property
from apps.rooms.models import LinenItem, OutOfOrderReason, Room
from apps.users.models import Role, User

from ... import services as S
from ...models import HousekeepingTask, LinenLog, LostFoundItem, MaintenanceTicket


class Command(BaseCommand):
    help = "Load demo housekeeping data. Not for a live server."

    def add_arguments(self, parser):
        parser.add_argument("--if-empty", action="store_true",
                            help="Do nothing if housekeeping tasks exist or the demo users are not loaded.")

    @transaction.atomic
    def handle(self, *args, **o):
        demo = User.objects.filter(username="hk.sukhatal").exists()
        if not demo:
            if not o["if_empty"]:
                self.stdout.write("No demo users: run seed_demo first.")
            return
        self._demo_users()
        if o["if_empty"] and (HousekeepingTask.objects.exists() or MaintenanceTicket.objects.exists()):
            return
        today = timezone.localdate()
        rnd = random.Random(5)
        made = 0
        for prop in Property.objects.filter(is_active=True):
            made += sum(S.generate_daily(prop, today).values())

        prop = Property.objects.get(short_name="Sukhatal")
        hks = User.objects.get(username="hks.sukhatal")
        S.auto_assign(prop, today, hks)
        tasks = list(HousekeepingTask.objects.filter(property=prop, date=today).select_related("task_type", "room",
                                                                                                 "assigned_to"))
        items = {i.code: i for i in LinenItem.objects.all()}
        # A few rooms already cleaned this morning; one of them inspected.
        for i, t in enumerate(tasks[:3]):
            worker = t.assigned_to or hks
            S.start_task(t, worker)
            S.finish_task(t, worker, linen=[{"item": items["BEDSHEET"].id, "quantity": 2},
                                            {"item": items["BATH_TOWEL"].id, "quantity": 2}])
            if i == 0:
                S.inspect_task(t, hks, True)

        # Tickets: a geyser that keeps a vacant room out of order, a guest complaint in an occupied room.
        vacant = Room.objects.filter(property=prop, is_active=True, status__code__in=["VC", "VI"]) \
            .exclude(room_no="DORM").order_by("-room_no").first()
        heater = OutOfOrderReason.objects.get(code="HEATER")
        if vacant:
            t = MaintenanceTicket.objects.create(
                property=prop, room=vacant, reason=heater, description="Geyser not heating; element to be replaced.",
                priority="HIGH", blocks_room=True, block_from=today, block_to=today + timedelta(days=2),
                assigned_to_name="Sharma Electricals", created_by=hks, updated_by=hks)
            S.open_ticket(t, hks, today)
        occupied = Room.objects.filter(property=prop, is_active=True, status__code="OCC").exclude(room_no="DORM") \
            .first()
        if occupied:
            from apps.bookings.models import Booking, BookingRoom

            ln = BookingRoom.objects.filter(room=occupied, booking__status=Booking.Status.CHECKED_IN).first()
            MaintenanceTicket.objects.create(
                property=prop, room=occupied, reason=OutOfOrderReason.objects.get(code="PLUMB"),
                description="Guest says the wash basin tap is leaking.", source="GUEST",
                booking=ln.booking if ln else None, created_by=User.objects.get(username="fd.sukhatal"))
        MaintenanceTicket.objects.create(property=prop, location="Dining hall", reason=OutOfOrderReason.objects.get(
            code="ELEC"), description="Two tube lights not working.", priority="LOW", created_by=hks)

        # Linen for the past week.
        for back in range(7, 0, -1):
            day = today - timedelta(days=back)
            for code, lo, hi in [("BEDSHEET", 14, 26), ("PILLOW_COVER", 14, 26), ("BATH_TOWEL", 12, 22)]:
                n = rnd.randint(lo, hi)
                LinenLog.objects.create(property=prop, date=day, item=items[code], kind="ISSUED", quantity=n,
                                        created_by=hks)
                LinenLog.objects.create(property=prop, date=day, item=items[code], kind="SOILED", quantity=n,
                                        note="Laundry van", created_by=hks)
                LinenLog.objects.create(property=prop, date=day, item=items[code], kind="RETURNED",
                                        quantity=max(0, n - rnd.randint(0, 6)), created_by=hks)
            for code in ("SOAP", "WATER", "SHAMPOO"):
                LinenLog.objects.create(property=prop, date=day, item=items[code], kind="ISSUED",
                                        quantity=rnd.randint(10, 24), created_by=hks)

        # Lost property.
        hk = User.objects.get(username="hk.sukhatal")
        rooms = list(Room.objects.filter(property=prop, is_active=True).exclude(room_no="DORM")[:4])
        if len(rooms) >= 2:
            from apps.bookings.models import Booking, BookingRoom

            for room, cat, desc, valuable, back in [(rooms[0], "ELECTRONIC", "Black phone charger (USB-C)", False, 3),
                                                    (rooms[1], "VALUABLE", "Gold-coloured wrist watch", True, 1)]:
                ln = (BookingRoom.objects.filter(room=room, booking__status=Booking.Status.CHECKED_OUT)
                      .select_related("booking").order_by("-booking__check_out").first())
                LostFoundItem.objects.create(property=prop, found_on=today - timedelta(days=back), found_by=hk,
                                             room=room, booking=ln.booking if ln else None, category=cat,
                                             description=desc, is_valuable=valuable,
                                             stored_at="Manager's locker" if valuable else "Housekeeping store",
                                             created_by=hk)
        self.stdout.write(self.style.SUCCESS(f"Demo housekeeping loaded: {made} cleaning tasks for today."))

    def _demo_users(self):
        pw = os.environ.get("DEMO_PASSWORD", "StayHub@2026")
        unit = OrgUnit.objects.filter(code="TRH-sukhatal").first()
        if unit is None:
            return
        for username, first, last, role in [("hk2.sukhatal", "Housekeeping 2", "TRH Sukhatal", "HK"),
                                            ("hks.sukhatal", "HK Supervisor", "TRH Sukhatal", "HKS")]:
            r = Role.objects.filter(code=role).first()
            if r is None or User.objects.filter(username=username).exists():
                continue
            u = User(username=username, first_name=first, last_name=last, role=r, org_unit=unit)
            u.set_password(pw)
            u.save()
