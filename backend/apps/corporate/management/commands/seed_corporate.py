"""
Load demo accounts, bills, requisitions and official bookings.

    python manage.py seed_corporate             add them
    python manage.py seed_corporate --if-empty  only if there is no requisition yet and the demo data is loaded

Never run this on the live server: it makes up departments and bills.
"""

from __future__ import annotations

from datetime import timedelta
from types import SimpleNamespace

from django.core.management.base import BaseCommand
from django.db import transaction
from django.db.models import Exists, OuterRef
from django.utils import timezone

from apps.billing import services as BL
from apps.bookings.api import create_booking
from apps.bookings.models import Booking
from apps.bookings.services import availability
from apps.channels.models import BookingSource
from apps.finance.models import PaymentMode
from apps.guests.models import Account, AccountContact, AccountType, GovtGrade, GuestCategory
from apps.nightaudit.models import DayClose
from apps.org.models import Property
from apps.users.models import User

from ...models import Requisition, RequisitionRoom

# code, name, type, grade, GSTIN, credit limit, days, discount %, contact, designation, mobile, demo bills
ACCOUNTS = [
    ("DEMO-FOREST", "Forest Department, Nainital Division", "GOVT", "G-B", "", 200000, 45, 0,
     "H. S. Bora", "Office Superintendent", "9412000101", 0),
    ("DEMO-TREKS", "Himalayan Treks & Tours", "AGENT", None, "", 100000, 15, 10,
     "Kavita Mehra", "Bookings desk", "9837000103", 5),
    ("DEMO-INFOTECH", "Infotech Solutions Pvt Ltd", "CORP", None, "05ABCDE1234F1Z5", 50000, 30, 5,
     "Rohit Anand", "Admin manager", "9810000104", 4),
    ("DEMO-BANKTC", "State Bank Staff Training Centre", "CORP", None, "", 250000, 30, 0,
     "S. K. Tandon", "Training officer", "9810000105", 3),
]


class Command(BaseCommand):
    help = "Load demo department and company accounts, bills and requisitions. Not for a live server."

    def add_arguments(self, parser):
        parser.add_argument("--if-empty", action="store_true",
                            help="Do nothing if a requisition exists or the demo data is not loaded.")

    @transaction.atomic
    def handle(self, *args, **o):
        users = {u.username: u for u in User.objects.filter(username__in=["protocol", "accounts",
                                                                          "reservation.centre"])}
        if len(users) < 3 or not Booking.objects.exists() or Requisition.objects.exists():
            if not o["if_empty"]:
                self.stdout.write("No demo users or bookings, or requisitions are already there; nothing changed.")
            return
        self.today = timezone.localdate()
        acc = {row[0]: self._account(row) for row in ACCOUNTS}
        self._bills(acc, users["accounts"])
        self._letters(acc, users)
        self.stdout.write(self.style.SUCCESS(
            f"Demo corporate and govt data loaded: {len(acc)} accounts, {Requisition.objects.count()} requisitions."))

    def _account(self, row) -> Account:
        code, name, kind, grade, gstin, limit, days, pct, who, post, mobile, _ = row
        a, made = Account.objects.get_or_create(code=code, defaults={
            "name": name, "type": AccountType.objects.get(code=kind), "gstin": gstin, "credit_limit": limit,
            "govt_grade": GovtGrade.objects.filter(code=grade).first() if grade else None,
            "payment_terms_days": days, "discount_percent": pct})
        if made:
            AccountContact.objects.create(account=a, name=who, designation=post, mobile=mobile,
                                          can_authorise_bookings=True)
        return a

    def _bills(self, acc, user) -> None:
        """Turn some past walk-in stays into stays billed to these accounts, a few of them paid."""
        cheque = PaymentMode.objects.get(code="CHEQUE")
        stays = iter(Booking.objects.filter(status=Booking.Status.CHECKED_OUT, account=None, rate_type="public",
                                            source__channel_type="walkin", check_out__lt=self.today - timedelta(days=2),
                                            total_amount__range=(4000, 25000), invoices=None)
                     .exclude(Exists(DayClose.objects.filter(property=OuterRef("property"),
                                                             date__lte=OuterRef("check_out"))))  # closed days stay as they are
                     .select_related("property__org_unit").order_by("check_out", "id")[::40])
        for row in ACCOUNTS:
            for n in range(row[-1]):
                b = next(stays, None)
                if b is None:
                    return
                b.payments.all().delete()
                b.account = acc[row[0]]
                b.save(update_fields=["account"])
                inv = BL.issue_invoice(b, None, day=b.check_out)
                if n == 0:
                    BL.record_payment(b, "PAYMENT", inv.total_amount, cheque, user, reference=f"CHQ{b.pk:06d}",
                                      note=f"{b.account.name} against {inv.number}")

    def _free(self, short_name, start, nights, rooms, govt):
        prop = Property.objects.filter(short_name=short_name).first()
        if prop is None:
            return None, None
        free = availability(prop, start, start + timedelta(days=nights), govt=govt)
        cat = next((c for c, x in free.items() if x["free"] >= rooms and x["code"] in ("DLX", "STD")), None)
        return prop, cat

    def _letters(self, acc, users) -> None:
        govt, public = GuestCategory.objects.get(code="GOVT_DUTY"), GuestCategory.objects.get(code="PUBLIC")
        source = BookingSource.objects.get(code="GOVT")
        t = self.today
        rows = [
            # account, letter, guest house, days ahead, nights, rooms, category, purpose, leader, post, others, answer
            ("DEMO-FOREST", "FD/NTL/2026/118", "Sukhatal", 6, 2, 3, govt, "Range officers' review meeting",
             "Mohan Singh Bisht", "Sub-Divisional Forest Officer",
             [("Renu Joshi", "Range Officer"), ("Prakash Arya", "Range Officer")], None),
            ("DEMO-BANKTC", "SBTC/TRG/77", "Almora", 9, 3, 2, public, "Training for new officers", "S. K. Tandon",
             "Training officer", [("Aditi Rao", "Faculty"), ("Imran Khan", "Faculty")], None),
            ("DEPT-PWD", "PWD/CE/451", "Sukhatal", 12, 2, 1, govt, "Bridge inspection", "D. C. Pathak",
             "Executive Engineer", [], "allot"),
            ("DEPT-TOURISM", "UTDB/TOUR/209", "Naukuchiatal", 3, 1, 2, govt, "Site visit", "Neelam Rana",
             "Assistant Director", [("Gopal Dutt", "Research Officer")], "refuse"),
        ]
        for code, letter, place, ahead, nights, n, cat, purpose, leader, post, others, answer in rows:
            start = t + timedelta(days=ahead)
            prop, room = self._free(place, start, nights, n, cat is govt)
            if room is None:
                continue
            others = [{"name": a, "designation": b} for a, b in others]
            r = Requisition.objects.create(
                account=Account.objects.get(code=code), letter_no=letter, letter_date=t - timedelta(days=4),
                received_on=t - timedelta(days=1), property=prop, check_in=start,
                check_out=start + timedelta(days=nights), guest_category=cat, adults=1 + len(others),
                purpose=purpose, leader_name=leader, leader_mobile="9412000188", leader_designation=post,
                members=others, created_by=users["protocol"])
            RequisitionRoom.objects.create(requisition=r, room_category_id=room, quantity=n)
            if answer == "allot":
                r.booking = self._book(r, room, n, source, users["protocol"])
                r.status = Requisition.Status.ALLOTTED
            elif answer == "refuse":
                r.status, r.reply_note = Requisition.Status.REFUSED, "All rooms are booked on these dates."
            if answer:
                r.decided_by, r.decided_at = users["protocol"], timezone.now()
                r.save()
        # A company booking above its credit limit, so head office has one to approve.
        start = t + timedelta(days=15)
        prop, room = self._free("Almora", start, 3, 5, False)
        if room:
            a = acc["DEMO-INFOTECH"]
            create_booking({
                "property": prop.id, "check_in": str(start), "check_out": str(start + timedelta(days=3)),
                "rooms": [{"room_category": room, "quantity": 5}], "adults": 8, "guest_category": public.id,
                "source": source.id, "account": a.id, "purpose": "Company offsite", "requisition_ref": "PO-5531",
                "members": [{"name": "Farah Ali", "designation": "Team lead"}, {"name": "Nitin Sah"}],
                "guest": {"full_name": "Rohit Anand", "mobile": "9810000104", "designation": "Admin manager"},
            }, SimpleNamespace(user=users["reservation.centre"]))

    def _book(self, r, room, n, source, user) -> Booking:
        return create_booking({
            "property": r.property_id, "check_in": str(r.check_in), "check_out": str(r.check_out),
            "rooms": [{"room_category": room, "quantity": n}], "adults": r.adults,
            "guest_category": r.guest_category_id, "source": source.id, "account": r.account_id,
            "requisition_ref": r.letter_no, "purpose": r.purpose, "members": r.members,
            "guest": {"full_name": r.leader_name, "mobile": r.leader_mobile, "designation": r.leader_designation},
        }, SimpleNamespace(user=user))
