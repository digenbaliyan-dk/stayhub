"""
Checks for the night audit: the business date, what stops a day from closing, the cash count, the
frozen figures, extending stays, reopening, the overview, and who may do what.
Run with:  python manage.py test apps.nightaudit
"""

from datetime import datetime, time, timedelta
from decimal import Decimal
from unittest.mock import patch

from django.utils import timezone

from apps.billing.models import Invoice
from apps.billing.tests import BillingTestCase
from apps.bookings.models import Booking, Payment
from apps.org.models import Property
from apps.restaurant.models import DiningTable, MenuItem, Order, RestaurantBill, RestaurantPayment

from . import dates as D
from . import services as S
from .models import DayClose

URL = "/api/night-audit"


class NightAuditTestCase(BillingTestCase):
    """The clock stands at 10 pm of today unless a test moves it."""

    def setUp(self):
        super().setUp()
        self.pm = self.client_for("pm.sukhatal")
        self.clock(22)
        self.yesterday = self.today - timedelta(days=1)

    def clock(self, hour, days=0):
        at = timezone.make_aware(datetime.combine(self.today + timedelta(days=days), time(hour)))
        p = patch.object(D, "now", return_value=at)
        p.start()
        self.addCleanup(p.stop)

    def day(self, client=None, prop=None):
        r = (client or self.pm).get(f"{URL}/today/", {"property": (prop or self.prop).id})
        self.assertEqual(r.status_code, 200, r.content)
        return r.data

    def close(self, client=None, code=201, count=None, **kw):
        d = self.day()
        expected = d["opening_cash"] + d["figures"]["cash_net"] + Decimal(kw.get("opening_cash", 0))
        body = {"property": self.prop.id, "date": str(d["date"]), "expected_cash": str(expected),
                "counted_cash": str(expected if count is None else count), **kw}
        r = (client or self.pm).post(f"{URL}/close/", body, format="json")
        self.assertEqual(r.status_code, code, r.content)
        return r.data

    def pay_cash(self, booking, amount):
        return self.post(booking["id"], "pay", {"amount": str(amount), "mode": self.mode["CASH"]}, code=201).data

    def move(self, booking, check_in, check_out, **kw):
        """Shift a booking into the past, which the screens do not allow."""
        Booking.objects.filter(pk=booking["id"]).update(check_in=check_in, check_out=check_out, **kw)
        return Booking.objects.get(pk=booking["id"])


class BusinessDateTest(NightAuditTestCase):
    def test_follows_the_calendar_until_the_first_audit(self):
        self.assertEqual(D.business_date(self.prop), self.today)
        self.clock(1)
        self.assertEqual(D.business_date(self.prop), self.today)

    def test_after_closing_everything_counts_on_the_next_day(self):
        b = self.in_house(nights=3)
        self.pay_cash(b, 500)
        c = self.close()
        self.assertEqual(c["date"], self.today)
        tomorrow = self.today + timedelta(days=1)
        self.assertEqual(D.business_date(self.prop), tomorrow)
        self.pay_cash(b, 300)
        self.assertEqual(list(Payment.objects.filter(booking=b["id"]).values_list("business_date", flat=True)),
                         [self.today, tomorrow])
        self.post(b["id"], "charges", {"charge_head": self.head["LAUNDRY"], "rate": "100"}, code=201)
        self.assertEqual(Booking.objects.get(pk=b["id"]).charges.get(source="DESK").date, tomorrow)
        # The closed day keeps its figures; the next day has the new money.
        self.assertEqual(Decimal(DayClose.objects.get().figures["cash_net"]), Decimal(500))
        self.assertEqual(S.figures(self.prop, tomorrow)["cash_net"], Decimal(300))
        # Another guest house is not affected.
        self.assertEqual(D.business_date(Property.objects.get(short_name="Tallital")), self.today)

    def test_after_midnight_counts_on_the_open_day_until_the_cut_off(self):
        self.close_empty(self.today - timedelta(days=2))
        self.clock(1)
        self.assertEqual(D.business_date(self.prop), self.yesterday)
        self.clock(6)
        self.assertEqual(D.business_date(self.prop), self.today)
        # ...but once yesterday is closed, 1 am already counts on today.
        self.close_empty(self.yesterday)
        self.clock(1)
        self.assertEqual(D.business_date(self.prop), self.today)

    def test_an_invoice_keeps_the_real_date_but_counts_on_the_business_day(self):
        b = self.in_house(nights=2)
        self.close()
        r = self.fd.post(f"/api/bookings/{b['id']}/check_out/",
                         {"payment": {"amount": str(b["total_amount"]), "mode": self.mode["CASH"]}}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        inv = Invoice.objects.get(booking=b["id"])
        self.assertEqual((inv.date, inv.business_date), (self.today, self.today + timedelta(days=1)))
        self.assertEqual(S.figures(self.prop, self.today)["money"]["invoices"]["count"], 0)
        self.assertEqual(S.figures(self.prop, self.today + timedelta(days=1))["money"]["invoices"]["count"], 1)

    def test_a_guest_arriving_after_midnight_can_check_in_for_last_night(self):
        b = self.book(start=self.today, nights=1)
        self.move(b, self.yesterday, self.today)
        url = f"/api/bookings/{b['id']}/check_in/"
        self.clock(7)
        self.assertEqual(self.fd.post(url, {"id_proof_no": "1"}, format="json").status_code, 400)
        self.clock(1)
        self.assertEqual(self.fd.post(url, {"id_proof_no": "1"}, format="json").status_code, 200)

    def close_empty(self, day):
        return S.make_close(self.prop, day, None, S.figures(self.prop, day), Decimal(0), Decimal(0))


class ClosingTest(NightAuditTestCase):
    def test_today_can_be_closed_only_in_the_evening(self):
        self.in_house()
        self.clock(15)
        self.assertFalse(self.day()["may_close_now"])
        self.assertIn("21:00", str(self.close(code=400)))

    def test_late_arrivals_must_be_sorted_out(self):
        gone, late = self.book(start=self.today, nights=2), self.book(start=self.today, nights=2)
        d = self.day()
        self.assertEqual([x["booking"] for x in d["checks"]["arrivals"]], [gone["id"], late["id"]])
        self.assertIn(gone["booking_no"], str(self.close(code=400)))
        r = self.pm.post(f"{URL}/no_show/", {"property": self.prop.id, "bookings": [gone["id"]]}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(Booking.objects.get(pk=gone["id"]).status, "NO_SHOW")
        self.close(code=400)
        self.close(keep=[late["id"]])
        self.assertEqual(Booking.objects.get(pk=late["id"]).status, "CONFIRMED")
        self.assertEqual(DayClose.objects.get().figures["movement"]["no_shows"], 1)

    def test_a_booking_with_no_night_left_cannot_be_kept(self):
        b = self.book(start=self.today, nights=1)
        self.move(b, self.yesterday, self.today)
        self.clock(10)
        self.assertFalse(self.day()["checks"]["arrivals"][0]["may_keep"])
        self.close(code=400, keep=[b["id"]])

    def test_open_restaurant_orders_stop_the_day(self):
        rs = self.client_for("rs.sukhatal")
        r = rs.post("/api/restaurant/orders/", {
            "property": self.prop.id, "kind": "TABLE", "table": DiningTable.objects.filter(property=self.prop).first().id,
            "items": [{"item": MenuItem.objects.filter(property=None).first().id, "quantity": 1}]}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(len(self.day()["checks"]["orders"]), 1)
        self.assertIn("Restaurant order", str(self.close(code=400)))

    def test_a_guest_who_stayed_on_is_extended_by_a_night(self):
        b = self.in_house(nights=1)
        bk = self.move(b, self.yesterday, self.today)
        bk.charges.update(date=self.yesterday)
        before = bk.bill_total
        S.make_close(self.prop, self.yesterday, None, S.figures(self.prop, self.yesterday), Decimal(0), Decimal(0))
        self.assertEqual(self.day()["checks"]["overstays"][0]["booking"], b["id"])
        self.assertIn(b["booking_no"], str(self.close(code=400)))
        r = self.pm.post(f"{URL}/extend/", {"property": self.prop.id, "bookings": [b["id"]]}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        bk = Booking.objects.get(pk=b["id"])
        self.assertEqual(bk.check_out, self.today + timedelta(days=1))
        self.assertEqual(list(bk.charges.values_list("date", flat=True)), [self.yesterday, self.today])
        self.assertEqual(bk.bill_total, before * 2)
        self.assertEqual(bk.total_amount, before * 2)
        fig = self.day()["figures"]
        self.assertEqual(fig["rooms"]["sold"], 1)
        self.assertEqual(fig["revenue_total"]["total"], before)
        self.close()

    def test_the_cash_count(self):
        b = self.in_house(nights=3)
        self.pay_cash(b, 1500)
        self.post(b["id"], "pay", {"amount": "700", "mode": self.mode["UPI"], "reference": "U1"}, code=201)
        d = self.day()
        self.assertEqual((d["figures"]["cash_net"], d["opening_fixed"]), (Decimal(1500), False))
        # A difference needs a reason, and no more can be banked than was counted.
        self.close(code=400, opening_cash="1000", count=2400)
        self.close(code=400, opening_cash="1000", deposited="3000")
        c = self.close(opening_cash="1000", count=2400, difference_reason="Wrong change", deposited="1400",
                       notes_count={"500": 4, "100": 4, "10": 0})
        self.assertEqual((c["expected_cash"], c["difference"], c["closing_cash"]), (2500, -100, 1000))
        self.assertEqual(c["notes_count"], {"500": 4, "100": 4})
        # What stayed in the drawer opens the next day.
        self.clock(22, days=1)
        d = self.day()
        self.assertEqual((d["date"], d["opening_cash"], d["opening_fixed"]),
                         (self.today + timedelta(days=1), Decimal(1000), True))

    def test_money_taken_during_the_count_is_noticed(self):
        b = self.in_house(nights=3)
        body = {"property": self.prop.id, "date": str(self.today), "expected_cash": "0", "counted_cash": "0"}
        self.pay_cash(b, 200)
        r = self.pm.post(f"{URL}/close/", body, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("changed while you were counting", str(r.data))

    def test_yesterday_leaves_out_the_cash_of_today(self):
        b = self.in_house(nights=3)
        self.move(b, self.yesterday, self.today + timedelta(days=2))
        Payment.objects.all().delete()
        self.pay_cash(b, 900)
        self.clock(10)
        d = self.day()
        self.assertEqual((d["date"], d["figures"]["cash_net"], d["cash_after"]), (self.yesterday, 0, Decimal(900)))

    def test_days_close_in_order_and_empty_days_are_passed_over(self):
        S.make_close(self.prop, self.today - timedelta(days=60), None,
                     S.figures(self.prop, self.today - timedelta(days=60)), Decimal(0), Decimal(0))
        self.assertEqual(self.day()["date"], self.today)  # shut for two months: nothing to audit
        b = self.in_house(nights=3)
        self.move(b, self.today - timedelta(days=2), self.today + timedelta(days=1))
        self.assertEqual(self.day()["date"], self.today - timedelta(days=2))
        self.close()
        self.assertEqual(self.day()["date"], self.yesterday)

    def test_restaurant_money_is_in_the_day(self):
        order = Order.objects.create(property=self.prop, date=self.today, kind="TAKEAWAY", status="CLOSED")
        fy = Invoice._meta.get_field("financial_year").related_model.objects.first()
        bill = RestaurantBill.objects.create(
            order=order, property=self.prop, number="RST/X/1", financial_year=fy, date=self.today, seller_name="X",
            taxable_amount=100, cgst_percent="2.5", sgst_percent="2.5", cgst_amount="2.5", sgst_amount="2.5",
            total_amount=105)
        RestaurantPayment.objects.create(bill=bill, amount=105, mode_id=self.mode["CASH"], business_date=self.today)
        fig = self.day()["figures"]
        self.assertEqual(fig["cash_net"], 105)
        self.assertEqual(fig["revenue_total"], {"taxable": 100, "gst": 5, "total": 105})
        self.assertEqual(fig["money"]["restaurant"]["count"], 1)


class RecordsAndRightsTest(NightAuditTestCase):
    def test_report_list_and_reopening(self):
        b = self.in_house(nights=2)
        self.pay_cash(b, 500)
        c = self.close(note="All quiet & <fine>")
        self.assertEqual(self.pm.get(f"{URL}/").data["count"], 1)
        pdf = self.pm.get(f"{URL}/{c['id']}/pdf/")
        self.assertTrue(pdf.content.startswith(b"%PDF"))
        # Only head office reopens, with a reason; then the day can be closed again.
        self.assertEqual(self.pm.post(f"{URL}/{c['id']}/reopen/", {"reason": "x"}, format="json").status_code, 403)
        ho = self.client_for("ho.admin")
        self.assertEqual(ho.post(f"{URL}/{c['id']}/reopen/", {}, format="json").status_code, 400)
        r = ho.post(f"{URL}/{c['id']}/reopen/", {"reason": "Cash counted wrongly"}, format="json")
        self.assertEqual((r.status_code, r.data["status"]), (200, "REOPENED"))
        self.assertTrue(ho.get(f"{URL}/{c['id']}/pdf/").content.startswith(b"%PDF"))
        self.assertEqual(D.business_date(self.prop), self.today)
        again = self.close(count=400, difference_reason="Short")
        self.assertEqual(DayClose.objects.count(), 2)
        self.assertEqual(ho.post(f"{URL}/{c['id']}/reopen/", {"reason": "x"}, format="json").status_code, 400)
        self.assertTrue(ho.get(f"{URL}/{again['id']}/").data["may_reopen"])

    def test_who_may_do_what(self):
        self.in_house()
        for who, see, act in [("accounts", 200, 403), ("fd.sukhatal", 403, 403), ("rs.sukhatal", 403, 403)]:
            c = self.client_for(who)
            self.assertEqual(c.get(f"{URL}/today/?property={self.prop.id}").status_code, see, who)
            self.assertEqual(c.post(f"{URL}/close/", {}, format="json").status_code, act, who)
        # A cluster manager only reaches their own guest houses.
        almora = self.client_for("clm.almora")
        self.assertEqual(almora.get(f"{URL}/today/?property={self.prop.id}").status_code, 400)
        c = self.close()
        self.assertEqual(almora.get(f"{URL}/{c['id']}/").status_code, 404)

    def test_overview_shows_who_is_late(self):
        b = self.in_house(nights=3)
        self.move(b, self.today - timedelta(days=3), self.today + timedelta(days=1))
        S.make_close(self.prop, self.today - timedelta(days=4), None,
                     S.figures(self.prop, self.today - timedelta(days=4)), Decimal(0), Decimal(0))
        self.clock(10)
        ho = self.client_for("ho.admin")
        d = ho.get(f"{URL}/overview/").data
        self.assertEqual(len(d["properties"]), 49)
        top = d["properties"][0]
        self.assertEqual((top["property"], top["state"], top["days_late"]), (self.prop.id, "LATE", 3))
        self.assertEqual(d["count"], {"CLOSED": 0, "TONIGHT": 0, "LATE": 1, "NEW": 48})
        self.assertEqual(len(self.pm.get(f"{URL}/overview/").data["properties"]), 1)
