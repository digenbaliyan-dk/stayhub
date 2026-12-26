"""
Checks for reports and accounting exports: figures against known bookings, balanced entries, the
Tally and state files, the GST sheets, repeat exports, and who may do what.
Run with:  python manage.py test apps.reports
"""

import csv
from datetime import timedelta
from decimal import Decimal
from io import BytesIO, StringIO
from xml.etree import ElementTree

from openpyxl import load_workbook

from apps.billing.models import Invoice, InvoiceLine
from apps.billing.tests import BillingTestCase
from apps.bookings.models import Booking, Guest, Payment
from apps.finance.models import LedgerMapping
from apps.guests.models import Account
from apps.org.models import Property
from apps.restaurant.models import DiningTable, MenuItem

from . import ledger as L
from .catalogue import REPORTS
from .models import AccountingExport
from .scope import read_scope

D = Decimal


class ReportsTestCase(BillingTestCase):
    def setUp(self):
        super().setUp()
        self.acc = self.client_for("accounts")
        self.pm = self.client_for("pm.sukhatal")
        self.period = {"date_from": str(self.today), "date_to": str(self.today)}

    def get(self, url, client=None, code=200, **q):
        r = (client or self.acc).get(url, {**self.period, **q})
        self.assertEqual(r.status_code, code, getattr(r, "data", r))
        return r

    def report(self, key, client=None, **q):
        d = self.get(f"/api/reports/{key}/", client, **q).data
        return [dict(zip([c["name"] for c in d["columns"]], row)) for row in d["rows"]], d

    def stay(self, account=None, pay="CASH", **kw):
        """A guest who checked in today, had laundry, and left with an invoice."""
        b = self.in_house(**kw)
        if account:
            Booking.objects.filter(pk=b["id"]).update(account=account)
        self.post(b["id"], "charges", {"charge_head": self.head["LAUNDRY"], "rate": "100"}, code=201)
        if pay:
            due = self.folio(b["id"])["totals"]["bill_total"]
            self.post(b["id"], "pay", {"amount": str(due), "mode": self.mode[pay], "reference": "UTR1"}, code=201)
        return b, self.invoice(b)

    def invoice(self, b):
        from apps.billing.services import issue_invoice

        return issue_invoice(Booking.objects.get(pk=b["id"]), None)

    def vouchers(self):
        s = read_scope(self.period, self.user("accounts"), closed=True)
        led = L.Ledgers()
        vs = L.vouchers(s, led)
        for v in vs:
            self.assertTrue(v.balanced, v)
        return vs, {x.name: d - c for x, d, c, _ in L.balances(vs)}, L.checks(s, led, vs)

    def user(self, name):
        from apps.users.models import User

        return User.objects.get(username=name)

    def export(self, what="tally", client=None, code=200, **kw):
        r = (client or self.acc).post("/api/accounting/export/", {"what": what, **self.period, **kw}, format="json")
        self.assertEqual(r.status_code, code, getattr(r, "data", r))
        return r

    def restaurant_bill(self):
        rs = self.client_for("rs.sukhatal")
        item = MenuItem.objects.filter(property=None).first()
        table = DiningTable.objects.filter(property=self.prop).first()
        r = rs.post("/api/restaurant/orders/", {"property": self.prop.id, "kind": "TABLE", "table": table.id,
                                                "items": [{"item": item.id, "quantity": 2}]}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        from apps.finance.models import PaymentMode
        from apps.restaurant import services as RS
        from apps.restaurant.models import Order

        o = Order.objects.get(pk=r.data["id"])
        return RS.pay_order(o, [{"amount": RS.order_total(o)["total"], "mode": PaymentMode.objects.get(code="UPI")}],
                            self.user("rs.sukhatal"))


class FiguresTest(ReportsTestCase):
    def test_occupancy_adr_and_revpar(self):
        b = self.book(start=self.today, nights=2, qty=2)
        rate = D(b["lines"][0]["net_rate"])
        d = self.get("/api/reports/mis/", self.pm, date_to=str(self.today + timedelta(days=2))).data
        k = d["kpis"]
        self.assertEqual((k["nights"], k["room_revenue"]), (4, 4 * rate))  # 2 rooms x 2 nights; the third night is empty
        self.assertEqual(k["adr"], rate)
        self.assertEqual(k["revpar"], (4 * rate / k["available"]).quantize(D("0.01")))
        self.assertEqual(k["occupancy"], round(100 * 4 / k["available"], 1))
        self.assertEqual([r[2] for r in d["daily"]["rows"]], [2, 2, 0])
        self.assertIsNone(d["guest_houses"])  # one guest house has nothing to compare

    def test_cancelled_bookings_do_not_count_and_days_outside_are_left_out(self):
        b = self.book(start=self.today, nights=3)
        gone = self.book(start=self.today)
        Booking.objects.filter(pk=gone["id"]).update(status="CANCELLED")
        k = self.get("/api/reports/mis/", self.pm).data["kpis"]
        self.assertEqual((k["nights"], k["room_revenue"]), (1, D(b["lines"][0]["net_rate"])))

    def test_every_view_of_the_same_period_adds_up_to_the_same_revenue(self):
        self.book(start=self.today, source="AGODA", ota_ref="AG1")
        self.stay()
        self.restaurant_bill()
        want = self.get("/api/reports/mis/").data["kpis"]
        for key in ("guest-houses", "clusters", "daily", "sites"):
            rows, d = self.report(key)
            self.assertEqual(sum(r["Room revenue"] for r in rows), want["room_revenue"], key)
        self.assertGreater(want["commission"], 0)
        self.assertGreater(want["other_revenue"], 100)
        rows, _ = self.report("revenue")
        self.assertEqual(sum(r["Revenue"] for r in rows), want["room_revenue"] + want["other_revenue"])

    def test_all_reports_open_and_download(self):
        self.stay()
        Guest.objects.update(full_name="=1+1")
        for key in REPORTS:
            self.report(key)
            x = self.get(f"/api/reports/{key}/file/", **{"as": "xlsx"})
            ws = load_workbook(BytesIO(x.content)).active
            for row in ws.iter_rows():
                self.assertFalse([c for c in row if c.data_type == "f"], key)  # no name becomes a formula
            p = self.get(f"/api/reports/{key}/file/", **{"as": "pdf"})
            self.assertTrue(p.content.startswith(b"%PDF"), key)
        self.assertTrue(self.get("/api/reports/mis/file/").content.startswith(b"%PDF"))

    def test_only_own_guest_houses(self):
        self.book(start=self.today)
        self.assertEqual(self.report("bookings", self.pm)[1]["count"], 1)
        other = self.client_for("clm.almora")
        self.assertEqual(self.report("bookings", other)[1]["count"], 0)
        self.get("/api/reports/bookings/", other, code=400, property=self.prop.id)
        self.get("/api/reports/bookings/", self.fd, code=403)

    def test_periods_are_checked(self):
        self.get("/api/reports/daily/", code=400, date_from=str(self.today + timedelta(days=1)))
        self.get("/api/reports/daily/", code=400, date_from=str(self.today - timedelta(days=500)))
        self.get("/api/reports/nothing/", code=404)


class EntriesTest(ReportsTestCase):
    def test_a_paid_stay_leaves_nothing_in_the_guest_ledger(self):
        _, inv = self.stay()
        vs, bal, _ = self.vouchers()
        self.assertEqual(sorted(v.type for v in vs), ["Receipt", "Sales"])
        self.assertEqual(bal["Guest Accounts"], 0)
        self.assertEqual(bal["Cash Account - Sukhatal"], inv.total_amount)
        self.assertEqual(bal["Laundry Income"], -100)
        self.assertEqual(bal["Room Income"], -(inv.taxable_amount - 100))
        self.assertEqual((bal["Output CGST"], bal["Output SGST"]), (-inv.cgst_amount, -inv.sgst_amount))

    def test_a_cancelled_invoice_is_reversed_by_its_credit_note(self):
        b, inv = self.stay(pay=None)
        r = self.acc.post(f"/api/invoices/{inv.id}/cancel/", {"reason": "Wrong name"}, format="json")
        self.assertIn(r.status_code, (200, 201), r.content)
        self.assertFalse(InvoiceLine.objects.filter(charge_head=None).exists())  # also on the credit note
        vs, bal, _ = self.vouchers()
        self.assertEqual(sorted(v.type for v in vs), ["Credit Note", "Sales"])
        self.assertEqual(set(bal.values()), {0})

    def test_deposit_moved_to_the_bill_is_one_journal(self):
        from apps.billing.services import return_deposit

        b = self.in_house()
        self.post(b["id"], "pay", {"kind": "DEPOSIT", "amount": "500", "mode": self.mode["CASH"]}, code=201)
        return_deposit(Booking.objects.get(pk=b["id"]), None, adjust=True)
        vs, bal, _ = self.vouchers()
        self.assertEqual(sorted(v.type for v in vs), ["Journal", "Receipt"])
        self.assertEqual(bal["Guest Security Deposits"], 0)
        self.assertEqual(bal["Guest Accounts"], -500)

    def test_a_department_has_its_own_ledger_with_the_bill_number(self):
        dept = Account.objects.first()
        Account.objects.filter(pk=dept.pk).update(tally_ledger="PWD Nainital (Dr)")
        _, inv = self.stay(account=dept, pay="BANK")
        vs, bal, _ = self.vouchers()
        self.assertEqual(bal["PWD Nainital (Dr)"], 0)
        self.assertNotIn("Guest Accounts", bal)
        bills = {v.type: e.bill for v in vs for e in v.entries if e.bill}
        self.assertEqual(bills["Sales"], ("New Ref", inv.number))

    def test_restaurant_bill_and_its_cancellation(self):
        from apps.restaurant.services import undo_closed

        bill = self.restaurant_bill()
        _, bal, _ = self.vouchers()
        self.assertEqual(bal["Restaurant Income"], -bill.taxable_amount)
        self.assertEqual(bal["Guest Accounts"], 0)
        undo_closed(bill.order, self.user("ho.admin"), "Wrong table")
        vs, bal, _ = self.vouchers()
        self.assertEqual(sorted(v.type for v in vs), ["Credit Note", "Payment", "Receipt", "Sales"])
        self.assertEqual(set(bal.values()), {0})

    def test_what_to_check_first(self):
        b, _ = self.stay()
        gone = self.book(start=self.today)
        Payment.objects.create(booking_id=gone["id"], amount=700, mode_id=self.mode["CASH"], business_date=self.today)
        Booking.objects.filter(pk=gone["id"]).update(status="NO_SHOW")
        left = self.in_house()
        Booking.objects.filter(pk=left["id"]).update(status="CHECKED_OUT", check_out=self.today)
        text = " ".join(c["text"] for c in self.vouchers()[2])
        self.assertIn("1 guest checked out in this period without an invoice", text)
        self.assertIn("Rs 700.00 is held", text)
        self.assertIn("includes today", text)
        LedgerMapping.objects.filter(charge_head__code="LAUNDRY").delete()
        self.assertIn("No ledger set for Laundry Income", " ".join(c["text"] for c in self.vouchers()[2]))


class ExportTest(ReportsTestCase):
    def test_tally_files(self):
        guest = Guest.objects.create(full_name="Ram & Sons <Delhi>", mobile="9000000001")
        b, inv = self.stay()
        Booking.objects.filter(pk=b["id"]).update(guest=guest)
        Invoice.objects.filter(pk=inv.pk).update(guest_name=guest.full_name)
        root = ElementTree.fromstring(self.export().content)
        vs = root.findall(".//VOUCHER")
        self.assertEqual(len(vs), 2)
        names = set()
        for v in vs:
            self.assertEqual(v.findtext("DATE"), f"{self.today:%Y%m%d}")
            rows = v.findall("ALLLEDGERENTRIES.LIST")
            self.assertEqual(sum(D(r.findtext("AMOUNT")) for r in rows), 0)
            for r in rows:
                names.add(r.findtext("LEDGERNAME"))
                self.assertEqual(r.findtext("ISDEEMEDPOSITIVE") == "Yes", D(r.findtext("AMOUNT")) < 0)
        self.assertIn(guest.full_name, vs[0].findtext("NARRATION"))
        self.assertEqual(len({v.get("REMOTEID") for v in vs}), 2)
        masters = ElementTree.fromstring(self.export("ledgers").content)
        self.assertEqual({x.findtext("NAME") for x in masters.findall(".//LEDGER")}, names)

    def test_state_files_balance_and_carry_the_head_code(self):
        LedgerMapping.objects.filter(charge_head__code="ROOM").update(state_head_code="1452-01")
        self.stay()
        rows = list(csv.DictReader(StringIO(self.export("state-csv").content.decode("utf-8-sig"))))
        self.assertEqual(sum(D(r["Debit"]) for r in rows), sum(D(r["Credit"]) for r in rows))
        self.assertEqual({r["State head code"] for r in rows if r["Head"] == "Room Income"}, {"1452-01"})
        book = load_workbook(BytesIO(self.export("state", again=True).content))
        self.assertEqual(book.sheetnames, ["Summary", "Entries"])

    def test_the_same_days_are_not_exported_twice_by_mistake(self):
        b, _ = self.stay()
        self.export("ledgers")
        self.assertFalse(AccountingExport.objects.exists())  # names only
        self.export()
        self.export(code=400)
        self.export(code=400, property=self.prop.id)  # a guest house inside the file already made
        self.export("state")  # another system
        self.export(again=True)
        self.assertEqual(AccountingExport.objects.filter(system="TALLY").count(), 2)
        p = self.get("/api/accounting/preview/").data
        self.assertEqual({e["changed"] for e in p["earlier"]}, {False})
        other = self.in_house()
        self.post(other["id"], "pay", {"amount": "50", "mode": self.mode["CASH"]}, code=201)
        self.assertEqual({e["changed"] for e in self.get("/api/accounting/preview/").data["earlier"]}, {True})

    def test_rights(self):
        self.stay()
        self.get("/api/accounting/preview/", self.pm)  # may look at own guest house
        self.export(client=self.pm, code=403)
        self.get("/api/accounting/preview/", self.fd, code=403)
        m = LedgerMapping.objects.get(purpose="GUESTS")
        url = f"/api/accounting/ledgers/{m.id}/"
        self.assertEqual(self.pm.post(url, {"tally_ledger": "X"}, format="json").status_code, 403)
        self.assertEqual(self.acc.post(url, {"tally_ledger": " "}, format="json").status_code, 400)
        r = self.acc.post(url, {"tally_ledger": "Lodgers", "per_property": True}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertIn("Lodgers - Sukhatal", self.vouchers()[1])
        self.assertEqual(self.get("/api/accounting/history/", self.pm).data, [])

    def test_gst_sheets_match_the_bills(self):
        dept = Account.objects.first()
        Account.objects.filter(pk=dept.pk).update(gstin="05AAAGP0123A1Z5")
        _, b2b = self.stay(account=dept, pay="BANK")
        _, b2c = self.stay()
        bill = self.restaurant_bill()
        _, wrong = self.stay(pay=None)
        self.acc.post(f"/api/invoices/{wrong.id}/cancel/", {"reason": "Wrong"}, format="json")
        t = {x["key"]: x for x in self.get("/api/accounting/gst/").data["tables"]}
        self.assertEqual(t["4 B2B"]["totals"][10], b2b.taxable_amount)
        self.assertEqual(t["7 B2C"]["totals"][3], b2c.taxable_amount + bill.taxable_amount)  # the wrong one nets out
        self.assertEqual(t["12 HSN"]["totals"][5], b2b.taxable_amount + b2c.taxable_amount + bill.taxable_amount)
        kinds = {(r[1], r[2].split("/")[0]): r[5] for r in t["13 Documents"]["rows"]}
        self.assertEqual(kinds, {("Invoices", "INV"): 3, ("Invoices", "RST"): 1, ("Credit notes", "CRN"): 1})
        x = self.get("/api/accounting/gst/file/")
        self.assertEqual(len(load_workbook(BytesIO(x.content)).sheetnames), 7)

    def test_a_guest_house_that_is_switched_off_stays_in_the_books(self):
        self.stay()
        Property.objects.filter(pk=self.prop.pk).update(is_active=False)
        self.assertEqual(self.get("/api/accounting/preview/").data["vouchers"], 2)
