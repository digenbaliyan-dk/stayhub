"""
Checks for guests: the list and its figures, who sees whom, notes, VIP, the block list, returning guests.
Run with:  python manage.py test apps.guests
"""

import os
import shutil
import tempfile
from datetime import timedelta
from decimal import Decimal
from io import BytesIO
from unittest import mock

from django.core.files.storage import FileSystemStorage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.utils import timezone
from PIL import Image
from rest_framework.test import APIClient

from apps.billing.tests import BillingTestCase
from apps.bookings.models import ApprovalRequest, Booking, Guest, GuestIdPhoto, GuestLog, mobile_key
from apps.geography.models import Nationality
from apps.guests.models import Account, AccountType, GuestBlockReason
from apps.org.models import Property
from apps.system.models import GeneralSetting
from apps.users.models import Role, RolePermission

URL = "/api/guests/"
ASHA, RAVI = {"full_name": "Asha Rawat", "mobile": "9876500001"}, {"full_name": "Ravi Pant", "mobile": "9876500002"}


class GuestTestCase(BillingTestCase):
    def setUp(self):
        super().setUp()
        self.pm, self.ho = self.client_for("pm.sukhatal"), self.client_for("ho.admin")
        self.start = self.today + timedelta(days=10)
        self.reason = GuestBlockReason.objects.get(code="NONPAY")

    def stay(self, guest=ASHA, amount=5000, days_ago=10, nights=2, short_name="Sukhatal", **kw):
        """A finished stay, straight into the tables."""
        g, _ = Guest.objects.get_or_create(**guest)
        ci = self.today - timedelta(days=days_ago)
        like = Booking.objects.get(pk=self.book(start=self.start)["id"]) if not hasattr(self, "like") else self.like
        self.like = like
        return Booking.objects.create(
            property=Property.objects.get(short_name=short_name), guest=g, guest_category=like.guest_category,
            source=like.source, check_in=ci, check_out=ci + timedelta(days=nights), total_amount=amount,
            status="CHECKED_OUT", **kw)

    def rows(self, client=None, **params):
        r = (client or self.fd).get(URL, params)
        self.assertEqual(r.status_code, 200, r.content)
        return r.data["results"]

    def act(self, g, what, body=None, client=None, code=200):
        r = (client or self.pm).post(f"{URL}{g.id}/{what}/", body or {}, format="json")
        self.assertEqual(r.status_code, code, r.content)
        return r.data

    def block(self, guest=ASHA, client=None):
        g = Guest.objects.get(**guest)
        self.act(g, "block", {"reason": self.reason.id, "note": "Left without paying"}, client)
        g.refresh_from_db()
        return g


class GuestListTest(GuestTestCase):
    def test_figures_count_finished_and_running_stays_only(self):
        self.stay(amount=5000, nights=2)
        self.stay(amount=7000, nights=3, days_ago=40)
        row = next(r for r in self.rows() if r["full_name"] == "Asha Rawat")  # she also has one booking ahead
        self.assertEqual((row["stays"], row["nights"], row["spend"]), (2, 5, Decimal(12000)))
        self.assertEqual(row["last_stay"], self.today - timedelta(days=10))
        self.assertEqual(row["places"], ["Sukhatal"])

    def test_spend_uses_the_folio_and_leaves_out_department_bills(self):
        b = self.in_house()
        self.post(b["id"], "charges", {"charge_head": self.head["LAUNDRY"], "rate": "100"}, code=201)
        acc = Account.objects.create(code="T-1", name="Dept", type=AccountType.objects.first())
        self.stay(amount=9000, account=acc)
        self.stay(amount=300, account=acc, pay_at_desk=True)
        row = self.rows()[0]
        self.assertEqual(row["stays"], 3)
        self.assertEqual(row["spend"], b["total_amount"] + Decimal("118.00") + 300)
        self.assertTrue(row["in_house"])

    def test_segments_search_sort_and_summary(self):
        self.stay(amount=5000)
        self.stay(amount=6000)
        self.stay(RAVI, amount=45000)
        names = lambda **p: [r["full_name"] for r in self.rows(**p)]  # noqa: E731
        self.assertEqual(names(), ["Ravi Pant", "Asha Rawat"])
        self.assertEqual(names(sort="stays"), ["Asha Rawat", "Ravi Pant"])
        self.assertEqual(names(segment="repeat"), ["Asha Rawat"])
        self.assertEqual(names(segment="vip"), ["Ravi Pant"])  # spent over Rs 40,000
        self.assertEqual(names(segment="blocked"), [])
        self.assertEqual(names(search="+91 98765 00002"), ["Ravi Pant"])
        self.assertEqual(names(search="asha"), ["Asha Rawat"])
        s = self.fd.get(f"{URL}summary/").data
        self.assertEqual((s["guests"], s["repeat"], s["vip"], s["blocked"]), (2, 1, 1, 0))
        GeneralSetting.objects.filter(key="guest_vip_spend").update(value="0")
        self.assertEqual(names(segment="vip"), [])
        self.act(Guest.objects.get(**ASHA), "vip", {"vip": True})
        self.assertEqual(names(segment="vip"), ["Asha Rawat"])

    def test_users_see_only_guests_and_stays_of_their_part(self):
        self.stay(amount=5000)
        self.stay(amount=8000, short_name="Almora")
        other = self.stay(RAVI, short_name="Almora").guest
        self.assertEqual([r["full_name"] for r in self.rows()], ["Asha Rawat"])
        self.assertEqual(self.rows()[0]["spend"], 5000)
        self.assertEqual(self.rows(self.ho, search="asha")[0]["spend"], 13000)
        self.assertEqual(self.fd.get(f"{URL}{other.id}/").status_code, 404)
        self.act(other, "block", {"reason": self.reason.id, "note": "x"}, code=404)
        asha = Guest.objects.get(**ASHA)
        seen = self.fd.get(f"{URL}{asha.id}/").data["bookings"]
        self.assertEqual({b["property_name"] for b in seen}, {"Sukhatal"})
        self.assertEqual(self.client_for("hk.sukhatal").get(URL).status_code, 403)


class GuestChangeTest(GuestTestCase):
    def test_desk_keeps_notes_and_details_and_the_change_is_recorded(self):
        g = self.stay().guest
        r = self.fd.patch(f"{URL}{g.id}/", {"staff_note": "Vegetarian", "city": "Almora"}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual((r.data["staff_note"], r.data["city"]), ("Vegetarian", "Almora"))
        self.assertEqual({x["action"] for x in r.data["log"]}, {"Note for staff changed", "Details changed"})
        self.assertEqual(self.fd.patch(f"{URL}{g.id}/", {"mobile": "12"}, format="json").status_code, 400)
        self.fd.patch(f"{URL}{g.id}/", {"mobile": "+91 98765 00009"}, format="json")
        self.assertEqual(Guest.objects.get(pk=g.pk).mobile_key, "9876500009")

    def test_aadhaar_shows_only_its_last_digits(self):
        g = self.stay().guest
        r = self.fd.patch(f"{URL}{g.id}/", {"id_proof_type": self.code["id_proof_types"]["AADHAAR"],
                                            "id_proof_no": "123412341234"}, format="json")
        self.assertEqual(r.data["id_proof_no"], "XXXX 1234")
        self.assertNotIn("123412341234", str(r.content))

    def test_who_may_mark_vip_block_and_unblock(self):
        g = self.stay().guest
        body = {"reason": self.reason.id, "note": "Left without paying"}
        self.act(g, "vip", {"vip": True}, self.fd, 403)
        self.act(g, "block", body, self.fd, 403)
        self.act(g, "block", {"reason": self.reason.id}, code=400)  # says what happened
        self.act(g, "block", {"note": "x"}, code=400)
        d = self.act(g, "block", body)
        self.assertEqual((d["block"]["reason"], d["block"]["note"]), ("Non-payment", "Left without paying"))
        self.assertNotIn("unblock", d["actions"])
        self.act(g, "block", body, code=400)  # already
        self.act(g, "unblock", {"note": "Paid"}, code=403)
        self.act(g, "unblock", {}, self.ho, 400)
        self.assertIsNone(self.act(g, "unblock", {"note": "Paid"}, self.ho)["block"])
        self.assertEqual(list(GuestLog.objects.filter(guest=g).values_list("action", flat=True)), ["UNBLOCK", "BLOCK"])

    def test_the_role_named_on_the_reason_may_unblock(self):
        GuestBlockReason.objects.filter(pk=self.reason.pk).update(unblock_role=Role.objects.get(code="PM"))
        self.stay()
        self.act(self.block(), "unblock", {"note": "Paid at the desk"})

    def test_a_block_cannot_be_walked_around_by_changing_the_number(self):
        ahead = self.book(start=self.start)
        g = self.block()
        for url, body in [(f"{URL}{g.id}/", {"mobile": "9000000000"}),
                          (f"/api/bookings/{ahead['id']}/", {"guest": {"mobile": "9000000000"}})]:
            self.assertEqual(self.fd.patch(url, body, format="json").status_code, 403)
        # The same number typed another way, and other details, are fine.
        self.assertEqual(self.fd.patch(f"{URL}{g.id}/", {"mobile": "+91 9876500001", "city": "Delhi"},
                                       format="json").status_code, 200)


class BlockedBookingTest(GuestTestCase):
    def setUp(self):
        super().setUp()
        self.stay()
        self.block()

    def test_booking_waits_for_head_office(self):
        b = self.book(start=self.start)
        self.assertEqual(b["status"], "PENDING")
        self.assertIn("Left without paying", b["guest"]["blocked"])
        req = ApprovalRequest.objects.get(booking_id=b["id"])
        self.assertEqual(req.approval_type.code, "BLOCKED")
        url = f"/api/approvals/{req.id}/decide/"
        self.assertEqual(self.pm.post(url, {"decision": "approve"}).status_code, 403)
        self.assertEqual(self.ho.post(url, {"decision": "approve"}).status_code, 200)
        self.assertEqual(Booking.objects.get(pk=b["id"]).status, "CONFIRMED")
        # Once allowed, a later change of the booking does not ask again.
        r = self.fd.patch(f"/api/bookings/{b['id']}/", {"guest": {"mobile": "9876500001"}}, format="json")
        self.assertEqual(r.data["status"], "CONFIRMED")

    def test_another_spelling_of_the_name_or_number_is_still_blocked(self):
        for guest in ({"full_name": "A. Rawat", "mobile": "9876500001"},
                      {"full_name": "Asha Rawat", "mobile": "+91 98765 00001"}):
            r = self.fd.post("/api/bookings/", {**self.body(start=self.start), "guest": guest}, format="json")
            self.assertEqual((r.status_code, r.data["status"]), (201, "PENDING"), r.content)
        self.assertEqual(Guest.objects.filter(mobile_key="9876500001").count(), 2)  # not a third profile

    def test_head_office_books_directly_and_it_stays_on_record(self):
        b = self.book(client=self.ho, start=self.start)
        self.assertEqual(b["status"], "CONFIRMED")
        self.assertEqual(ApprovalRequest.objects.get(booking_id=b["id"]).status, "APPROVED")

    def test_two_reasons_to_wait_need_both_approvals(self):
        b = self.book(start=self.start, category="GOVT_DUTY", source="GOVT", requisition_ref="L/9")
        reqs = {a.approval_type.code: a.id for a in ApprovalRequest.objects.filter(booking_id=b["id"])}
        self.assertEqual(set(reqs), {"GOVT", "BLOCKED"})
        self.client_for("protocol").post(f"/api/approvals/{reqs['GOVT']}/decide/", {"decision": "approve"})
        self.assertEqual(Booking.objects.get(pk=b["id"]).status, "PENDING")
        self.ho.post(f"/api/approvals/{reqs['BLOCKED']}/decide/", {"decision": "reject", "note": "Dues not paid"})
        self.assertEqual(Booking.objects.get(pk=b["id"]).status, "REJECTED")

    def test_moving_a_booking_to_a_blocked_number_asks_too(self):
        r = self.fd.post("/api/bookings/", {**self.body(start=self.start), "guest": RAVI}, format="json")
        self.assertEqual(r.data["status"], "CONFIRMED")
        r = self.fd.patch(f"/api/bookings/{r.data['id']}/", {"guest": {"mobile": "9876500001"}}, format="json")
        self.assertEqual(r.data["status"], "PENDING")

    def test_changing_dates_keeps_working_with_part_of_the_guest_details(self):
        r = self.fd.post("/api/bookings/", {**self.body(start=self.start), "guest": RAVI}, format="json")
        r = self.fd.patch(f"/api/bookings/{r.data['id']}/", {"adults": 1, "guest": {"email": "ravi@example.com"}},
                          format="json")
        self.assertEqual((r.status_code, r.data["guest"]["email"], r.data["guest"]["mobile"]),
                         (200, "ravi@example.com", RAVI["mobile"]), r.content)

    def test_lookup_tells_the_desk(self):
        url = "/api/bookings/guest_lookup/?mobile="
        d = self.fd.get(url + "98765 00001").data
        self.assertEqual((d["guests"][0]["full_name"], d["guests"][0]["stays"]), ("Asha Rawat", 1))
        self.assertIn("Non-payment", d["blocked"])
        self.assertFalse(d["may_allow"])
        self.assertTrue(self.ho.get(url + "9876500001").data["may_allow"])
        self.assertEqual(self.fd.get(url + "98765").data["guests"], [])  # the whole number is needed
        self.assertEqual(self.client_for("accounts").get(url + "9876500001").status_code, 403)


class SmallTest(GuestTestCase):
    def test_mobile_key(self):
        self.assertEqual({mobile_key(x) for x in ("9876500001", "+91 98765-00001", "09876500001")}, {"9876500001"})
        self.assertEqual((mobile_key(""), mobile_key("12345")), ("", ""))

    def test_demo_data_loads_once(self):
        for days in (5, 15, 25):
            self.stay(days_ago=days)
            for n in range(4):
                self.stay({"full_name": f"Guest {n}", "mobile": f"98765001{n:02}"}, days_ago=days)
        call_command("seed_guests", "--if-empty", verbosity=0)
        blocked = Guest.objects.get(is_blocked=True)
        self.assertTrue(ApprovalRequest.objects.filter(booking__guest=blocked, status="PENDING").exists())
        n = GuestLog.objects.count()
        call_command("seed_guests", "--if-empty", verbosity=0)
        self.assertEqual(GuestLog.objects.count(), n)


def picture(size=(2400, 1200), kind="PNG", name="id.png"):
    out = BytesIO()
    exif = Image.Exif()
    exif[0x010F] = "SecretPhone"
    Image.new("RGB", size, "white").save(out, kind, exif=exif)
    return SimpleUploadedFile(name, out.getvalue())


class IdPhotoTest(GuestTestCase):
    def setUp(self):
        super().setUp()
        self.folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder, True)
        used = mock.patch.object(GuestIdPhoto._meta.get_field("image"), "storage", FileSystemStorage(self.folder))
        used.start()
        self.addCleanup(used.stop)
        self.g = self.stay().guest
        self.url = f"{URL}{self.g.id}/photos/"

    def files(self):
        return [f for _, _, fs in os.walk(self.folder) for f in fs]

    def add(self, client=None, code=201, f=None):
        r = (client or self.fd).post(self.url, {"file": f or picture()}, format="multipart")
        self.assertEqual(r.status_code, code, r.content)
        return r.data

    def test_add_see_and_remove(self):
        d = self.add(f=picture(kind="JPEG"))
        self.assertEqual(len(d["photos"]), 1)
        one = f"{self.url}{d['photos'][0]['id']}/"
        r = self.fd.get(one)
        self.assertEqual((r.status_code, r["Content-Type"]), (200, "image/jpeg"))
        data = b"".join(r.streaming_content)
        img = Image.open(BytesIO(data))
        self.assertEqual((img.format, img.size), ("JPEG", (1800, 900)))
        self.assertNotIn(b"SecretPhone", data)
        self.assertEqual(len(self.files()), 1)
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.fd.delete(one).data["photos"], [])
        self.assertEqual(self.files(), [])
        self.assertEqual([x["text"] for x in self.fd.get(f"{URL}{self.g.id}/").data["log"]], ["removed", "added"])

    def test_only_pictures_and_not_too_many(self):
        self.add(code=400, f=SimpleUploadedFile("id.jpg", b"<script>alert(1)</script>"))
        r = self.fd.post(self.url, {}, format="multipart")
        self.assertEqual(r.status_code, 400)
        self.add(code=400, f=picture((10, 10), "GIF"))
        for _ in range(4):
            self.add(f=picture((10, 10)))
        self.add(code=400)
        self.assertEqual(len(self.files()), 4)

    def test_only_those_who_edit_the_guest_see_the_photo(self):
        pid = self.add()["photos"][0]["id"]
        one = f"{self.url}{pid}/"
        self.assertEqual(self.client_for("clm.almora").get(one).status_code, 404)  # guest never stayed there
        self.assertEqual(self.client_for("hk.sukhatal").get(one).status_code, 403)
        self.assertEqual(APIClient().get(one).status_code, 401)
        look = self.client_for("fd.sukhatal")
        RolePermission.objects.filter(role__code="FD", module__code="GUESTS").update(access="VIEW")
        self.assertEqual(look.get(one).status_code, 403)
        self.assertEqual(look.get(f"{URL}{self.g.id}/").data["photos"], [])


class FormCTest(GuestTestCase):
    def setUp(self):
        super().setUp()
        self.b = self.book(start=self.today)
        self.g = Guest.objects.get(bookings=self.b["id"])

    def form(self, code=201, client=None, **kw):
        r = (client or self.fd).post("/api/form-c/", {"booking": self.b["id"], "full_name": "Anna Berg", **kw}, format="json")
        self.assertEqual(r.status_code, code, r.content)
        return r.data

    def check_in(self):
        r = self.fd.post(f"/api/bookings/{self.b['id']}/check_in/", {"id_proof_no": "P123"}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        return r.data

    def test_a_foreign_guest_checks_in_and_out_without_form_or_photo(self):
        self.g.nationality = Nationality.objects.get(code="OTHER")
        self.g.save()
        d = self.check_in()
        self.assertEqual((d["form_c"]["foreign"], d["form_c"]["forms"]), (True, []))
        self.assertIsNotNone(d["form_c"]["due"])
        r = self.fd.post(f"/api/bookings/{self.b['id']}/check_out/",
                         {"payment": {"amount": str(self.b["total_amount"]), "mode": self.mode["CASH"]}}, format="json")
        self.assertEqual(r.status_code, 200, r.content)

    def test_only_a_name_is_needed_and_dates_must_make_sense(self):
        f = self.form()
        self.form(400, full_name="")
        self.form(400, passport_issued="2024-01-01", passport_expires="2020-01-01")
        self.form(400, date_of_birth=str(self.today + timedelta(days=1)))
        r = self.fd.patch(f"/api/form-c/{f['id']}/", {"passport_no": "C01X", "booking": 999999}, format="json")
        self.assertEqual((r.status_code, r.data["passport_no"], r.data["booking"]), (200, "C01X", self.b["id"]))
        r = self.fd.get(f"/api/form-c/{f['id']}/pdf/")
        self.assertTrue(r.content.startswith(b"%PDF"))
        self.assertEqual(self.fd.delete(f"/api/form-c/{f['id']}/").status_code, 200)
        self.assertEqual(self.fd.get("/api/form-c/", {"booking": self.b["id"]}).data, [])

    def test_sent_forms_are_locked_and_the_departure_follows(self):
        f = self.form(passport_no="C01X")
        one = f"/api/form-c/{f['id']}/"
        self.assertEqual(self.fd.post(f"{one}sent/", {"what": "arrival"}, format="json").status_code, 400)  # not here yet
        self.check_in()
        Booking.objects.filter(pk=self.b["id"]).update(checked_in_at=timezone.now() - timedelta(hours=25))
        self.assertTrue(self.fd.get("/api/form-c/", {"booking": self.b["id"]}).data[0]["late"])
        r = self.fd.post(f"{one}sent/", {"what": "arrival", "frro_ref": "UK-77"}, format="json")
        self.assertEqual((r.data["frro_ref"], r.data["due"], r.data["late"]), ("UK-77", None, False))
        self.assertEqual(self.fd.patch(one, {"passport_no": "X"}, format="json").status_code, 400)
        self.assertEqual(self.fd.delete(one).status_code, 400)
        self.assertEqual(self.fd.post(f"{one}sent/", {"what": "departure"}, format="json").status_code, 400)
        Booking.objects.filter(pk=self.b["id"]).update(status="CHECKED_OUT", checked_out_at=timezone.now())
        self.assertIsNotNone(self.fd.get("/api/form-c/", {"booking": self.b["id"]}).data[0]["due"])
        r = self.fd.post(f"{one}sent/", {"what": "departure"}, format="json")
        self.assertIsNotNone(r.data["departure_sent_at"])
        self.assertIsNone(r.data["due"])
        self.fd.post(f"{one}sent/", {"what": "undo"}, format="json")
        self.assertEqual(self.fd.patch(one, {"passport_no": "X"}, format="json").status_code, 200)

    def test_the_next_form_starts_with_what_is_known(self):
        blank = lambda: self.fd.get("/api/form-c/blank/", {"booking": self.b["id"]}).data  # noqa: E731
        self.assertEqual(blank()["full_name"], self.g.full_name)
        self.form(full_name=self.g.full_name, passport_no="C01X", next_destination="Agra")
        self.assertEqual(blank(), {})  # one for the lead guest is there; the next is for someone else
        old = self.b
        self.b = self.book(start=self.start)
        self.assertEqual(Guest.objects.get(bookings=self.b["id"]), Guest.objects.get(bookings=old["id"]))
        self.assertEqual(blank()["passport_no"], "C01X")
        self.assertNotIn("next_destination", blank())

    def test_seen_only_in_scope_and_by_those_who_edit_guests(self):
        f = self.form()
        far = self.client_for("clm.almora")
        self.assertEqual(far.get(f"/api/form-c/{f['id']}/pdf/").status_code, 404)
        self.form(404, client=far)
        self.assertEqual(self.client_for("hk.sukhatal").get("/api/form-c/", {"booking": self.b["id"]}).status_code, 403)
        RolePermission.objects.filter(role__code="FD", module__code="GUESTS").update(access="VIEW")
        fd = self.client_for("fd.sukhatal")
        self.assertEqual(fd.get("/api/form-c/", {"booking": self.b["id"]}).status_code, 403)
        self.assertIsNone(fd.get(f"/api/bookings/{self.b['id']}/").data["form_c"])


class VipBySpendTest(GuestTestCase):
    def test_guest_who_spent_enough_is_vip_at_the_desk(self):
        self.stay(amount=39999)
        body = {"mobile": ASHA["mobile"]}
        look = lambda: self.fd.get("/api/bookings/guest_lookup/", body).data["guests"][0]["is_vip"]  # noqa: E731
        self.assertFalse(look())
        b = self.stay(amount=1)
        self.assertTrue(look())
        self.assertTrue(self.fd.get(f"/api/bookings/{b.id}/").data["guest"]["is_vip"])
        d = self.fd.get(f"{URL}{b.guest_id}/").data
        self.assertEqual((d["is_vip"], d["vip_by_spend"]), (False, True))
