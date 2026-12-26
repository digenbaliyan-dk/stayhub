"""
Checks for front desk billing: folio, GST, invoices, deposits, refunds, department credit, gateway
orders and the daily cash report.   Run with:  python manage.py test apps.billing
"""

from datetime import timedelta
from decimal import Decimal

from apps.bookings.models import ApprovalRequest, Payment
from apps.bookings.tests import BookingTestCase
from apps.finance.models import ChargeHead, PaymentMode
from apps.guests.models import Account

from .models import Invoice
from .pdf import rupees_in_words


class BillingTestCase(BookingTestCase):
    def setUp(self):
        super().setUp()
        self.mode = {m.code: m.id for m in PaymentMode.objects.all()}
        self.head = {h.code: h.id for h in ChargeHead.objects.all()}

    def in_house(self, nights=2, **kw):
        """A guest checked in today."""
        b = self.book(start=self.today, nights=nights, **kw)
        r = self.fd.post(f"/api/bookings/{b['id']}/check_in/", {"id_proof_no": "1234"}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        return b

    def folio(self, bid, client=None):
        r = (client or self.fd).get(f"/api/folios/{bid}/")
        self.assertEqual(r.status_code, 200, r.content)
        return r.data

    def post(self, bid, what, body, client=None, code=None):
        r = (client or self.fd).post(f"/api/folios/{bid}/{what}/", body, format="json")
        if code:
            self.assertEqual(r.status_code, code, r.content)
        return r


class FolioTest(BillingTestCase):
    def test_check_in_posts_room_nights_that_match_the_booking(self):
        b = self.in_house(nights=3)
        f = self.folio(b["id"])
        rooms = [c for c in f["charges"] if c["source"] == "STAY"]
        self.assertEqual(len(rooms), 3)  # one per night
        self.assertEqual(f["totals"]["bill_total"], b["total_amount"])
        self.assertGreater(f["totals"]["cgst"], 0)
        self.assertEqual(f["totals"]["cgst"], f["totals"]["sgst"])
        self.assertIn("add_charge", f["actions"])

    def test_extra_charges_carry_their_own_gst_and_can_be_removed(self):
        b = self.in_house()
        f = self.post(b["id"], "charges", {"charge_head": self.head["FOOD"], "description": "Dinner", "quantity": 2,
                                           "rate": "400"}, code=201).data
        food = next(c for c in f["charges"] if c["description"] == "Dinner")
        self.assertEqual(food["amount"], Decimal("800.00"))
        self.assertEqual(food["tax_amount"], Decimal("40.00"))  # food 5%
        f = self.post(b["id"], "charges", {"charge_head": self.head["LAUNDRY"], "rate": "100"}, code=201).data
        laundry = next(c for c in f["charges"] if c["charge_head"] == self.head["LAUNDRY"])
        self.assertEqual(laundry["tax_amount"], Decimal("18.00"))  # other services 18%
        self.assertEqual(f["totals"]["bill_total"], b["total_amount"] + Decimal("958.00"))
        # Room nights are posted by StayHub, not by hand.
        self.post(b["id"], "charges", {"charge_head": self.head["ROOM"], "rate": "1"}, code=400)
        # Removing a charge needs a reason; desk staff may not remove room nights.
        self.post(b["id"], "void", {"charge": food["id"]}, code=400)
        f = self.post(b["id"], "void", {"charge": food["id"], "reason": "Posted twice"}, code=200).data
        self.assertEqual(f["totals"]["bill_total"], b["total_amount"] + Decimal("118.00"))
        room = next(c for c in f["charges"] if c["source"] == "STAY")
        self.post(b["id"], "void", {"charge": room["id"], "reason": "x"}, code=403)

    def test_check_out_makes_a_numbered_gst_invoice(self):
        b = self.in_house()
        r = self.fd.post(f"/api/bookings/{b['id']}/check_out/", {}, format="json")
        self.assertEqual(r.status_code, 400)  # balance not paid
        r = self.fd.post(f"/api/bookings/{b['id']}/check_out/",
                         {"payment": {"amount": str(b["total_amount"]), "mode": self.mode["CASH"]}}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        f = self.folio(b["id"])
        self.assertEqual(f["balance"], 0)
        self.assertTrue(f["invoice_no"].startswith("INV/SUKHAT/"))
        self.assertLessEqual(len(f["invoice_no"]), 16)  # GST rule 46
        self.assertTrue(f["payments"][0]["receipt_no"].startswith("RCP/SUKHAT/"))
        inv = Invoice.objects.get(number=f["invoice_no"])
        self.assertEqual(inv.total_amount, b["total_amount"])
        self.assertEqual(inv.lines.count(), 2)
        self.assertEqual(inv.taxable_amount + inv.cgst_amount + inv.sgst_amount, inv.total_amount)
        pdf = self.fd.get(f"/api/invoices/{inv.id}/pdf/")
        self.assertEqual(pdf.status_code, 200)
        self.assertTrue(pdf.content.startswith(b"%PDF"))
        rcp = self.fd.get(f"/api/payments/{f['payments'][0]['id']}/receipt/")
        self.assertTrue(rcp.content.startswith(b"%PDF"))
        # No more charges once the guest has left.
        self.post(b["id"], "charges", {"charge_head": self.head["FOOD"], "rate": "10"}, code=400)

    def test_deposit_pays_the_bill_and_the_rest_goes_back(self):
        b = self.in_house()
        total = b["total_amount"]
        self.post(b["id"], "pay", {"kind": "DEPOSIT", "amount": str(total + 1000), "mode": self.mode["CASH"]},
                  code=201)
        f = self.folio(b["id"])
        self.assertEqual(f["deposit_held"], total + 1000)
        self.assertEqual(f["balance"], total)  # a deposit is not a payment
        r = self.fd.post(f"/api/bookings/{b['id']}/check_out/", {}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        f = self.folio(b["id"])
        self.assertEqual((f["balance"], f["deposit_held"]), (0, 0))
        kinds = sorted((p["kind"], p["adjustment"]) for p in f["payments"])
        self.assertEqual(kinds, [("DEPOSIT", False), ("DEP_RET", False), ("DEP_RET", True), ("PAYMENT", True)])
        # Cash report: deposit in, 1000 back; the move onto the bill is not counted twice.
        cash = self.fd.get(f"/api/cash-report/?property={self.prop.id}").data
        self.assertEqual(cash["cash_in_hand"], total)
        self.assertEqual(cash["invoices"]["count"], 1)

    def test_refund_of_over_payment_needs_approval_above_the_limit(self):
        b = self.in_house()
        self.post(b["id"], "pay", {"amount": str(b["total_amount"] + 500), "mode": self.mode["CASH"]}, code=201)
        f = self.folio(b["id"])
        self.assertEqual(f["balance"], -500)
        self.assertIn("refund", f["actions"])
        self.post(b["id"], "refund", {"amount": "600", "mode": self.mode["CASH"], "reason": "Paid too much"},
                  code=400)  # more than was over-paid
        # Front desk has no refund limit: it waits for the manager.
        f = self.post(b["id"], "refund", {"amount": "500", "mode": self.mode["CASH"], "reason": "Paid too much"},
                      code=200).data
        self.assertTrue(f["refund_pending"])
        req = ApprovalRequest.objects.get(booking_id=b["id"], approval_type__code="REFUND")
        r = self.client_for("pm.sukhatal").post(f"/api/approvals/{req.id}/decide/", {"decision": "approve"})
        self.assertEqual(r.status_code, 200, r.content)
        f = self.folio(b["id"])
        self.assertEqual(f["balance"], 0)
        self.assertTrue(any(p["kind"] == "REFUND" and p["receipt_no"].startswith("RFV/") for p in f["payments"]))

    def test_desk_cannot_record_bill_to_or_online_by_hand(self):
        b = self.in_house()
        self.post(b["id"], "pay", {"amount": "10", "mode": self.mode["BILLTO"]}, code=400)
        self.post(b["id"], "pay", {"amount": "10", "mode": self.mode["ONLINE"], "reference": "x"}, code=400)
        self.post(b["id"], "pay", {"amount": "10", "mode": self.mode["UPI"]}, code=400)  # UPI needs a reference

    def test_online_payment_through_the_central_gateway(self):
        b = self.in_house()
        r = self.post(b["id"], "gateway", {"amount": "1000"}, code=201).data
        order = r["started_order"]
        self.assertEqual(order["gateway_name"], "Central gateway (head office)")
        self.assertEqual(r["balance"], b["total_amount"])  # nothing paid until the gateway says so
        r = self.fd.post(f"/api/gateway-orders/{order['id']}/finish/", {"paid": True}, format="json")
        self.assertEqual(r.status_code, 400)  # needs the transaction id
        r = self.fd.post(f"/api/gateway-orders/{order['id']}/finish/", {"paid": True, "gateway_txn": "pay_ABC"},
                         format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.data["balance"], b["total_amount"] - 1000)
        self.assertEqual(Payment.objects.get(reference="pay_ABC").mode.code, "ONLINE")

    def test_scope_and_roles(self):
        b = self.in_house()
        self.assertEqual(self.client_for("clm.almora").get(f"/api/folios/{b['id']}/").status_code, 404)
        self.assertEqual(self.client_for("clm.nainital").get(f"/api/folios/{b['id']}/").status_code, 200)
        # Accounts may look but not take money at the desk.
        acc = self.client_for("accounts")
        self.assertEqual(acc.get(f"/api/folios/{b['id']}/").status_code, 200)
        self.post(b["id"], "pay", {"amount": "10", "mode": self.mode["CASH"]}, client=acc, code=403)
        # Housekeeping has no billing access.
        self.assertEqual(self.client_for("hk.sukhatal").get("/api/folios/").status_code, 403)


class CreditTest(BillingTestCase):
    def test_department_bill_outstanding_and_settlement(self):
        acc = Account.objects.filter(is_active=True).first()
        acc.gstin, acc.payment_terms_days = "05AAAGT1234F1Z5", 45
        acc.save()
        b = self.in_house(account=acc.id)
        r = self.fd.post(f"/api/bookings/{b['id']}/check_out/", {}, format="json")
        self.assertEqual(r.status_code, 200, r.content)  # unpaid is billed to the department
        inv = Invoice.objects.get(booking_id=b["id"])
        self.assertEqual((inv.bill_to, inv.buyer_name, inv.buyer_gstin), ("account", acc.name, acc.gstin))
        self.assertEqual(inv.due_date, self.today + timedelta(days=45))
        accounts = self.client_for("accounts")
        out = accounts.get("/api/credit/").data
        row = next(a for a in out["accounts"] if a["account"] == acc.id)
        self.assertEqual(row["due"], inv.total_amount)
        self.assertEqual(row["0-30"], inv.total_amount)
        # Front desk may not record department payments.
        body = {"account": acc.id, "amount": str(inv.total_amount), "mode": self.mode["CHEQUE"], "reference": "CHQ 1"}
        self.assertEqual(self.fd.post("/api/credit/settle/", body, format="json").status_code, 403)
        r = accounts.post("/api/credit/settle/", {**body, "amount": str(inv.total_amount + 1)}, format="json")
        self.assertEqual(r.status_code, 400)  # more than is due
        r = accounts.post("/api/credit/settle/", body, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.data["outstanding"], 0)
        self.assertFalse(any(a["account"] == acc.id for a in accounts.get("/api/credit/").data["accounts"]))

    def test_credit_limit_stops_check_out(self):
        acc = Account.objects.filter(is_active=True).first()
        b = self.in_house(account=acc.id)
        acc.credit_limit = Decimal("100")  # lowered during the stay; a booking above it would not get this far
        acc.save()
        r = self.fd.post(f"/api/bookings/{b['id']}/check_out/", {}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("credit limit", str(r.data))

    def test_cancel_invoice_with_credit_note_then_reissue(self):
        b = self.in_house()
        self.fd.post(f"/api/bookings/{b['id']}/check_out/",
                     {"payment": {"amount": str(b["total_amount"]), "mode": self.mode["CASH"]}}, format="json")
        inv = Invoice.objects.get(booking_id=b["id"])
        self.assertEqual(self.fd.post(f"/api/invoices/{inv.id}/cancel/", {"reason": "x"}).status_code, 403)
        accounts = self.client_for("accounts")
        self.assertEqual(accounts.post(f"/api/invoices/{inv.id}/cancel/", {}).status_code, 400)  # needs a reason
        r = accounts.post(f"/api/invoices/{inv.id}/cancel/", {"reason": "Wrong GSTIN"}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertTrue(r.data["number"].startswith("CRN/SUKHAT/"))
        inv.refresh_from_db()
        self.assertEqual(inv.status, "CANCELLED")
        f = self.folio(b["id"])
        self.assertIn("invoice", f["actions"])
        f = self.post(b["id"], "invoice", {}, code=201).data
        self.assertTrue(f["invoice_no"].endswith("00002"))
        self.assertEqual(f["balance"], 0)


class WordsTest(BillingTestCase):
    def test_rupees_in_words(self):
        self.assertEqual(rupees_in_words(Decimal("1234567.50")),
                         "Rupees Twelve Lakh Thirty Four Thousand Five Hundred Sixty Seven and Fifty Paise Only")
        self.assertEqual(rupees_in_words(Decimal("105")), "Rupees One Hundred Five Only")
        self.assertEqual(rupees_in_words(Decimal("20000000")), "Rupees Two Crore Only")
