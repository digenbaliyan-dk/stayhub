"""
Checks for the restaurant: orders and kitchen tickets, GST bills, posting to a room, meal plans,
cancelling, the menu of each guest house, and who may do what.
Run with:  python manage.py test apps.restaurant
"""

from decimal import Decimal
from io import StringIO

from django.core.management import call_command

from apps.billing.tests import BillingTestCase
from apps.bookings.models import Booking
from apps.org.models import Property
from apps.tariffs.models import MealPlan

from .models import DiningTable, KitchenTicket, MenuItem, Order, RestaurantBill, RestaurantPayment

URL = "/api/restaurant"


class RestaurantTestCase(BillingTestCase):
    def setUp(self):
        super().setUp()
        self.rs = self.client_for("rs.sukhatal")
        self.pm = self.client_for("pm.sukhatal")
        self.item = {i.name: i.id for i in MenuItem.objects.filter(property=None)}
        self.table = DiningTable.objects.filter(property=self.prop).first()

    def call(self, client, path, body=None, code=200):
        r = client.post(f"{URL}/{path}/", body or {}, format="json")
        self.assertEqual(r.status_code, code, r.content)
        return r.data

    def order(self, client=None, code=201, **kw):
        body = {"property": self.prop.id, "kind": "TABLE", "table": self.table.id,
                "items": [{"item": self.item["Tea"], "quantity": 2}, {"item": self.item["Poha"], "quantity": 1}], **kw}
        return self.call(client or self.rs, "orders", body, code)

    def room_order(self, b, **kw):
        room = Booking.objects.get(pk=b["id"]).rooms.first().room_id
        return self.order(kind="ROOM", table=None, booking=b["id"], room=room, **kw)

    def pay(self, o, amount, mode="CASH", code=200, client=None, **kw):
        return self.call(client or self.rs, f"orders/{o['id']}/pay",
                         {"payments": [{"mode": self.mode[mode], "amount": amount}], **kw}, code)


class OrderTest(RestaurantTestCase):
    def test_table_order_kitchen_and_paid_bill(self):
        o = self.order()
        self.assertEqual(o["amounts"]["taxable"], Decimal("200.00"))  # 2 x 40 + 120
        self.assertEqual(o["amounts"]["total"], Decimal("210.00"))  # food 5%
        self.order(code=400)  # the table is taken
        o = self.call(self.rs, f"orders/{o['id']}/add", {"items": [{"item": self.item["Coffee"], "quantity": 1}]})
        self.assertEqual([k["number"] for k in o["kots"]], [1, 2])

        kots = self.rs.get(f"{URL}/kitchen/").data["tickets"]
        self.assertEqual([k["number"] for k in kots], [1, 2])
        self.call(self.rs, f"kitchen/{kots[0]['id']}/status", {"status": "COOKING"})
        self.call(self.rs, f"kitchen/{kots[0]['id']}/status", {"status": "SERVED"})
        self.call(self.rs, f"kitchen/{kots[0]['id']}/status", {"status": "READY"}, code=400)  # not backwards
        self.assertEqual(len(self.rs.get(f"{URL}/kitchen/").data["tickets"]), 1)

        self.pay(o, "100", code=400)  # 270 + 5% = 283.50
        o = self.pay(o, "283.50")
        self.assertEqual((o["status"], o["settled_as"]), ("CLOSED", "PAID"))
        self.assertRegex(o["bill_no"], r"^RST/SUKHAT/00001$")
        self.assertLessEqual(len(o["bill_no"]), 16)  # GST rule 46
        bill = RestaurantBill.objects.get(pk=o["bill"])
        self.assertEqual((bill.cgst_amount, bill.sgst_amount), (Decimal("6.75"), Decimal("6.75")))
        self.pay(o, "283.50", code=400)  # not twice
        self.order()  # the table is free again
        for path in (f"bills/{bill.id}/pdf", f"kitchen/{kots[0]['id']}/pdf"):
            r = self.rs.get(f"{URL}/{path}/")
            self.assertTrue(r.content.startswith(b"%PDF"))

    def test_split_payment_reference_and_gstin(self):
        o = self.order()
        body = {"payments": [{"mode": self.mode["CASH"], "amount": "100"}, {"mode": self.mode["UPI"], "amount": "110"}]}
        self.call(self.rs, f"orders/{o['id']}/pay", body, 400)  # UPI needs a reference
        body["payments"][1]["reference"] = "UPI-1"
        self.call(self.rs, f"orders/{o['id']}/pay", {**body, "buyer_name": "A", "buyer_gstin": "WRONG"}, 400)
        self.call(self.rs, f"orders/{o['id']}/pay",
                  {**body, "buyer_name": "Himalaya Tours", "buyer_gstin": "05AAACH1234K1Z5"})
        self.assertEqual(RestaurantPayment.objects.count(), 2)

    def test_menu_price_change_does_not_touch_an_order(self):
        o = self.order()
        MenuItem.objects.filter(pk=self.item["Tea"]).update(price=99)
        self.assertEqual(self.rs.get(f"{URL}/orders/{o['id']}/").data["amounts"]["taxable"], Decimal("200.00"))

    def test_cancel_only_before_cooking_unless_manager(self):
        o = self.order()
        tea = next(i for i in o["items"] if i["name"] == "Tea")
        self.call(self.rs, f"orders/{o['id']}/void_item", {"line": tea["id"]}, 400)  # needs a reason
        o = self.call(self.rs, f"orders/{o['id']}/void_item", {"line": tea["id"], "reason": "Changed mind"})
        self.assertEqual(o["amounts"]["taxable"], Decimal("120.00"))
        self.call(self.rs, f"kitchen/{o['kots'][0]['id']}/status", {"status": "COOKING"})
        self.call(self.rs, f"orders/{o['id']}/cancel", {"reason": "Left"}, 403)
        o = self.call(self.pm, f"orders/{o['id']}/cancel", {"reason": "Left"})
        self.assertEqual(o["status"], "CANCELLED")
        self.assertEqual(KitchenTicket.objects.get().status, "CANCELLED")

    def test_cancelled_bill_gets_credit_note_and_refund(self):
        o = self.pay(self.order(), "210")
        self.call(self.rs, f"orders/{o['id']}/cancel", {"reason": "Wrong"}, 403)
        o = self.call(self.pm, f"orders/{o['id']}/cancel", {"reason": "Wrong table"})
        self.assertRegex(o["credit_note_no"], r"^CRN/SUKHAT/")
        report = self.fd.get("/api/cash-report/").data
        self.assertEqual(report["cash_in_hand"], Decimal("0.00"))
        self.assertEqual(report["restaurant"]["credit_notes"], 1)
        self.assertEqual(self.rs.get(f"{URL}/orders/summary/").data["sales"], Decimal("0.00"))


class RoomTest(RestaurantTestCase):
    def test_room_order_goes_on_the_folio_and_blocks_check_out_until_billed(self):
        b = self.in_house()
        o = self.room_order(b)
        r = self.fd.post(f"/api/bookings/{b['id']}/check_out/", {}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn(o["order_no"], str(r.data))
        o = self.call(self.rs, f"orders/{o['id']}/to_room")  # restaurant staff have no front desk right
        self.assertEqual(o["settled_as"], "ROOM")
        f = self.folio(b["id"])
        self.assertEqual(f["totals"]["bill_total"], b["total_amount"] + Decimal("210.00"))
        food = next(c for c in f["charges"] if c["source"] == "REST")
        self.assertIn("2 x Tea", food["description"])
        # It is taken off under Restaurant, by a manager, so that sales and folio agree.
        self.post(b["id"], "void", {"charge": food["id"], "reason": "x"}, code=400)
        self.call(self.pm, f"orders/{o['id']}/cancel", {"reason": "Wrong room"})
        self.assertEqual(self.folio(b["id"])["totals"]["bill_total"], b["total_amount"])
        self.assertEqual(RestaurantBill.objects.count(), 0)

    def test_order_on_an_issued_invoice_cannot_be_cancelled(self):
        b = self.in_house()
        o = self.call(self.rs, f"orders/{self.room_order(b)['id']}/to_room")
        due = self.folio(b["id"])["totals"]["balance"]
        r = self.fd.post(f"/api/bookings/{b['id']}/check_out/",
                         {"payment": {"amount": str(due), "mode": self.mode["CASH"]}}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.call(self.pm, f"orders/{o['id']}/cancel", {"reason": "Late"}, 400)

    def test_table_guest_can_charge_to_room_only_if_checked_in_here(self):
        o = self.order()
        self.call(self.rs, f"orders/{o['id']}/to_room", code=400)
        future = self.book(start=self.today)
        self.call(self.rs, f"orders/{o['id']}/to_room", {"booking": future["id"]}, 400)
        b = self.in_house()
        self.assertEqual(self.call(self.rs, f"orders/{o['id']}/to_room", {"booking": b["id"]})["settled_as"], "ROOM")

    def test_meal_plan_meal_is_not_charged_twice(self):
        b = self.in_house()
        o = self.room_order(b)
        self.call(self.rs, f"orders/{o['id']}/on_plan", code=400)  # room only
        Booking.objects.filter(pk=b["id"]).update(meal_plan=MealPlan.objects.get(code="CP"))
        o = self.call(self.rs, f"orders/{o['id']}/on_plan")
        self.assertEqual(o["settled_as"], "PLAN")
        self.assertFalse(any(c["source"] == "REST" for c in self.folio(b["id"])["charges"]))
        s = self.rs.get(f"{URL}/orders/summary/").data
        self.assertEqual((s["sales"], s["plan"]["value"]), (Decimal("0.00"), Decimal("200.00")))


class MenuAndAccessTest(RestaurantTestCase):
    def menu(self, client, prop):
        return {m["name"]: m for m in client.get(f"{URL}/menu/?property={prop.id}").data["items"]}

    def test_guest_house_price_sold_out_and_own_items(self):
        ho, tea = self.client_for("ho.admin"), self.item["Tea"]
        other = Property.objects.get(short_name="Almora")
        self.call(self.pm, f"menu/{tea}/here", {"property": self.prop.id, "price": "50"})
        self.call(self.rs, f"menu/{tea}/here", {"property": self.prop.id, "price": "10"}, 403)
        self.assertEqual(self.menu(self.rs, self.prop)["Tea"]["price"], Decimal("50"))
        self.assertEqual(self.menu(ho, other)["Tea"]["price"], Decimal("40"))
        self.call(self.rs, f"menu/{tea}/here", {"property": self.prop.id, "sold_out": True})
        self.order(code=400)
        self.call(self.rs, f"menu/{tea}/here", {"property": self.prop.id, "sold_out": False})
        self.assertEqual(self.order()["amounts"]["taxable"], Decimal("220.00"))
        new = {"category": MenuItem.objects.first().category_id, "name": "Bhatt ki churkani", "price": "210"}
        self.call(self.pm, "menu", new, 403)  # standard menu: head office only
        self.call(self.pm, "menu", {**new, "property": self.prop.id}, 201)
        self.call(self.pm, "menu", {**new, "property": self.prop.id, "name": "tea"}, 400)  # already there
        self.assertIn("Bhatt ki churkani", self.menu(self.rs, self.prop))
        self.assertNotIn("Bhatt ki churkani", self.menu(ho, other))
        self.assertEqual(self.pm.patch(f"{URL}/menu/{tea}/", {"price": "1"}).status_code, 403)
        self.assertEqual(ho.patch(f"{URL}/menu/{tea}/", {"price": "45"}).status_code, 200)

    def test_scope_and_roles(self):
        o = self.pay(self.order(), "210")
        almora = self.client_for("clm.almora")
        self.assertEqual(almora.get(f"{URL}/orders/{o['id']}/").status_code, 404)
        self.assertEqual(almora.get(f"{URL}/orders/?property={self.prop.id}").status_code, 400)
        hk, acc = self.client_for("hk.sukhatal"), self.client_for("accounts")
        self.assertEqual(hk.get(f"{URL}/orders/?property={self.prop.id}").status_code, 403)
        self.assertEqual(hk.get(f"{URL}/bills/").status_code, 403)
        self.assertEqual(acc.get(f"{URL}/bills/").data["count"], 1)  # GST documents
        self.assertEqual(acc.get(f"{URL}/orders/?property={self.prop.id}").status_code, 403)
        almora_table = DiningTable.objects.filter(property__short_name="Almora").first()
        self.order(table=almora_table.id, code=400)
        self.call(self.rs, "tables", {"property": self.prop.id, "name": "Garden"}, 403)
        self.call(self.pm, "tables", {"property": self.prop.id, "name": "Garden"}, 201)

    def test_cash_report_counts_restaurant_money(self):
        self.pay(self.order(), "210")
        r = self.fd.get("/api/cash-report/").data
        self.assertEqual(r["cash_in_hand"], Decimal("210.00"))
        self.assertEqual(r["restaurant"]["total"], Decimal("210.00"))
        self.assertEqual(r["entries"][0]["receipt_no"], "RST/SUKHAT/00001")

    def test_demo_command_runs_once(self):
        self.in_house()
        call_command("seed_restaurant", "--if-empty", stdout=StringIO())
        n = Order.objects.count()
        self.assertGreater(n, 100)
        call_command("seed_restaurant", "--if-empty", stdout=StringIO())
        self.assertEqual(Order.objects.count(), n)
