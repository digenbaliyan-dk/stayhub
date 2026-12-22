"""
Load demo restaurant data so the restaurant screens have something to show.

    python manage.py seed_restaurant              a week of bills at four guest houses, open orders today
    python manage.py seed_restaurant --if-empty   only if there are no orders yet and demo users exist

Also adds the demo login rs.sukhatal (restaurant staff) to demo computers set up before the
restaurant existed. Never run this on the live server.
"""

from __future__ import annotations

import os
import random
from datetime import datetime, time, timedelta
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from apps.finance.models import PaymentMode
from apps.org.models import OrgUnit, Property
from apps.users.models import Role, User

from ... import services as S
from ...models import DiningTable, KitchenTicket, Order, RestaurantBill, RestaurantPayment


class Command(BaseCommand):
    help = "Load demo restaurant data. Not for a live server."

    def add_arguments(self, parser):
        parser.add_argument("--if-empty", action="store_true",
                            help="Do nothing if there are orders or the demo users are not loaded.")

    @transaction.atomic
    def handle(self, *args, **o):
        if not User.objects.filter(username="fd.sukhatal").exists():
            if not o["if_empty"]:
                self.stdout.write("No demo users: run seed_demo first.")
            return
        self._demo_user()
        if o["if_empty"] and Order.objects.exists():
            return
        today = timezone.localdate()
        self.rnd = random.Random(11)
        self.modes = {m.code: m for m in PaymentMode.objects.filter(code__in=["CASH", "UPI", "CARD"])}
        staff = User.objects.get(username="rs.sukhatal")
        made = 0
        for prop in Property.objects.filter(short_name__in=["Sukhatal", "Tallital", "Bhimtal", "Almora"]):
            self.menu = S.menu_for(prop)
            tables = list(DiningTable.objects.filter(property=prop, is_active=True))
            for back in range(7, 0, -1):
                for _ in range(self.rnd.randint(5, 10)):
                    self._paid(prop, today - timedelta(days=back), self.rnd.choice(tables), staff)
                    made += 1
        prop = Property.objects.get(short_name="Sukhatal")
        self.menu = S.menu_for(prop)
        tables = list(DiningTable.objects.filter(property=prop, is_active=True))
        for t in tables[5:8]:
            self._paid(prop, today, t, staff)
            made += 1
        # Now in the restaurant: two tables, a takeaway, and room service for guests in house.
        S.open_order(prop, "TABLE", self._lines(3), staff, table=tables[1])
        o2 = S.open_order(prop, "TABLE", self._lines(2), staff, table=tables[3], note="Birthday, bring candles")
        S.move_kot(o2.kots.get(), KitchenTicket.Status.COOKING)
        S.open_order(prop, "TAKEAWAY", self._lines(2), staff, customer_name="Mr Bisht")
        guests = S.in_house(prop)
        if guests:
            g = guests[0]
            o3 = S.open_order(prop, "ROOM", self._lines(2), staff, booking_id=g["booking"], room_id=g["room"])
            S.move_kot(o3.kots.get(), KitchenTicket.Status.READY)
        if len(guests) > 1:
            g = guests[1]
            o4 = S.open_order(prop, "ROOM", self._lines(3), staff, booking_id=g["booking"], room_id=g["room"])
            S.move_kot(o4.kots.get(), KitchenTicket.Status.SERVED)
            S.post_to_room(o4, staff)
        self.stdout.write(self.style.SUCCESS(f"Demo restaurant loaded: {made} bills and today's open orders."))

    def _lines(self, n):
        return [{"item": m["id"], "quantity": self.rnd.randint(1, 3), "note": ""} for m in self.rnd.sample(self.menu, n)]

    def _paid(self, prop, day, table, staff):
        """A past bill, with its times moved to that day."""
        o = S.open_order(prop, "TABLE", self._lines(self.rnd.randint(1, 4)), staff, table=table, day=day)
        mode = self.modes[self.rnd.choice(["CASH", "CASH", "UPI", "UPI", "CARD"])]
        total: Decimal = S.order_total(o)["total"]
        bill = S.pay_order(o, [{"amount": total, "mode": mode,
                                "reference": "" if mode.code == "CASH" else f"DEMO{o.pk:06d}"}], staff, day=day)
        at = timezone.make_aware(datetime.combine(day, time(self.rnd.randint(8, 21), self.rnd.randint(0, 59))))
        at = min(at, timezone.now())
        o.kots.update(status=KitchenTicket.Status.SERVED, created_at=at, ready_at=at, served_at=at)
        Order.objects.filter(pk=o.pk).update(created_at=at, closed_at=at)
        RestaurantBill.objects.filter(pk=bill.pk).update(created_at=at)
        RestaurantPayment.objects.filter(bill=bill).update(created_at=at)

    def _demo_user(self):
        unit = OrgUnit.objects.filter(code="TRH-sukhatal").first()
        role = Role.objects.filter(code="RST").first()
        if unit is None or role is None or User.objects.filter(username="rs.sukhatal").exists():
            return
        u = User(username="rs.sukhatal", first_name="Restaurant", last_name="TRH Sukhatal", role=role, org_unit=unit)
        u.set_password(os.environ.get("DEMO_PASSWORD", "StayHub@2026"))
        u.save()
