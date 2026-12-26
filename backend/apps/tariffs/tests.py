"""
Checks for rates: seasons, layered rate changes, limits and approval, meal prices, and that a booking
keeps its price when rates change later.   Run with:  python manage.py test apps.tariffs
"""

from datetime import timedelta
from decimal import Decimal

from apps.bookings.models import Booking
from apps.bookings.tests import BookingTestCase
from apps.guests.models import GuestCategory
from apps.org.models import OrgUnit, Property
from apps.rooms.models import RoomCategory

from .models import MealPlan, RateChange, Tariff
from .services import RateBook, round10


class RatesTestCase(BookingTestCase):
    def setUp(self):
        super().setUp()
        self.ho, self.pm, self.clm = (self.client_for(u) for u in ("ho.admin", "pm.sukhatal", "clm.nainital"))
        self.std = RoomCategory.objects.get(code="STD")
        self.day = self.today + timedelta(days=40)
        self.public = GuestCategory.objects.get(code="PUBLIC")
        self.base = Tariff.objects.get(property=self.prop, room_category=self.std, guest_category=self.public,
                                       season=None).base_rate
        self.unit = {c: OrgUnit.objects.get(code=c).id for c in ("TRH-sukhatal", "CL-nainital", "CL-almora", "KMVN")
                     if OrgUnit.objects.filter(code=c).exists()}

    def rate(self, day=None, category=None, basis="public"):
        day = day or self.day
        book = RateBook(Property.objects.get(pk=self.prop.pk), day, day + timedelta(days=1))
        return book.night(self.std.id, category or self.public, basis, day).rate

    def change(self, client, value, unit="TRH-sukhatal", nights=3, ok=201, **extra):
        body = {"unit": self.unit[unit], "value": value, "start_date": str(self.day),
                "end_date": str(self.day + timedelta(days=nights - 1)), **extra}
        r = client.post("/api/rates/changes/", body, format="json")
        self.assertEqual(r.status_code, ok, r.content)
        return r.data


class RateChangeTest(RatesTestCase):
    def test_changes_layer_and_do_not_add_up(self):
        self.change(self.ho, 20, "CL-nainital")
        ho = round10(self.base * Decimal("1.2"))
        self.assertEqual(self.rate(), ho)
        self.change(self.pm, 10)  # on top of the head office price
        self.assertEqual(self.rate(), round10(ho * Decimal("1.1")))
        self.change(self.pm, -5)  # replaces the +10, does not add to it
        self.assertEqual(self.rate(), round10(ho * Decimal("0.95")))
        self.change(self.ho, 50, "CL-nainital")  # replaces the +20; the local -5 stays on top
        self.assertEqual(self.rate(), round10(round10(self.base * Decimal("1.5")) * Decimal("0.95")))
        self.assertEqual(self.rate(self.day + timedelta(days=3)), self.base)  # the night after is untouched
        self.assertEqual(self.rate(self.day - timedelta(days=1)), self.base)

    def test_limit_approval_and_stop(self):
        self.change(self.pm, 25, ok=400)  # above 15%: a reason is needed
        c = self.change(self.pm, 25, reason="Festival")
        self.assertEqual(c["status"], "PENDING")
        self.assertEqual(self.rate(), self.base)
        url = f"/api/rates/changes/{c['id']}/"
        self.assertEqual(self.pm.post(url + "decide/", {"decision": "approve"}).status_code, 403)
        self.assertEqual(self.clm.post(url + "decide/", {"decision": "approve"}).status_code, 403)  # over 15% too
        mine = self.ho.get("/api/rates/changes/?status=PENDING&mine=1").data["results"]
        self.assertEqual([x["id"] for x in mine], [c["id"]])
        self.assertEqual(self.ho.post(url + "decide/", {"decision": "reject"}).status_code, 400)
        self.assertEqual(self.ho.post(url + "decide/", {"decision": "approve"}).status_code, 200)
        self.assertEqual(self.rate(), round10(self.base * Decimal("1.25")))
        self.assertEqual(self.ho.post(url + "decide/", {"decision": "approve"}).status_code, 403)  # only once
        self.assertEqual(self.pm.post(url + "stop/").status_code, 200)
        self.assertEqual(self.rate(), self.base)

    def test_who_may_change_what(self):
        self.change(self.pm, 5, "CL-nainital", ok=400)
        self.change(self.clm, 5, "CL-almora", ok=400)
        self.change(self.pm, 3000, mode="set", room_category=self.std.id, ok=403)
        self.change(self.pm, 5, applies_to="govt", ok=403)
        self.change(self.client_for("reservation.centre"), 5, ok=403)
        self.assertEqual(self.fd.get("/api/rates/options/").status_code, 403)
        self.change(self.ho, 0, "CL-nainital", ok=400)
        c = self.change(self.ho, 5, "CL-nainital")
        self.assertEqual(self.pm.post(f"/api/rates/changes/{c['id']}/stop/").status_code, 403)
        # ...but the manager can see it, since it changes their price.
        self.assertIn(c["id"], [x["id"] for x in self.pm.get("/api/rates/changes/").data["results"]])
        almora = self.client_for("clm.almora").get("/api/rates/changes/").data["results"]
        self.assertNotIn(c["id"], [x["id"] for x in almora])

    def test_fixed_price_and_govt_rate_are_separate(self):
        self.change(self.ho, 3333, "CL-nainital", mode="set", ok=400)  # needs a room type
        self.change(self.ho, 3333, "CL-nainital", mode="set", room_category=self.std.id)
        self.assertEqual(self.rate(), Decimal(3333))
        govt = GuestCategory.objects.get(code="GOVT_DUTY")
        was = self.rate(self.day - timedelta(days=1), govt, "govt")
        self.assertEqual(self.rate(category=govt, basis="govt"), was)
        self.change(self.ho, 10, "CL-nainital", applies_to="govt")
        self.assertEqual(self.rate(category=govt, basis="govt"), round10(was * Decimal("1.1")))
        self.assertEqual(self.rate(), Decimal(3333))

    def test_preview_saves_nothing_and_warns_about_gst(self):
        body = {"unit": self.unit["TRH-sukhatal"], "mode": "set", "value": 7600, "room_category": self.std.id,
                "start_date": str(self.day), "end_date": str(self.day)}
        r = self.ho.post("/api/rates/changes/preview/", body, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual((r.data["rows"][0]["now_min"], r.data["rows"][0]["new_max"]), (self.base, 7600))
        self.assertEqual(r.data["higher_gst"], 1)  # above Rs 7,500 a night the GST slab is higher
        self.assertFalse(RateChange.objects.exists())

    def test_season_price_from_the_rate_card(self):
        r = self.ho.post("/api/rates/seasons/", {"name": "Fair", "kind": "peak", "start_date": str(self.day),
                                                 "end_date": str(self.day + timedelta(days=1))}, format="json")
        if r.status_code == 400:  # the demo seasons may cover these days
            from .models import Season
            Season.objects.update(is_active=False)
            r = self.ho.post("/api/rates/seasons/", {"name": "Fair", "kind": "peak", "start_date": str(self.day),
                                                     "end_date": str(self.day + timedelta(days=1))}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        row = {"room_category": self.std.id, "season": r.data["id"], "public": "5000", "govt": None, "extra_adult": "600"}
        url = f"/api/rates/card/{self.prop.id}/"
        self.assertEqual(self.pm.put(url, [row], format="json").status_code, 403)
        r2 = self.ho.put(url, [row], format="json")
        self.assertEqual(r2.status_code, 200, r2.content)
        self.assertEqual(self.rate(), Decimal(5000))
        self.assertEqual(self.rate(self.day + timedelta(days=2)), self.base)
        self.assertEqual(self.ho.put(url, [{**row, "public": None}], format="json").status_code, 200)
        self.assertEqual(self.rate(), self.base)
        self.assertEqual(self.ho.put(url, [{**row, "season": None, "public": None}], format="json").status_code, 400)

    def test_calendar_shows_prices_and_free_rooms(self):
        self.change(self.pm, 10)
        r = self.pm.get(f"/api/rates/calendar/?start={self.day - timedelta(days=1)}&days=5")
        self.assertEqual(r.status_code, 400)  # which guest house?
        r = self.pm.get(f"/api/rates/calendar/?property={self.prop.id}&start={self.day - timedelta(days=1)}&days=5")
        row = next(x for x in r.data["rows"] if x["room_category"] == self.std.id)
        self.assertEqual([c["rate"] for c in row["nights"]],
                         [self.base, *[round10(self.base * Decimal("1.1"))] * 3, self.base])
        self.assertEqual(row["nights"][0]["free"], row["total"])


class BookedPriceTest(RatesTestCase):
    def std_cat(self):
        return {"room_category": self.std.id}

    def test_a_booking_keeps_its_price_when_rates_change(self):
        start = self.today
        b = self.book(start=start, cat=self.std_cat())
        body = {"unit": self.unit["CL-nainital"], "value": 40, "start_date": str(start),
                "end_date": str(start + timedelta(days=5))}
        self.assertEqual(self.ho.post("/api/rates/changes/", body, format="json").status_code, 201)
        r = self.fd.post(f"/api/bookings/{b['id']}/check_in/", {"id_proof_no": "1234"}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.data["bill_total"], b["total_amount"])
        # Staying on costs today's price for the added night only.
        from apps.nightaudit.services import extend_stay
        obj = Booking.objects.get(pk=b["id"])
        extend_stay(obj, obj.check_out + timedelta(days=1), None) if obj.govt_grade_id is None else None
        nights = list(obj.charges.filter(charge_head__code="ROOM").order_by("date").values_list("rate", flat=True))
        self.assertEqual(nights, [self.base, self.base, round10(self.base * Decimal("1.4"))])
        self.assertEqual(obj.bill_total, obj.total_amount)

    def test_booking_uses_each_nights_price(self):
        self.change(self.pm, 10, nights=1)
        b = self.book(start=self.day, nights=2, cat=self.std_cat())
        self.assertEqual(b["room_amount"], self.base + round10(self.base * Decimal("1.1")))
        ln = Booking.objects.get(pk=b["id"]).rooms.get()
        self.assertEqual(ln.rate_on(self.day), round10(self.base * Decimal("1.1")))
        self.assertEqual(ln.rate_on(self.day + timedelta(days=1)), self.base)


class MealPriceTest(RatesTestCase):
    def test_own_meal_price_and_back_to_standard(self):
        cp = MealPlan.objects.get(code="CP")
        body = {"unit": self.unit["TRH-sukhatal"], "room_category": self.std.id,
                "prices": [{"plan": cp.id, "price": "300", "offered": True}]}
        self.assertEqual(self.pm.post("/api/rates/meals/", body, format="json").status_code, 403)
        r = self.ho.post("/api/rates/meals/", body, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(len(r.data["own"]), 1)
        cat = {"room_category": self.std.id}
        b = self.book(start=self.day, nights=2, cat=cat, meal_plan=cp.id)
        self.assertEqual(b["meal_amount"], 300 * 2 * 2)
        body["prices"][0]["offered"] = False
        self.ho.post("/api/rates/meals/", body, format="json")
        r = self.fd.post("/api/bookings/", self.body(start=self.day, cat=cat, meal_plan=cp.id), format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("meal_plan", r.data)
        r = self.ho.post("/api/rates/meals/reset/", {"property": self.prop.id, "room_category": self.std.id}, format="json")
        self.assertEqual(r.data["own"], [])
        self.assertEqual(self.book(start=self.day, cat=cat, meal_plan=cp.id)["meal_amount"], 250 * 2 * 2)
