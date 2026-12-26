"""
Load demo bookings so the dashboard and booking screens have something to show.

    python manage.py seed_bookings              add demo bookings (last 30 days, next 3 weeks)
    python manage.py seed_bookings --if-empty   only if there are no bookings yet and demo users exist
    python manage.py seed_bookings --reset      delete ALL bookings first (demo databases only)

Never run this on the live server: it makes up guests and bookings.
"""

from __future__ import annotations

import random
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import models, transaction
from django.utils import timezone

from apps.bookings.models import ApprovalRequest, Booking, BookingRoom, GovtQuota, Guest, Payment, mobile_key
from apps.bookings.services import availability
from apps.channels.models import BookingSource
from apps.finance.models import PaymentMode
from apps.guests.models import Account, GuestCategory
from apps.org.models import Property
from apps.rooms.models import PropertyRoomCategory, Room, RoomStatus
from apps.tariffs.models import DiscountType, Tariff
from apps.users.models import ApprovalType, User

FIRST = ["Aarav", "Vivaan", "Aditya", "Arjun", "Rohan", "Kabir", "Ishaan", "Rahul", "Amit", "Suresh", "Priya",
         "Ananya", "Diya", "Kavya", "Neha", "Pooja", "Sunita", "Meera", "Ritu", "Anjali", "Deepak", "Manoj",
         "Vikram", "Harish", "Gaurav", "Sanjay", "Nikita", "Shalini", "Pankaj", "Lata"]
LAST = ["Sharma", "Verma", "Bisht", "Negi", "Rawat", "Joshi", "Pant", "Pandey", "Gupta", "Singh", "Mehra",
        "Kumar", "Bhatt", "Tiwari", "Chauhan", "Rana", "Kapoor", "Agarwal", "Mishra", "Khanna"]
CITIES = ["Delhi", "Lucknow", "Dehradun", "Haldwani", "Bareilly", "Noida", "Gurugram", "Jaipur", "Kolkata", "Mumbai"]


def tax_rate(rate: Decimal) -> Decimal:
    return Decimal("0.05") if rate <= 7500 else Decimal("0.18")


class Command(BaseCommand):
    help = "Load demo bookings (made-up guests) for the dashboard. Not for a live server."

    def add_arguments(self, parser):
        parser.add_argument("--if-empty", action="store_true",
                            help="Do nothing if bookings exist or the demo users are not loaded.")
        parser.add_argument("--reset", action="store_true", help="Delete every booking first.")
        parser.add_argument("--past-days", type=int, default=30)
        parser.add_argument("--future-days", type=int, default=21)
        parser.add_argument("--seed", type=int, default=11)

    @transaction.atomic
    def handle(self, *args, **o):
        demo = User.objects.filter(username="fd.sukhatal").exists()
        if o["if_empty"] and (Booking.objects.exists() or not demo):
            if demo:
                self._demo_quota()  # demo computers set up before quotas existed get one too
            return
        if o["reset"]:
            from apps.billing.models import FolioCharge, GatewayOrder, Invoice
            from apps.nightaudit.models import DayClose

            DayClose.objects.all().delete()
            GatewayOrder.objects.all().delete()
            FolioCharge.objects.all().delete()
            Invoice.objects.filter(doc_type="CRN").delete()
            Invoice.objects.all().delete()
            Payment.objects.all().delete()
            ApprovalRequest.objects.all().delete()
            BookingRoom.objects.all().delete()
            Booking.objects.all().delete()
            Guest.objects.all().delete()
        rnd = random.Random(o["seed"])
        today = timezone.localdate()
        start, end = today - timedelta(days=o["past_days"]), today + timedelta(days=o["future_days"])

        guests = [
            Guest(full_name=f"{rnd.choice(FIRST)} {rnd.choice(LAST)}", mobile=f"9{rnd.randrange(10**8, 10**9)}",
                  city=rnd.choice(CITIES), id_proof_no=f"XXXX-XXXX-{rnd.randrange(1000, 9999)}")
            for _ in range(9000)
        ]
        for g in guests:
            g.mobile_key = mobile_key(g.mobile)  # bulk_create does not call save()
        Guest.objects.bulk_create(guests, batch_size=500)
        cats = {c.code: c for c in GuestCategory.objects.all()}
        public, govt = cats["PUBLIC"], cats["GOVT_DUTY"]
        sources = list(BookingSource.objects.filter(is_active=True))
        weights = [{"ota": 9, "web": 7, "walkin": 9, "govt": 4}[s.channel_type] for s in sources]
        modes = {m.code: m for m in PaymentMode.objects.all()}
        accounts = list(Account.objects.filter(is_active=True))
        tariffs = {(t.property_id, t.room_category_id, t.guest_category_id): t.base_rate
                   for t in Tariff.objects.filter(season=None, is_active=True)}
        ota_n = 0

        bookings: list[Booking] = []
        lines: list[tuple[int, int, Decimal, int]] = []  # booking index, category, rate, qty
        for prop in Property.objects.filter(is_active=True):
            big = rnd.random()
            for prc in PropertyRoomCategory.objects.filter(property=prop, is_active=True, count__gt=0) \
                    .select_related("room_category"):
                cat = prc.room_category
                used = defaultdict(int)
                d = start
                while d < end:
                    weekend = 0.12 if d.weekday() >= 4 else 0
                    season = 0.15 if d.month in (5, 6, 10, 12) else 0
                    fade = 0.25 * max(0, (d - today).days) / max(1, o["future_days"])  # fewer bookings far ahead
                    target = round(prc.count * min(0.95, 0.28 + 0.3 * big + 0.2 * rnd.random() + weekend + season
                                                   - fade))
                    tries = 0
                    while used[d] < target and tries < 40:
                        tries += 1
                        nights = rnd.choice([1, 1, 2, 2, 2, 3, 3, 4])
                        qty = rnd.randint(1, 4) if cat.sold_per_bed else rnd.choice([1, 1, 1, 1, 2])
                        days = [d + timedelta(days=i) for i in range(nights)]
                        if any(used[x] + qty > prc.count for x in days):
                            continue
                        for x in days:
                            used[x] += qty
                        src = rnd.choices(sources, weights)[0]
                        is_govt = src.channel_type == "govt" and not cat.sold_per_bed
                        gc = govt if is_govt else public
                        rate = tariffs.get((prop.id, cat.id, gc.id)) or tariffs.get((prop.id, cat.id, public.id))
                        if rate is None:
                            break
                        ci, co = d, d + timedelta(days=nights)
                        st = Booking.Status
                        if co <= today:
                            status = st.CHECKED_OUT
                        elif ci <= today:
                            status = st.CHECKED_IN
                        else:
                            status = st.CONFIRMED
                        if rnd.random() < 0.04:
                            status = st.CANCELLED if ci > today - timedelta(days=3) else st.NO_SHOW
                        room_amount = rate * nights * qty
                        tax = (room_amount * tax_rate(rate)).quantize(Decimal("0.01"))
                        ota_ref = ""
                        if src.channel_type == "ota":
                            ota_n += 1
                            ota_ref = f"{src.code[:3]}{700000 + ota_n}"
                        # A few guests come often, most come once or twice.
                        guest = guests[int(len(guests) * rnd.random() ** 1.5)]
                        b = Booking(
                            property=prop, guest=guest, guest_category=gc, rate_type=gc.tariff_basis,
                            source=src, check_in=ci, check_out=co, adults=min(qty * 2, qty * cat.max_occupancy),
                            room_amount=room_amount, tax_amount=tax, total_amount=room_amount + tax, status=status,
                            account=rnd.choice(accounts) if is_govt and accounts else None,
                            requisition_ref=f"REQ/{ci:%Y}/{rnd.randrange(100, 999)}" if is_govt else "",
                            ota_ref=ota_ref,
                        )
                        if status == st.CANCELLED:
                            b.cancelled_at = timezone.now()
                        bookings.append(b)
                        lines.append((len(bookings) - 1, cat.id, rate, qty))
                    d += timedelta(days=1)

        Booking.objects.bulk_create(bookings, batch_size=500)
        for b in bookings:
            b.booking_no = f"BK{b.check_in:%y}{b.pk:06d}"
        Booking.objects.bulk_update(bookings, ["booking_no"], batch_size=500)

        # Rooms: guests in house get real rooms; rooms left this morning need cleaning.
        rooms_by = defaultdict(list)
        for r in Room.objects.filter(is_active=True).select_related("category").order_by("room_no"):
            rooms_by[(r.property_id, r.category_id)].append(r)
        next_room = defaultdict(int)
        st_occ, st_vd = RoomStatus.objects.get(code="OCC"), RoomStatus.objects.get(code="VD")
        occupied, dirty = set(), set()
        room_rows, pays = [], []
        for idx, cat_id, rate, qty in lines:
            b = bookings[idx]
            for _ in range(qty):
                room = None
                if b.status == Booking.Status.CHECKED_IN:
                    pool = rooms_by[(b.property_id, cat_id)]
                    if pool:
                        if pool[0].category.sold_per_bed:
                            room = pool[0]
                        else:
                            room = pool[next_room[(b.property_id, cat_id)] % len(pool)]
                            next_room[(b.property_id, cat_id)] += 1
                        occupied.add(room.id)
                elif b.status == Booking.Status.CHECKED_OUT and b.check_out == today:
                    pool = rooms_by[(b.property_id, cat_id)]
                    if pool:
                        dirty.add(pool[(len(dirty) * 7) % len(pool)].id)
                room_rows.append(BookingRoom(booking=b, room_category_id=cat_id, room=room, rate=rate, net_rate=rate))
            # Payments: paid in full at check-out (or by the OTA), an advance for some future stays.
            booked_on = min(today - timedelta(days=rnd.randint(0, 25)), b.check_in - timedelta(days=1))
            if b.status == Booking.Status.CHECKED_OUT and not b.account_id:
                ota = b.source.channel_type == "ota"
                mode = modes["OTA"] if ota else modes[rnd.choice(["CASH", "CASH", "UPI", "CARD"])]
                pays.append(Payment(booking=b, amount=b.total_amount, mode=mode,
                                    reference="" if mode.code == "CASH" else f"TXN{b.pk}",
                                    business_date=booked_on if ota else b.check_out))
            elif b.status in (Booking.Status.CONFIRMED, Booking.Status.CHECKED_IN) and b.source.channel_type == "ota":
                pays.append(Payment(booking=b, amount=b.total_amount, mode=modes["OTA"], reference=f"TXN{b.pk}",
                                    business_date=booked_on))
            elif b.status == Booking.Status.CONFIRMED and rnd.random() < 0.4:
                pays.append(Payment(booking=b, amount=(b.total_amount / 2).quantize(Decimal("1")),
                                    mode=modes["UPI"], reference=f"UPI{b.pk}", business_date=booked_on))
        BookingRoom.objects.bulk_create(room_rows, batch_size=1000)
        Payment.objects.bulk_create(pays, batch_size=1000)
        Room.objects.filter(pk__in=dirty - occupied).update(status=st_vd)
        Room.objects.filter(pk__in=occupied).update(status=st_occ)

        self._billing(today, rnd)
        self._waiting_for_approval(today, guests, rnd)
        self._demo_quota()
        self.stdout.write(self.style.SUCCESS(
            f"Demo bookings loaded: {Booking.objects.count()} bookings, {BookingRoom.objects.count()} room lines."))

    def _billing(self, today, rnd):
        """Receipt numbers, tax invoices and department bills for the demo stays, and a few folio extras."""
        from apps.billing import services as BL
        from apps.finance.models import ChargeHead, InvoiceSeries

        # Receipt and voucher numbers for the demo payments, in date order per guest house.
        fy = BL.financial_year_for(today)
        pays = list(Payment.objects.filter(receipt_no="").select_related("booking__property__org_unit")
                    .order_by("booking__property_id", "business_date", "id"))
        series = {}
        for p in pays:
            doc = "RCP" if p.kind in Payment.MONEY_IN else "RFV"
            key = (p.booking.property_id, doc)
            if key not in series:
                series[key], _ = InvoiceSeries.objects.get_or_create(
                    property=p.booking.property, financial_year=fy, document_type=doc,
                    defaults={"prefix": f"{doc}/{BL.series_code(p.booking.property)}/"})
            s = series[key]
            p.receipt_no = f"{s.prefix}{s.next_number:05d}"
            s.next_number += 1
        Payment.objects.bulk_update(pays, ["receipt_no"], batch_size=1000)
        for s in series.values():
            s.save(update_fields=["next_number"])

        # Tax invoices: every stay billed to a department or company, and everyone who left today.
        modes = {m.code: m for m in PaymentMode.objects.all()}
        accounts_user = User.objects.filter(username="accounts").first()
        done = 0
        stays = (Booking.objects.filter(status=Booking.Status.CHECKED_OUT)
                 .filter(models.Q(account__isnull=False) | models.Q(check_out=today))
                 .select_related("property__org_unit", "property__district__state", "guest", "account",
                                 "guest_category", "meal_plan").order_by("check_out", "id"))
        for b in stays:
            BL.post_stay_charges(b)
            inv = BL.issue_invoice(b, None, day=b.check_out)
            done += 1
            if not b.account_id:
                # The demo payment was the booking estimate; make it match the final bill.
                b.payments.filter(kind="PAYMENT").update(amount=inv.total_amount)
            elif (today - b.check_out).days > 6 and rnd.random() < 0.45:
                paid_on = b.check_out + timedelta(days=rnd.randint(3, (today - b.check_out).days))
                p = BL.record_payment(b, "PAYMENT", inv.total_amount, modes[rnd.choice(["BANK", "CHEQUE"])],
                                      accounts_user, reference=f"UTR{b.pk:08d}",
                                      note=f"{b.account.name} against {inv.number}")
                Payment.objects.filter(pk=p.pk).update(business_date=paid_on)

        # Guests in house at TRH Sukhatal: their room nights, a meal or laundry, a deposit for some.
        fd = User.objects.filter(username="fd.sukhatal").first()
        heads = {h.code: h for h in ChargeHead.objects.filter(code__in=["FOOD", "LAUNDRY", "TAXI"])}
        in_house = Booking.objects.filter(status=Booking.Status.CHECKED_IN, property__org_unit__code="TRH-sukhatal") \
            .select_related("property__org_unit", "guest_category", "meal_plan")
        for i, b in enumerate(in_house):
            BL.post_stay_charges(b, fd)
            if "FOOD" in heads and i % 2 == 0:
                BL.add_charge(b, heads["FOOD"], "Restaurant: dinner", 2, rnd.choice([350, 420, 480]), fd,
                                  day=today - timedelta(days=1) if b.check_in < today else today)
            if "LAUNDRY" in heads and i % 3 == 0:
                BL.add_charge(b, heads["LAUNDRY"], "Laundry: 6 pieces", 6, 40, fd)
            if i % 4 == 1:
                BL.record_payment(b, "DEPOSIT", 2000, modes["CASH"], fd, note="Security deposit at check-in")
        self.stdout.write(f"Demo billing: {done} tax invoices, receipt numbers on {len(pays)} payments.")

    def _demo_quota(self):
        """Keep 2 rooms of TRH Sukhatal's best room type for govt bookings, so the calendar shows a quota."""
        if GovtQuota.objects.exists():
            return
        prop = Property.objects.filter(org_unit__code="TRH-sukhatal").first()
        prc = PropertyRoomCategory.objects.filter(property=prop, is_active=True, count__gte=3,
                                                  room_category__sold_per_bed=False) \
            .select_related("room_category").order_by("room_category__display_order").first() if prop else None
        if prc is None:
            return
        GovtQuota.objects.create(property=prop, room_category=prc.room_category, rooms=2, release_days=2,
                                 note="Demo: kept for govt officers on duty")
        self.stdout.write(f"Demo govt quota: 2 {prc.room_category.short_name} rooms at {prop.name}.")

    def _waiting_for_approval(self, today, guests, rnd):
        """A few bookings at TRH Sukhatal that wait for head office, so the Approvals screen has work."""
        prop = Property.objects.filter(org_unit__code="TRH-sukhatal").first()
        fd = User.objects.filter(username="fd.sukhatal").first()
        pm = User.objects.filter(username="pm.sukhatal").first()
        if not (prop and fd and pm):
            return
        govt_cat = GuestCategory.objects.get(code="GOVT_DUTY")
        public = GuestCategory.objects.get(code="PUBLIC")
        govt_src = BookingSource.objects.get(code="GOVT")
        walkin = BookingSource.objects.get(code="WALKIN")
        types = {t.code: t for t in ApprovalType.objects.all()}
        prc = PropertyRoomCategory.objects.filter(property=prop, is_active=True, count__gt=0,
                                                  room_category__sold_per_bed=False) \
            .select_related("room_category").order_by("room_category__display_order").last()
        if prc is None:
            return
        cat = prc.room_category
        rates = {t.guest_category_id: t.base_rate for t in Tariff.objects.filter(property=prop, room_category=cat,
                                                                                    season=None)}
        for i, (who, gc, src, pct, approval) in enumerate([
            (fd, govt_cat, govt_src, 0, "GOVT"), (fd, govt_cat, govt_src, 0, "GOVT"),
            (pm, public, walkin, 15, "DISCOUNT"),
        ]):
            ci = today + timedelta(days=8 + 3 * i)
            co = ci + timedelta(days=2)
            if availability(prop, ci, co).get(cat.id, {}).get("free", 0) < 1:
                continue
            rate = rates.get(gc.id) or rates.get(public.id)
            room = rate * 2
            disc = (room * pct / 100).quantize(Decimal("0.01"))
            tax = ((room - disc) * tax_rate(rate)).quantize(Decimal("0.01"))
            b = Booking.objects.create(
                property=prop, guest=rnd.choice(guests), guest_category=gc, rate_type=gc.tariff_basis, source=src,
                check_in=ci, check_out=co, adults=2, room_amount=room, discount_amount=disc,
                discount_percent=pct, discount_type=DiscountType.objects.filter(code="MANAGER").first() if pct else None,
                tax_amount=tax, total_amount=room - disc + tax,
                status=Booking.Status.PENDING, created_by=who, updated_by=who,
                requisition_ref=f"REQ/{ci:%Y}/{400 + i}" if approval == "GOVT" else "",
            )
            net = (rate * (100 - pct) / 100).quantize(Decimal("0.01"))
            BookingRoom.objects.create(booking=b, room_category=cat, rate=rate, net_rate=net)
            reason = ("Govt rate for Govt on duty: booker is not govt-rate eligible." if approval == "GOVT"
                      else "Discount 15%: above your limit of 10%.")
            ApprovalRequest.objects.create(booking=b, approval_type=types[approval], reason=reason,
                                           percent=pct or None, requested_by=who)
