"""
Checks for bookings: availability, govt rate and discount approvals, cancel, check-in, check-out,
and the dashboard reading real bookings.   Run with:  python manage.py test
"""

from datetime import timedelta
from io import StringIO

from django.core.management import call_command
from django.utils import timezone

from apps.core.tests import SeededTestCase
from apps.org.models import Property
from apps.rooms.models import Room

from .models import ApprovalRequest, Booking


class BookingTestCase(SeededTestCase):
    def setUp(self):
        self.fd = self.client_for("fd.sukhatal")
        self.opts = self.fd.get("/api/bookings/options/").data
        self.prop = Property.objects.get(short_name="Sukhatal")
        self.code = {k: {x["code"]: x["id"] for x in self.opts[k]}
                     for k in ("guest_categories", "sources", "payment_modes", "cancellation_reasons",
                               "discount_types", "id_proof_types")}
        self.today = timezone.localdate()

    def cat(self, start, nights=2):
        """A room type at Sukhatal with a free room on those dates."""
        ci, co = start, start + timedelta(days=nights)
        r = self.fd.get(f"/api/bookings/availability/?property={self.prop.id}&check_in={ci}&check_out={co}")
        self.assertEqual(r.status_code, 200, r.content)
        return next(t for t in r.data["room_types"] if t["free"] > 0 and not t["sold_per_bed"])

    def body(self, start, nights=2, qty=1, category="PUBLIC", source="WALKIN", cat=None, **extra):
        cat = cat or self.cat(start, nights)
        return {"property": self.prop.id, "check_in": str(start), "check_out": str(start + timedelta(days=nights)),
                "rooms": [{"room_category": cat["room_category"], "quantity": qty}], "adults": 2,
                "guest_category": self.code["guest_categories"][category], "source": self.code["sources"][source],
                "guest": {"full_name": "Asha Rawat", "mobile": "9876500001"}, **extra}

    def book(self, client=None, **kw):
        r = (client or self.fd).post("/api/bookings/", self.body(**kw), format="json")
        self.assertEqual(r.status_code, 201, r.content)
        return r.data


class BookingFlowTest(BookingTestCase):
    def test_public_booking_is_confirmed_and_priced_with_gst(self):
        b = self.book(start=self.today + timedelta(days=10))
        self.assertEqual(b["status"], "CONFIRMED")
        self.assertTrue(b["booking_no"].startswith("BK"))
        rate = b["lines"][0]["rate"]
        self.assertEqual(b["room_amount"], rate * 2)
        self.assertGreater(b["tax_amount"], 0)
        self.assertEqual(b["total_amount"], b["room_amount"] + b["tax_amount"])

    def test_cannot_overbook(self):
        start = self.today + timedelta(days=20)
        cat = self.cat(start)
        self.book(start=start, qty=cat["free"], cat=cat)
        r = self.fd.post("/api/bookings/", self.body(start=start, cat=cat), format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("Not enough rooms", str(r.data["rooms"]))

    def test_govt_rate_needs_approval_from_protocol(self):
        start = self.today + timedelta(days=12)
        cat = self.cat(start)
        public = self.book(start=start, cat=cat)
        b = self.book(start=start, cat=cat, category="GOVT_DUTY", source="GOVT", requisition_ref="DM/2026/77")
        self.assertEqual(b["status"], "PENDING")
        self.assertLess(b["lines"][0]["rate"], public["lines"][0]["rate"])
        req = ApprovalRequest.objects.get(booking_id=b["id"])
        # Front desk may not approve; a cluster manager has no govt approval right; protocol does.
        self.assertEqual(self.fd.post(f"/api/approvals/{req.id}/decide/", {"decision": "approve"}).status_code, 403)
        clm = self.client_for("clm.nainital")
        self.assertEqual(clm.post(f"/api/approvals/{req.id}/decide/", {"decision": "approve"}).status_code, 403)
        pc = self.client_for("protocol")
        self.assertEqual(pc.post(f"/api/approvals/{req.id}/decide/", {"decision": "approve"}).status_code, 200)
        self.assertEqual(Booking.objects.get(pk=b["id"]).status, "CONFIRMED")

    def test_govt_eligible_user_books_govt_rate_directly(self):
        sr = self.client_for("state.reservations")
        b = self.book(client=sr, start=self.today + timedelta(days=14), category="GOVT_DUTY", source="GOVT",
                      requisition_ref="L/1")
        self.assertEqual(b["status"], "CONFIRMED")

    def test_requisition_needed_for_govt_on_duty(self):
        r = self.fd.post("/api/bookings/", self.body(start=self.today + timedelta(days=5), category="GOVT_DUTY",
                                                     source="GOVT"), format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("requisition_ref", r.data)

    def test_discount_within_limit_and_above_limit(self):
        pm = self.client_for("pm.sukhatal")
        start = self.today + timedelta(days=15)
        promo = self.code["discount_types"]["PROMO"]
        ok = self.book(client=pm, start=start, discount_type=promo, discount_percent="10")
        self.assertEqual(ok["status"], "CONFIRMED")
        self.assertGreater(ok["discount_amount"], 0)
        big = self.book(client=pm, start=start, discount_type=promo, discount_percent="18")
        self.assertEqual(big["status"], "PENDING")
        req = ApprovalRequest.objects.get(booking_id=big["id"])
        # The cluster manager's limit is 20%, so they may approve 18%.
        clm = self.client_for("clm.nainital")
        self.assertEqual(clm.post(f"/api/approvals/{req.id}/decide/", {"decision": "approve"}).status_code, 200)

    def test_rejected_booking_releases_rooms(self):
        start = self.today + timedelta(days=25)
        cat = self.cat(start)
        b = self.book(start=start, qty=cat["free"], cat=cat, category="GOVT_DUTY", source="GOVT",
                      requisition_ref="X/1")
        req = ApprovalRequest.objects.get(booking_id=b["id"])
        pc = self.client_for("protocol")
        self.assertEqual(pc.post(f"/api/approvals/{req.id}/decide/", {"decision": "reject"}).status_code, 400)
        pc.post(f"/api/approvals/{req.id}/decide/", {"decision": "reject", "note": "No entitlement"})
        self.assertEqual(Booking.objects.get(pk=b["id"]).status, "REJECTED")
        self.assertEqual(self.cat(start, 2)["free"] >= 1, True)

    def test_modify_and_cancel_with_refund(self):
        b = self.book(start=self.today + timedelta(days=30),
                      advance={"amount": "1000", "mode": self.code["payment_modes"]["CASH"]})
        r = self.fd.patch(f"/api/bookings/{b['id']}/", {"check_out": str(self.today + timedelta(days=33))},
                          format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.data["nights"], 3)
        self.assertGreater(r.data["total_amount"], b["total_amount"])
        r = self.fd.post(f"/api/bookings/{b['id']}/cancel/", {"reason": self.code["cancellation_reasons"]["GUEST"]},
                         format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.data["status"], "CANCELLED")
        # 30 days ahead: full refund under the default policy. Front desk has no refund limit, so it waits.
        self.assertEqual(r.data["refund_amount"], 1000)
        self.assertEqual(r.data["refund_status"], "PENDING")

    def test_check_in_and_check_out(self):
        b = self.book(start=self.today, nights=1)
        self.assertIn("check_in", b["actions"])
        r = self.fd.post(f"/api/bookings/{b['id']}/check_in/", {}, format="json")
        self.assertEqual(r.status_code, 400)  # ID proof first
        r = self.fd.post(f"/api/bookings/{b['id']}/check_in/",
                         {"id_proof_type": self.code["id_proof_types"]["AADHAAR"], "id_proof_no": "XXXX-1234"},
                         format="json")
        self.assertEqual(r.status_code, 200, r.content)
        room = Room.objects.get(pk=r.data["lines"][0]["room"])
        self.assertEqual(room.status.code, "OCC")
        r = self.fd.post(f"/api/bookings/{b['id']}/check_out/", {}, format="json")
        self.assertEqual(r.status_code, 400)  # balance due
        r = self.fd.post(f"/api/bookings/{b['id']}/check_out/",
                         {"payment": {"amount": str(r.data and b["total_amount"]),
                                      "mode": self.code["payment_modes"]["CASH"]}}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.data["status"], "CHECKED_OUT")
        room.refresh_from_db()
        self.assertEqual(room.status.code, "VD")

    def test_reservation_centre_cannot_check_in(self):
        rc = self.client_for("reservation.centre")
        b = self.book(client=rc, start=self.today, nights=1)
        self.assertNotIn("check_in", b["actions"])
        self.assertEqual(rc.post(f"/api/bookings/{b['id']}/check_in/", {}, format="json").status_code, 403)

    def test_scope_and_roles(self):
        b = self.book(start=self.today + timedelta(days=3))
        self.assertEqual(self.client_for("clm.almora").get(f"/api/bookings/{b['id']}/").status_code, 404)
        self.assertEqual(self.client_for("clm.nainital").get(f"/api/bookings/{b['id']}/").status_code, 200)
        self.assertEqual(self.client_for("hk.sukhatal").get("/api/bookings/").status_code, 403)
        acc = self.client_for("accounts")
        self.assertEqual(acc.get("/api/bookings/").status_code, 200)
        self.assertEqual(acc.post("/api/bookings/", self.body(start=self.today + timedelta(days=3)),
                                  format="json").status_code, 403)


class DashboardFromBookingsTest(SeededTestCase):
    def test_dashboard_uses_real_bookings(self):
        call_command("seed_bookings", stdout=StringIO())
        r = self.client_for("ho.admin").get("/api/dashboard/summary/")
        self.assertEqual(r.status_code, 200)
        self.assertFalse(r.data["sample"])
        k = r.data["kpis"]
        self.assertGreater(k["occupancy_tonight"], 0)
        self.assertLessEqual(k["occupancy_tonight"], 100)
        self.assertEqual(k["pending_approvals"], ApprovalRequest.objects.filter(status="PENDING").count())
        self.assertEqual(sum(c["value"] for c in r.data["channel_mix"]) > 0, True)
        # The house picture, the week ahead and the guest list agree with the figures above.
        d = self.client_for("pm.sukhatal").get("/api/dashboard/summary/").data
        sold = sum(c["sold"] for c in d["rooms_tonight"])
        self.assertAlmostEqual(100 * sold / d["kpis"]["rooms"], d["kpis"]["occupancy_tonight"], delta=0.1)
        self.assertEqual(len(d["week"]), 7)
        short = self.client_for("pm.sukhatal").get("/api/dashboard/summary/?days=7").data
        self.assertEqual(short["kpis"]["occupancy_change"], d["kpis"]["occupancy_change"])
        self.assertEqual(d["week"][0]["arrivals"], d["kpis"]["arrivals_today"])
        self.assertEqual(d["week"][0]["departures"], d["kpis"]["departures_today"])
        self.assertEqual(len(d["arriving"]), d["kpis"]["arrivals_today"])


class GovtQuotaTest(BookingTestCase):
    """Rooms kept for govt bookings: set by the Super admin, closed to public bookings, released near the date."""

    def quota(self, cat, rooms, release_days=2, client=None):
        r = (client or self.client_for("superadmin")).post("/api/govt-quotas/", {
            "property": self.prop.id, "room_category": cat["room_category"], "rooms": rooms,
            "release_days": release_days}, format="json")
        return r

    def test_only_super_admin_sets_quotas(self):
        cat = self.cat(self.today + timedelta(days=10))
        for who in ("ho.admin", "state.reservations", "pm.sukhatal", "fd.sukhatal"):
            self.assertEqual(self.quota(cat, 1, client=self.client_for(who)).status_code, 403, who)
        r = self.quota(cat, cat["total"] + 1)
        self.assertEqual(r.status_code, 400)
        self.assertIn("only", str(r.data["rooms"]))
        r = self.quota(cat, 1)
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(self.quota(cat, 1).status_code, 400)  # a second quota for the same dates
        # Front desk may see the quota of their own guest house, not another cluster's.
        self.assertEqual(self.fd.get(f"/api/govt-quotas/?property={self.prop.id}").data["count"], 1)
        self.assertEqual(self.client_for("clm.almora").get("/api/govt-quotas/").data["count"], 0)
        # ...and may not change it.
        self.assertEqual(self.fd.patch(f"/api/govt-quotas/{r.data['id']}/", {"rooms": 0}, format="json")
                         .status_code, 403)

    def test_public_cannot_take_quota_rooms_but_govt_can(self):
        start = self.today + timedelta(days=20)
        cat = self.cat(start)
        free = cat["free"]
        self.assertGreaterEqual(free, 2)
        self.assertEqual(self.quota(cat, 2).status_code, 201)
        self.assertEqual(self.cat(start)["free"], free - 2)
        # Public guests can fill everything except the 2 quota rooms...
        self.book(start=start, qty=free - 2, cat=cat)
        r = self.fd.post("/api/bookings/", self.body(start=start, cat=cat), format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("kept for govt", str(r.data["rooms"]))
        # ...a govt booking still gets one.
        sr = self.client_for("state.reservations")
        b = self.book(client=sr, start=start, cat=cat, category="GOVT_DUTY", source="GOVT", requisition_ref="L/9")
        self.assertEqual(b["status"], "CONFIRMED")
        govt = self.fd.get(f"/api/bookings/availability/?property={self.prop.id}&check_in={start}"
                           f"&check_out={start + timedelta(days=2)}"
                           f"&guest_category={self.code['guest_categories']['GOVT_DUTY']}").data
        self.assertEqual(next(t for t in govt["room_types"] if t["room_category"] == cat["room_category"])["free"], 1)

    def test_quota_is_released_close_to_the_date(self):
        start = self.today + timedelta(days=1)
        cat = self.cat(start, nights=1)
        free = cat["free"]
        self.assertEqual(self.quota(cat, 1, release_days=3).status_code, 201)
        self.assertEqual(self.cat(start, nights=1)["free"], free)  # tomorrow is inside the release window
        far = self.today + timedelta(days=40)
        r = self.fd.get(f"/api/bookings/availability/?property={self.prop.id}&check_in={far}"
                        f"&check_out={far + timedelta(days=1)}").data
        row = next(t for t in r["room_types"] if t["room_category"] == cat["room_category"])
        self.assertEqual(row["kept_for_govt"], 1)  # 40 days ahead the quota room is still kept


class RoomCalendarTest(BookingTestCase):
    def test_calendar_shows_bookings_quota_and_scope(self):
        start = self.today + timedelta(days=2)
        b = self.book(start=start, nights=3)
        r = self.fd.get(f"/api/bookings/calendar/?property={self.prop.id}&start={self.today}&days=7")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(len(r.data["days"]), 7)
        self.assertTrue(r.data["days"][0]["is_today"])
        self.assertTrue(r.data["can_book"])
        bars = [bar for c in r.data["categories"] for row in c["rows"] for lane in row["lanes"] for bar in lane]
        mine = next(bar for bar in bars if bar["booking"] == b["id"])
        self.assertEqual((mine["start"], mine["span"], mine["state"]), (2, 3, "booked"))
        # Every room of the guest house has a row.
        rows = sum(1 for c in r.data["categories"] for row in c["rows"] if row["kind"] == "room")
        self.assertEqual(rows, Room.objects.filter(property=self.prop, is_active=True).count())
        # Out of scope and bad input.
        self.assertEqual(self.client_for("clm.almora").get(
            f"/api/bookings/calendar/?property={self.prop.id}").status_code, 400)
        self.assertEqual(self.client_for("hk.sukhatal").get(
            f"/api/bookings/calendar/?property={self.prop.id}").status_code, 403)
        self.assertFalse(self.client_for("accounts").get(
            f"/api/bookings/calendar/?property={self.prop.id}").data["can_book"])

    def test_calendar_quota_row(self):
        start = self.today + timedelta(days=10)
        cat = self.cat(start)
        self.client_for("superadmin").post("/api/govt-quotas/", {
            "property": self.prop.id, "room_category": cat["room_category"], "rooms": 1, "release_days": 2},
            format="json")
        r = self.fd.get(f"/api/bookings/calendar/?property={self.prop.id}&start={self.today}&days=14").data
        c = next(c for c in r["categories"] if c["room_category"] == cat["room_category"])
        self.assertEqual(c["govt_quota"], 1)
        self.assertEqual(c["quota"][0], 0)  # today: released
        self.assertEqual(c["quota"][10], 1)
        self.assertEqual(c["free_govt"][10] - c["free"][10], 1)
