"""
Checks for booking sites: what is sent, that only differences are sent, and bookings that come in.
Run with:  python manage.py test apps.channels
"""

from datetime import timedelta
from decimal import Decimal
from unittest import mock

from apps.bookings.models import Booking
from apps.guests.models import GuestCategory
from apps.org.models import OrgUnit
from apps.rooms.models import PropertyRoomCategory, RoomCategory
from apps.system.models import IntegrationSetting
from apps.tariffs.models import MealPlan, Tariff
from apps.tariffs.services import round10
from apps.tariffs.tests import RatesTestCase

from . import services as S
from .models import BookingSource, ChannelListing, ChannelMapping, ChannelMessage, ChannelSent, ChannelSync
from .providers import TestProvider


class ChannelTestCase(RatesTestCase):
    def setUp(self):
        super().setUp()
        IntegrationSetting.objects.filter(kind="channel_manager").update(provider="TEST", is_active=True)
        self.mmt = BookingSource.objects.get(code="MMT")
        self.ep, self.cp = MealPlan.objects.get(code="EP"), MealPlan.objects.get(code="CP")
        r = self.save_mapping([(self.std.id, self.ep.id, "R1", "EP"), (self.std.id, self.cp.id, "R1", "CP")])
        self.assertEqual(r.status_code, 200, r.content)
        self.total = PropertyRoomCategory.objects.get(property=self.prop, room_category=self.std).count
        self.flush()

    def save_mapping(self, rows, client=None, **extra):
        return (client or self.ho).put("/api/channels/mapping/", {
            "property": self.prop.id, "channel": self.mmt.id, "hotel_code": "H1", "rows": [
                {"room_category": c, "meal_plan": p, "ota_room_id": a, "ota_rate_id": b} for c, p, a, b in rows],
            **extra}, format="json")

    def flush(self):
        return S.process_queue()

    def shown(self, rate="EP", day=None):
        s = ChannelSent.objects.get(mapping__ota_rate_id=rate, mapping__is_active=True)
        return S.from_ranges(s.ranges).get(day or self.day)

    def message(self, kind="NEW", ref="M100", start=None, nights=2, price="3000", rate="EP", rooms=1, **extra):
        ci = start or self.day
        return {"type": kind, "channel": "MMT", "hotel_code": "H1", "ref": ref, "check_in": str(ci),
                "check_out": str(ci + timedelta(days=nights)), "adults": 2, "children": 0,
                "guest": {"name": "Ravi Mehra", "phone": "+919811112222"},
                "rooms": [{"room_id": "R1", "rate_id": rate, "nights": [
                    {"date": str(ci + timedelta(days=i)), "price": price} for i in range(nights)]}] * rooms, **extra}


class SendingTest(ChannelTestCase):
    def test_site_price_has_markup_and_meals(self):
        rooms, price, least, closed = self.shown()
        self.assertEqual((rooms, least, closed), (self.total, 1, False))
        self.assertEqual(Decimal(price), round10(self.base * Decimal("1.1")))
        self.assertEqual(Decimal(self.shown("CP")[1]), round10(self.base * Decimal("1.1")) + 250 * 2)

    def test_only_differences_are_sent(self):
        self.assertFalse(ChannelSync.objects.filter(queued_at__isnull=False).exists())
        n = ChannelMessage.objects.count()
        S.touch([self.prop.id])
        self.flush()
        self.assertEqual(ChannelMessage.objects.count(), n)
        self.book(start=self.day, nights=1, cat={"room_category": self.std.id})
        self.flush()
        m = ChannelMessage.objects.first()
        self.assertEqual(ChannelMessage.objects.count(), n + 1)
        self.assertEqual([(u["from"], u["to"], u["rooms"]) for u in m.payload["updates"]],
                         [(str(self.day), str(self.day), self.total - 1)] * 2)

    def test_a_saved_booking_goes_out_by_itself(self):
        with self.captureOnCommitCallbacks(execute=True):
            self.book(start=self.day, nights=1, cat={"room_category": self.std.id})
        self.assertEqual(self.shown()[0], self.total - 1)

    def test_rate_change_rules_and_pause(self):
        self.change(self.pm, 10)
        r = self.pm.post("/api/rates/rules/", {"unit": self.unit["TRH-sukhatal"], "kind": "MIN", "value": 3,
                                               "start_date": str(self.day), "end_date": str(self.day)}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.pm.post("/api/rates/rules/", {"unit": self.unit["TRH-sukhatal"], "kind": "KEEP", "value": 2,
                                           "start_date": str(self.day), "end_date": str(self.day)}, format="json")
        self.flush()
        rooms, price, least, closed = self.shown()
        self.assertEqual((rooms, least, closed), (self.total - 2, 3, False))
        self.assertEqual(Decimal(price), round10(round10(self.base * Decimal("1.1")) * Decimal("1.1")))
        self.assertEqual(self.shown(day=self.day + timedelta(days=1))[2], 1)
        rule = self.pm.get("/api/rates/rules/").data["results"][0]
        self.assertEqual(self.pm.post(f"/api/rates/rules/{rule['id']}/remove/").status_code, 200)
        self.assertEqual(self.ho.post("/api/channels/site/", {"channel": self.mmt.id, "selling": False}).status_code, 200)
        self.flush()
        self.assertEqual((self.shown()[0], self.shown()[3]), (0, True))

    def test_govt_quota_is_not_offered(self):
        from apps.bookings.models import GovtQuota
        GovtQuota.objects.create(property=self.prop, room_category=self.std, rooms=1, release_days=2)
        self.flush()
        self.assertEqual(self.shown()[0], self.total - 1)
        self.assertEqual(self.shown(day=self.today + timedelta(days=1))[0], self.total)  # released

    def test_failure_is_kept_and_sent_later(self):
        with mock.patch.object(TestProvider, "push", side_effect=OSError("no answer")):
            self.change(self.ho, 20, "TRH-sukhatal")
            self.assertEqual(self.flush()["failed"], 1)
            self.assertEqual(self.flush()["failed"], 1)
        self.assertEqual(ChannelMessage.objects.filter(status="FAILED").count(), 1)
        self.assertEqual(Decimal(self.shown()[1]), round10(self.base * Decimal("1.1")))
        self.assertEqual(self.flush(), {"done": 1, "failed": 0, "waiting": 0})
        self.assertFalse(ChannelMessage.objects.filter(status="FAILED").exists())
        self.assertEqual(Decimal(self.shown()[1]), round10(round10(self.base * Decimal("1.2")) * Decimal("1.1")))

    def test_removed_and_recoded_rooms(self):
        self.assertEqual(self.save_mapping([(self.std.id, self.ep.id, "R9", "EP")]).status_code, 200)
        self.flush()
        ups = ChannelMessage.objects.first().payload["updates"]
        self.assertTrue(all(u["closed"] for u in ups if u["room_id"] == "R1"))
        self.assertTrue(any(not u["closed"] for u in ups if u["room_id"] == "R9"))
        self.assertEqual(ChannelSent.objects.count(), 1)
        # Swap the code to another room: the site must see the new room, not a closed one.
        dlx = RoomCategory.objects.get(code="DLX")
        self.assertEqual(self.save_mapping([(dlx.id, self.ep.id, "R9", "EP")]).status_code, 200)
        self.flush()
        ups = ChannelMessage.objects.first().payload["updates"]
        self.assertFalse(any(u["closed"] for u in ups))

    def test_rights(self):
        self.assertEqual(self.save_mapping([], self.clm).status_code, 403)
        self.assertEqual(self.clm.get("/api/channels/overview/").status_code, 200)
        self.assertEqual(self.pm.get("/api/channels/overview/").status_code, 403)
        self.assertEqual(self.pm.post("/api/channels/sync/").status_code, 200)
        self.assertEqual(self.save_mapping([(self.std.id, self.ep.id, "A", "")]).status_code, 400)
        self.assertEqual(self.pm.patch("/api/rates/sites/", {"channel": self.mmt.id, "markup_percent": 5}).status_code, 403)
        self.assertEqual(self.ho.patch("/api/rates/sites/", {"channel": self.mmt.id, "markup_percent": 40}).status_code, 400)
        self.assertEqual(self.ho.patch("/api/rates/sites/", {"channel": self.mmt.id, "markup_percent": 5}).status_code, 200)

    def test_nothing_happens_without_a_channel_manager(self):
        IntegrationSetting.objects.filter(kind="channel_manager").update(is_active=False)
        self.change(self.ho, 20, "TRH-sukhatal")
        self.assertFalse(ChannelSync.objects.filter(queued_at__isnull=False).exists())
        self.assertEqual(self.ho.post("/api/channels/sync/").status_code, 400)


class ReceivingTest(ChannelTestCase):
    def test_new_booking_at_the_sites_price(self):
        m = S.receive(self.message())
        self.assertEqual((m.status, m.text), ("OK", ""))
        b = m.booking
        self.assertEqual((b.status, b.property, b.source, b.ota_ref), ("CONFIRMED", self.prop, self.mmt, "M100"))
        self.assertEqual((b.room_amount, b.tax_amount, b.total_amount), (6000, 300, 6300))
        self.assertEqual((b.paid_amount, b.balance), (6300, 0))  # MakeMyTrip collects from the guest
        self.assertEqual(b.payments.get().mode.code, "OTA")
        self.assertEqual(b.commission_amount, 1080)  # 18%
        self.assertEqual(b.guest.full_name, "Ravi Mehra")

    def test_repeated_message_makes_one_booking(self):
        a, b = S.receive(self.message()), S.receive(self.message())
        self.assertEqual((a.booking_id, b.status), (b.booking_id, "OK"))
        self.assertEqual(Booking.objects.filter(ota_ref="M100").count(), 1)
        self.assertEqual(a.booking.payments.count(), 1)

    def test_meals_are_split_out_and_the_bill_matches(self):
        b = S.receive(self.message(start=self.today, rate="CP", price="3500")).booking
        self.assertEqual((b.meal_plan, b.meal_amount, b.room_amount), (self.cp, 1000, 6000))
        r = self.fd.post(f"/api/bookings/{b.id}/check_in/", {"id_proof_no": "1234"}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.data["bill_total"], b.total_amount)
        self.assertEqual(r.data["balance"], 0)

    def test_full_house_is_taken_and_flagged(self):
        self.book(start=self.day, qty=self.total, cat={"room_category": self.std.id})
        m = S.receive(self.message())
        self.assertEqual(m.status, "ATTENTION")
        self.assertIn("Overbooked", m.text)
        self.assertEqual(m.booking.status, "CONFIRMED")
        self.assertIn("Overbooked", self.fd.get(f"/api/bookings/{m.booking_id}/").data["channel_notes"][0])
        self.assertEqual(self.ho.post(f"/api/channels/messages/{m.id}/handled/").status_code, 200)
        self.assertEqual(self.fd.get(f"/api/bookings/{m.booking_id}/").data["channel_notes"], [])

    def test_change_and_cancel(self):
        b = S.receive(self.message()).booking
        m = S.receive(self.message("MODIFY", nights=3))
        self.assertEqual((m.status, m.booking_id), ("OK", b.id))
        b.refresh_from_db()
        self.assertEqual((b.nights, b.total_amount, b.paid_amount), (3, 9450, 9450))
        S.receive(self.message("MODIFY", nights=1))
        b = Booking.objects.get(pk=b.pk)
        self.assertEqual((b.total_amount, b.paid_amount), (3150, 3150))
        # The desk cannot change dates the site controls, but can add a note.
        r = self.fd.patch(f"/api/bookings/{b.id}/", {"check_out": str(self.day + timedelta(days=4))}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.fd.patch(f"/api/bookings/{b.id}/", {"purpose": "Trek"}, format="json").status_code, 200)
        m = S.receive(self.message("CANCEL", refund="3150"))
        b = Booking.objects.get(pk=b.pk)
        self.assertEqual((m.status, b.status, b.paid_amount), ("OK", "CANCELLED", 0))
        S.receive(self.message("CANCEL", refund="3150"))
        self.assertEqual(Booking.objects.get(pk=b.pk).paid_amount, 0)  # not refunded twice

    def test_change_after_check_in_is_left_to_a_person(self):
        b = S.receive(self.message(start=self.today)).booking
        self.fd.post(f"/api/bookings/{b.id}/check_in/", {"id_proof_no": "1234"}, format="json")
        for kind in ("MODIFY", "CANCEL"):
            m = S.receive(self.message(kind, start=self.today, nights=3))
            self.assertEqual(m.status, "ATTENTION")
        b.refresh_from_db()
        self.assertEqual((b.status, b.nights), ("CHECKED_IN", 2))

    def test_unknown_room_fails_then_works_after_mapping(self):
        msg = self.message()
        msg["rooms"][0] = {**msg["rooms"][0], "room_id": "NEW"}
        m = S.receive(msg)
        self.assertEqual((m.status, m.booking), ("FAILED", None))
        self.assertIn("Room mapping", m.text)
        dlx = RoomCategory.objects.get(code="DLX")
        self.save_mapping([(self.std.id, self.ep.id, "R1", "EP"), (dlx.id, self.ep.id, "NEW", "EP")])
        r = self.ho.post(f"/api/channels/messages/{m.id}/retry/")
        self.assertEqual((r.status_code, r.data["status"]), (200, "OK"), r.content)
        self.assertTrue(r.data["booking_no"])
        self.assertEqual(self.ho.post(f"/api/channels/messages/{m.id}/retry/").status_code, 400)

    def test_bad_messages_are_kept_not_lost(self):
        for change in ({"channel": "XYZ"}, {"hotel_code": "?"}, {"ref": ""}, {"check_in": "soon"}, {"rooms": []},
                       {"guest": {}}, {"check_out": str(self.day + timedelta(days=5))},
                       {"rooms": [{"room_id": "R1", "rate_id": "EP", "nights": [{"date": str(self.day), "price": "NaN"}]}]}):
            m = S.receive({**self.message(), **change})
            self.assertEqual(m.status, "FAILED", change)
            self.assertTrue(m.text)
        self.assertEqual(S.receive(self.message("CANCEL", ref="NEVER")).status, "FAILED")
        self.assertFalse(Booking.objects.filter(from_channel=True).exists())

    def test_test_booking_follows_what_the_site_shows(self):
        ep = ChannelMapping.objects.get(ota_rate_id="EP")
        r = self.ho.post("/api/channels/test/", {"mapping": ep.id, "check_in": str(self.day), "nights": 2}, format="json")
        self.assertEqual((r.status_code, r.data["status"]), (201, "OK"), r.content)
        b = Booking.objects.get(pk=r.data["booking"])
        self.assertEqual(b.room_amount, 2 * round10(self.base * Decimal("1.1")))
        self.flush()
        r = self.ho.post("/api/channels/test/follow_up/", {"booking": b.id, "kind": "MODIFY"}, format="json")
        self.assertEqual((r.status_code, r.data["status"]), (200, "OK"), r.content)
        b.refresh_from_db()
        self.assertEqual(b.nights, 3)
        self.book(start=self.day, nights=1, qty=self.total - 1, cat={"room_category": self.std.id})
        self.flush()
        r = self.ho.post("/api/channels/test/", {"mapping": ep.id, "check_in": str(self.day), "nights": 1}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("sold out", str(r.data))
        self.ho.post("/api/channels/test/follow_up/", {"booking": b.id, "kind": "CANCEL"}, format="json")
        b.refresh_from_db()
        self.assertEqual(b.status, "CANCELLED")
