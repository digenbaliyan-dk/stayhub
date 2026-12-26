"""
Checks for corporate and govt: accounts, credit limits, official bookings, letters asking for rooms,
statement of account.   Run with:  python manage.py test apps.corporate
"""

from datetime import timedelta
from decimal import Decimal

from apps.billing import credit as C
from apps.billing.models import Invoice
from apps.billing.tests import BillingTestCase
from apps.bookings.models import ApprovalRequest, Booking
from apps.guests.models import Account, AccountType, GovtGrade
from apps.org.models import Property

from .models import Requisition

NAMES = [{"name": "Renu Joshi", "designation": "Range Officer"}, {"name": "Prakash Arya"}]


class CorporateTestCase(BillingTestCase):
    def setUp(self):
        super().setUp()
        self.ho, self.protocol = self.client_for("ho.admin"), self.client_for("protocol")
        self.company = Account.objects.create(code="T-CO", name="Test Company", credit_limit=0,
                                              type=AccountType.objects.get(code="CORP"))
        self.start = self.today + timedelta(days=10)

    def limit(self, amount):
        Account.objects.filter(pk=self.company.pk).update(credit_limit=amount)

    def official(self, **kw):
        return self.book(**{"start": self.start, "source": "GOVT", "account": self.company.id, **kw})

    def letter(self, client=None, code=201, **kw):
        cat = kw.pop("cat", None) or self.cat(self.start)
        body = {"account": self.company.id, "letter_no": "TC/1", "letter_date": str(self.today),
                "property": self.prop.id, "check_in": str(self.start), "check_out": str(self.start + timedelta(days=2)),
                "guest_category": self.code["guest_categories"]["PUBLIC"], "adults": 3, "purpose": "Training",
                "leader_name": "Mohan Bisht", "leader_mobile": "9412000101", "members": NAMES,
                "rooms": [{"room_category": cat["room_category"], "quantity": 2}], **kw}
        r = (client or self.protocol).post("/api/corporate/requisitions/", body, format="json")
        self.assertEqual(r.status_code, code, r.content)
        return r.data

    def act(self, req, what, body=None, client=None, code=200):
        r = (client or self.protocol).post(f"/api/corporate/requisitions/{req['id']}/{what}/", body or {},
                                           format="json")
        self.assertEqual(r.status_code, code, r.content)
        return r.data


class AccountTest(CorporateTestCase):
    url = "/api/corporate/accounts/"

    def test_head_office_adds_an_account_with_contacts(self):
        body = {"name": "Jal Nigam", "type": AccountType.objects.get(code="GOVT").id, "gstin": "05aaagp0123a1z5",
                "credit_limit": "50000", "contacts": [{"name": "R. Pant", "mobile": "9412000101"}]}
        r = self.ho.post(self.url, body, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.data["gstin"], "05AAAGP0123A1Z5")
        self.assertTrue(r.data["code"].startswith("AC"))
        self.assertEqual(r.data["contacts"][0]["name"], "R. Pant")
        self.assertEqual(self.ho.post(self.url, body, format="json").status_code, 400)  # same name
        self.assertEqual(self.ho.post(self.url, {**body, "name": "Other", "gstin": "123"},
                                      format="json").status_code, 400)
        # The guest house manager may look, the front desk may not.
        pm = self.client_for("pm.sukhatal")
        self.assertEqual(pm.get(self.url).status_code, 200)
        self.assertEqual(pm.patch(f"{self.url}{r.data['id']}/", {"credit_limit": 1}).status_code, 403)
        self.assertEqual(self.fd.get(self.url).status_code, 403)

    def test_only_super_admin_gives_a_govt_grade(self):
        grade = GovtGrade.objects.first().id
        url = f"{self.url}{self.company.id}/"
        self.assertEqual(self.ho.patch(url, {"govt_grade": grade}, format="json").status_code, 403)
        self.assertEqual(self.client_for("state.reservations").patch(url, {"govt_grade": grade},
                                                                     format="json").status_code, 403)
        self.assertEqual(self.client_for("superadmin").patch(url, {"govt_grade": grade},
                                                             format="json").status_code, 200)

    def test_statement_ends_at_what_is_owed(self):
        b = self.in_house(account=self.company.id)
        self.fd.post(f"/api/bookings/{b['id']}/payments/", {"amount": "500", "mode": self.mode["CASH"]}, format="json")
        self.assertEqual(self.fd.post(f"/api/bookings/{b['id']}/check_out/", {}, format="json").status_code, 200)
        inv = Invoice.objects.get(booking=b["id"])
        r = self.ho.get(f"{self.url}{self.company.id}/statement/").data
        self.assertEqual((r["billed"], r["received"], r["closing"]),
                         (inv.total_amount, Decimal(500), inv.total_amount - 500))
        row = next(a for a in self.ho.get(f"{self.url}?search=Test Company").data["results"])
        self.assertEqual(row["due"], inv.total_amount - 500)
        # From tomorrow on, the same amount is the opening balance.
        later = self.today + timedelta(days=1)
        r = self.ho.get(f"{self.url}{self.company.id}/statement/?date_from={later}&date_to={later}").data
        self.assertEqual((r["opening"], r["billed"]), (inv.total_amount - 500, 0))
        # A cluster that has none of the bills sees none of the money.
        other = self.client_for("clm.almora").get(f"{self.url}{self.company.id}/statement/").data
        self.assertEqual(other["closing"], 0)
        for kind, start in (("pdf", b"%PDF"), ("xlsx", b"PK")):
            f = self.ho.get(f"{self.url}{self.company.id}/statement/?file={kind}")
            self.assertTrue(f.content.startswith(start))
        # A cancelled bill and its credit note cancel out.
        self.client_for("accounts").post(f"/api/invoices/{inv.id}/cancel/", {"reason": "Wrong name"}, format="json")
        self.assertEqual(self.ho.get(f"{self.url}{self.company.id}/statement/").data["closing"], 0)


class CreditTest(CorporateTestCase):
    def test_booking_above_the_limit_waits_for_head_office(self):
        self.limit(1000)
        b = self.official()
        self.assertEqual(b["status"], "PENDING")
        req = ApprovalRequest.objects.get(booking=b["id"])
        self.assertEqual((req.approval_type.code, req.amount), ("CREDIT", b["total_amount"]))
        url = f"/api/approvals/{req.id}/decide/"
        self.assertEqual(self.protocol.post(url, {"decision": "approve"}, format="json").status_code, 403)
        self.assertEqual(self.ho.post(url, {"decision": "approve"}, format="json").status_code, 200)
        self.assertEqual(Booking.objects.get(pk=b["id"]).status, "CONFIRMED")

    def test_stays_not_billed_yet_use_the_credit(self):
        first = self.official()
        self.limit(first["total_amount"] + 100)
        self.assertEqual(C.position(Account.objects.get(pk=self.company.pk), Decimal(0))["booked"],
                         first["total_amount"])
        second = self.official(start=self.start + timedelta(days=5))
        self.assertEqual(second["status"], "PENDING")
        # Paid at the guest house: no credit is used.
        third = self.official(start=self.start + timedelta(days=9), pay_at_desk=True)
        self.assertEqual(third["status"], "CONFIRMED")

    def test_changing_the_stay_checks_the_limit_again(self):
        b = self.official(nights=1)
        self.limit(b["total_amount"] + 1)
        url = f"/api/bookings/{b['id']}/"
        longer = self.fd.patch(url, {"check_out": str(self.start + timedelta(days=3))}, format="json")
        self.assertEqual(longer.data["status"], "PENDING")
        back = self.fd.patch(url, {"check_out": str(self.start + timedelta(days=1))}, format="json")
        self.assertEqual(back.data["status"], "CONFIRMED")
        self.assertFalse(ApprovalRequest.objects.filter(booking=b["id"], status="PENDING").exists())

    def test_head_office_goes_above_the_limit_on_record_and_check_out_honours_it(self):
        self.limit(1000)
        b = self.official(client=self.ho, start=self.today)
        self.assertEqual(b["status"], "CONFIRMED")
        self.assertEqual(ApprovalRequest.objects.get(booking=b["id"]).status, "APPROVED")
        self.fd.post(f"/api/bookings/{b['id']}/check_in/", {"id_proof_no": "1234"}, format="json")
        self.post(b["id"], "charges", {"charge_head": self.head["FOOD"], "quantity": 1, "rate": "400"}, code=201)
        out = f"/api/bookings/{b['id']}/check_out/"
        r = self.fd.post(out, {}, format="json")
        self.assertIn("Collect at least Rs 420.00", str(r.data))  # only the booked amount was approved
        pay = {"payment": {"amount": "420", "mode": self.mode["CASH"]}}
        self.assertEqual(self.fd.post(out, pay, format="json").status_code, 200)

    def test_pay_at_desk_must_be_paid_and_is_billed_in_the_companys_name(self):
        b = self.in_house(account=self.company.id, pay_at_desk=True)
        out = f"/api/bookings/{b['id']}/check_out/"
        self.assertEqual(self.fd.post(out, {}, format="json").status_code, 400)
        pay = {"payment": {"amount": str(b["total_amount"]), "mode": self.mode["CASH"]}}
        self.assertEqual(self.fd.post(out, pay, format="json").status_code, 200)
        self.assertEqual(Invoice.objects.get(booking=b["id"]).buyer_name, "Test Company")

    def test_agreed_discount_needs_no_approval(self):
        Account.objects.filter(pk=self.company.pk).update(discount_percent=10)
        b = self.official()
        self.assertEqual((b["status"], b["discount_percent"]), ("CONFIRMED", 10))
        self.assertEqual(b["discount_amount"], b["room_amount"] / 10)
        # Not on top of the govt rate.
        g = self.official(client=self.protocol, category="GOVT_DUTY", requisition_ref="X/1")
        self.assertEqual(g["discount_percent"], 0)

    def test_group_names_and_grade_limit_per_officer(self):
        grade = GovtGrade.objects.filter(max_rooms=1, allowed_room_categories__isnull=False).first()
        cat = self.cat(self.start)
        grade.allowed_room_categories.add(cat["room_category"])
        Account.objects.filter(pk=self.company.pk).update(govt_grade=grade)
        body = self.body(start=self.start, cat=cat, qty=3, category="GOVT_DUTY", source="GOVT", requisition_ref="X/2",
                         account=self.company.id, adults=3)
        r = self.protocol.post("/api/bookings/", body, format="json")
        self.assertIn("for each officer", str(r.data))
        r = self.protocol.post("/api/bookings/", {**body, "members": NAMES}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual([m["name"] for m in r.data["members"]], ["Renu Joshi", "Prakash Arya"])
        self.assertTrue(self.protocol.get(f"/api/bookings/{r.data['id']}/letter/").content.startswith(b"%PDF"))
        url = f"/api/bookings/{r.data['id']}/members/"
        self.assertEqual(self.fd.post(url, {"members": NAMES[:1]}, format="json").data["members"][0]["name"],
                         "Renu Joshi")
        self.assertEqual(self.fd.post(url, {"members": NAMES * 2}, format="json").status_code, 400)


class RequisitionTest(CorporateTestCase):
    def test_letter_becomes_a_booking_with_an_allotment_letter(self):
        r = self.letter()
        self.assertTrue(r["waiting"])
        self.letter(code=400)  # the same letter twice
        b = self.act(r, "allot", code=201)
        self.assertEqual((b["status"], b["account"], b["requisition_ref"], len(b["members"]), len(b["lines"])),
                         ("CONFIRMED", self.company.id, "TC/1", 2, 2))
        self.act(r, "allot", code=400)  # already answered
        self.act(r, "refuse", {"note": "x"}, code=400)
        self.assertTrue(self.protocol.get(f"/api/bookings/{b['id']}/letter/").content.startswith(b"%PDF"))

    def test_allot_at_another_guest_house(self):
        r = self.letter()
        other = Property.objects.get(short_name="Almora")
        free = self.ho.get(f"/api/bookings/availability/?property={other.id}&check_in={self.start}"
                           f"&check_out={self.start + timedelta(days=2)}").data["room_types"]
        cat = next(t for t in free if t["free"] > 1 and not t["sold_per_bed"])
        b = self.act(r, "allot", {"property": other.id,
                                  "rooms": [{"room_category": cat["room_category"], "quantity": 2}]}, code=201)
        self.assertEqual(b["property"], other.id)
        # Sukhatal's manager sees the answer to the letter but cannot open the Almora booking.
        pm = self.client_for("pm.sukhatal").get(f"/api/corporate/requisitions/{r['id']}/").data
        self.assertEqual((pm["booking"], pm["booking_property_name"], pm["actions"]), (None, "Almora", []))

    def test_cancelled_booking_puts_the_letter_back_in_the_list(self):
        r = self.letter()
        b = self.act(r, "allot", code=201)
        reason = {"reason": self.code["cancellation_reasons"]["DUP"]}
        self.assertEqual(self.protocol.post(f"/api/bookings/{b['id']}/cancel/", reason, format="json").status_code, 200)
        rows = self.protocol.get("/api/corporate/requisitions/?view=waiting").data["results"]
        self.assertEqual([x["id"] for x in rows], [r["id"]])
        again = self.act(r, "allot", code=201)
        self.assertNotEqual(again["id"], b["id"])
        self.assertEqual(Requisition.objects.get(pk=r["id"]).booking_id, again["id"])

    def test_refuse_needs_a_reason_and_makes_a_regret_letter(self):
        r = self.letter()
        url = f"/api/corporate/requisitions/{r['id']}/regret/"
        self.assertEqual(self.protocol.get(url).status_code, 400)
        self.act(r, "refuse", code=400)
        self.assertEqual(self.act(r, "refuse", {"note": "All rooms are booked."})["status"], "REFUSED")
        self.assertTrue(self.protocol.get(url).content.startswith(b"%PDF"))

    def test_who_may_do_what(self):
        self.letter(client=self.client_for("pm.sukhatal"), code=403)  # view only
        self.letter(client=self.fd, code=403)
        accounts = self.client_for("accounts")
        r = self.letter(client=accounts)  # may enter letters, may not book rooms
        self.assertNotIn("allot", r["actions"])
        self.act(r, "allot", client=accounts, code=403)
        self.assertEqual(self.client_for("clm.almora").get(f"/api/corporate/requisitions/{r['id']}/").status_code, 404)
        s = self.protocol.get("/api/corporate/accounts/summary/").data
        self.assertEqual(s["requests_waiting"], 1)
