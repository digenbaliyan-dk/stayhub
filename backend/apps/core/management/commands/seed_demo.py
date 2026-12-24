"""
Load the starting masters and demo users.

    python manage.py seed_demo                  masters, 49 guest houses and 14 demo users
    python manage.py seed_demo --no-demo-users  the same without demo users (for a live server;
                                                then run create_superadmin)

Safe to run more than once: existing rows are updated, not duplicated. That also puts role rights,
approval limits and tax rates back to the starting values; add --if-empty to leave them alone.
Demo users all get the password in DEMO_PASSWORD (default "StayHub@2026").
Change or deactivate them before real use.
"""

import math
import os
from datetime import date, time
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction

from apps.channels.models import BookingSource, ChannelMarkup, NotificationEvent, NotificationTemplate
from apps.core import seed_data as D
from apps.core.menu import MODULES
from apps.finance.models import (ChargeHead, InvoiceSeries, LedgerMapping, PaymentGateway, PaymentMode, RefundMode,
                                 SacCode, TaxRule)
from apps.geography.models import (Country, District, IdProofType, Language, Nationality, PurposeOfVisit, Salutation,
                                   State)
from apps.guests.models import Account, AccountType, GovtGrade, GuestBlockReason, GuestCategory, ProtocolLevel
from apps.org.models import Cluster, Department, FinancialYear, OrgLevel, OrgUnit, Property
from apps.restaurant.models import DiningTable, MenuCategory, MenuItem
from apps.rooms.models import (Amenity, BedType, HousekeepingTaskType, LinenItem, OutOfOrderReason,
                               PropertyRoomCategory, Room, RoomCategory, RoomStatus)
from apps.system.models import DocumentTemplate, GeneralSetting, IntegrationSetting, OrganisationProfile
from apps.tariffs.models import (BookingRule, CancellationPolicy, CancellationReason, DiscountType, ExtraBedPolicy,
                                 MealPlan, Season, Tariff)
from apps.users.models import (ApprovalLimit, ApprovalType, Module, PasswordPolicy, Role, RolePermission, User)


def upsert(model, lookup: dict, **values):
    obj, _ = model.objects.update_or_create(**lookup, defaults=values)
    return obj


def codes(model, rows, **extra):
    """Upsert simple (code, name) rows."""
    for code, name in rows:
        upsert(model, {"code": code}, name=name, **extra)


class DemoRandom:
    """The same pseudo-random sequence as the demo HTML, so room counts and rates match it."""

    def __init__(self, seed=7):
        self.seed = seed

    def __call__(self):
        self.seed = (self.seed * 16807) % 2147483647
        return self.seed / 2147483647


def js_round(x):
    return math.floor(x + 0.5)


class Command(BaseCommand):
    help = "Load starting masters (49 KMVN guest houses) and demo users."

    def add_arguments(self, parser):
        parser.add_argument("--no-demo-users", action="store_true",
                            help="Load masters and guest houses only, no demo logins (for a live server).")

        parser.add_argument("--if-empty", action="store_true",
                            help="Do nothing when the guest houses are already loaded, so that rights, limits and tax "
                                 "rates changed since then are kept.")

    @transaction.atomic
    def handle(self, *args, **opts):
        if opts["if_empty"] and Property.objects.exists():
            self.stdout.write("Guest houses are already loaded: nothing changed.")
            return
        self.geography()
        self.org()
        self.users_and_roles()
        self.rooms()
        self.guests()
        self.tariffs()
        self.finance()
        self.channels()
        self.system()
        self.restaurant()
        if not opts["no_demo_users"]:
            self.demo_users()
        self.stdout.write(self.style.SUCCESS(
            f"Seed complete: {Property.objects.count()} guest houses, {Room.objects.count()} rooms, "
            f"{User.objects.count()} users."))

    # 1 ---------------------------------------------------------------
    def geography(self):
        india = upsert(Country, {"code": "IN"}, name="India", isd_code="+91", is_foreign=False)
        for code, name, isd in [("NP", "Nepal", "+977"), ("US", "United States", "+1"),
                                ("GB", "United Kingdom", "+44"), ("DE", "Germany", "+49")]:
            upsert(Country, {"code": code}, name=name, isd_code=isd, is_foreign=True)
        self.state = upsert(State, {"code": "05"}, name="Uttarakhand", country=india, gst_state_code="05")
        self.districts = {n: upsert(District, {"code": c}, name=n, state=self.state) for n, c in D.DISTRICTS.items()}
        for code, name, foreign in [("AADHAAR", "Aadhaar", False), ("PASSPORT", "Passport", True),
                                    ("VOTER", "Voter ID", False), ("DL", "Driving licence", False),
                                    ("PAN", "PAN card", False), ("GOVTID", "Govt ID card", False)]:
            upsert(IdProofType, {"code": code}, name=name, is_for_foreigners=foreign,
                   mask_rule="Show last 4 digits" if code == "AADHAAR" else "")
        codes(Nationality, [("IN", "Indian"), ("NP", "Nepali"), ("OTHER", "Other")])
        codes(PurposeOfVisit, [("DUTY", "Official duty"), ("TOURISM", "Tourism"), ("TRANSIT", "Transit"),
                               ("MEDICAL", "Medical")])
        for code, name, g in [("MR", "Mr", "M"), ("MS", "Ms", "F"), ("MRS", "Mrs", "F"), ("DR", "Dr", ""),
                              ("SHRI", "Shri", "M"), ("SMT", "Smt", "F")]:
            upsert(Salutation, {"code": code}, name=name, gender=g)
        codes(Language, [("en", "English"), ("hi", "Hindi")])

    # 2 ---------------------------------------------------------------
    def org(self):
        for no, name, own in [(1, "State HQ", True), (2, "Head office", True), (3, "District / cluster", True),
                              (4, "Guest house", True), (5, "Desk staff", False)]:
            upsert(OrgLevel, {"level_no": no}, name=name, can_own_data=own)
        self.root = upsert(OrgUnit, {"code": "UK"}, name="Uttarakhand Tourism (State HQ)", level=1, parent=None)
        self.ho = upsert(OrgUnit, {"code": "KMVN"}, name="KMVN Head Office, Nainital", level=2, parent=self.root)
        self.clusters, self.props = {}, []
        rnd = DemoRandom()
        self.rand = rnd
        for cl_name, names in D.CLUSTERS.items():
            slug = cl_name.lower().replace(" ", "-")
            unit = upsert(OrgUnit, {"code": f"CL-{slug}"}, name=f"{cl_name} cluster", level=3, parent=self.ho)
            cluster = upsert(Cluster, {"org_unit": unit}, group_by="location")
            cluster.districts.set([self.districts[cl_name]])
            self.clusters[cl_name] = cluster
            for n in names:
                pslug = n.lower().replace(" ", "-")
                punit = upsert(OrgUnit, {"code": f"TRH-{pslug}"}, name=f"TRH {n}", level=4, parent=unit)
                prop = upsert(Property, {"org_unit": punit}, name=f"TRH {n}", short_name=n, cluster=cluster,
                              district=self.districts[cl_name], address=f"TRH {n}, {cl_name} district, Uttarakhand",
                              check_in_time=time(12), check_out_time=time(11))
                prop._big = n in D.BIG
                self.props.append(prop)
        codes(Department, [("RES", "Reservations"), ("ACC", "Accounts"), ("PROT", "Protocol"),
                           ("OPS", "Operations")])
        self.fy = upsert(FinancialYear, {"code": "2026-27"}, name="FY 2026-27", start_date=date(2026, 4, 1),
                         end_date=date(2027, 3, 31), is_open=True)

    # 3 ---------------------------------------------------------------
    def users_and_roles(self):
        for i, (code, name, icon, route) in enumerate(MODULES):
            upsert(Module, {"code": code}, name=name, icon=icon, route=route, display_order=i)
        modules = {m.code: m for m in Module.objects.all()}
        self.roles = {}
        for code, name, level, desc in D.ROLES:
            role = upsert(Role, {"code": code}, name=name, level=level, description=desc)
            self.roles[code] = role
            rights = {m: "FULL" for m in modules} if code == "SA" else D.ROLE_PERMISSIONS.get(code, {})
            for mcode, module in modules.items():
                upsert(RolePermission, {"role": role, "module": module}, access=rights.get(mcode, "NONE"))
        codes(ApprovalType, D.APPROVAL_TYPES)
        for at, role, amount, pct, second in D.APPROVAL_LIMITS:
            upsert(ApprovalLimit, {"approval_type": ApprovalType.objects.get(code=at), "role": self.roles[role]},
                   max_amount=amount, max_percent=pct, needs_second_approver=second)
        if not PasswordPolicy.objects.exists():
            PasswordPolicy.objects.create()

    # 4 ---------------------------------------------------------------
    def rooms(self):
        codes(BedType, [("KING", "King"), ("QUEEN", "Queen"), ("DOUBLE", "Double"), ("SINGLE", "Single"),
                        ("SOFA", "Sofa-cum-bed")])
        amen = {}
        for name in D.AMENITIES:
            code = name.upper().replace(" ", "_").replace("-", "_")[:30]
            amen[name] = upsert(Amenity, {"code": code}, name=name,
                                type="property" if name in {"Parking", "Restaurant", "Garden"} else "room")
        self.cats = {}
        for i, (code, name, short, desc, occ, size, beds, per_bed, lo, hi, feats) in enumerate(D.ROOM_CATEGORIES):
            cat = upsert(RoomCategory, {"code": code}, name=name, short_name=short, description=desc,
                         max_occupancy=occ, size_sqft=size, bed_setup=beds, sold_per_bed=per_bed,
                         display_order=i, min_rate=lo, max_rate=hi)
            cat.amenities.set([amen[f] for f in feats if f in amen])
            self.cats[code] = cat
        for code, name, colour in D.ROOM_STATUSES:
            upsert(RoomStatus, {"code": code}, name=name, colour=colour)
        codes(OutOfOrderReason, [("PLUMB", "Plumbing"), ("ELEC", "Electrical"), ("HEATER", "Heater or geyser"),
                                 ("FURN", "Furniture"), ("DEEP", "Deep cleaning"), ("OTHER", "Other")])
        for code, name, mins in D.HK_TASK_TYPES:
            upsert(HousekeepingTaskType, {"code": code}, name=name, standard_minutes=mins)
        for code, name, kind, unit, per_room in D.LINEN_ITEMS:
            upsert(LinenItem, {"code": code}, name=name, kind=kind, unit=unit, per_room=per_room)

        # Room counts and public rates per property, generated exactly like the demo.
        vc = RoomStatus.objects.get(code="VC")
        rnd = self.rand
        self.rates = {}
        cat_rows = {c[0]: c for c in D.ROOM_CATEGORIES}
        for prop in self.props:
            base = 1.2 if prop._big else 1
            rooms = {}

            def add(k, lo, hi):
                c = cat_rows[k]
                total = js_round((lo + rnd() * (hi - lo)) * (1 if k == "DRM" else base))
                step = 50 if k == "DRM" else 100
                rate = js_round((c[8] + rnd() * (c[9] - c[8])) * (1 if k == "DRM" else base) / step) * step
                rooms[k] = (total, rate)

            if prop._big or rnd() < .35:
                add("SDX", 3, 6)
            if (rnd() < .7) if prop._big else (rnd() < .25):
                add("FS", 1, 3)
            if rnd() < .3:
                add("CTG", 2, 5)
            add("DLX", 4, 10)
            add("STD", 5, 12)
            if rnd() < .55:
                add("DRM", 10, 22)
            for _ in rooms:  # the demo draws one number per category for "rooms sold"; keep the sequence aligned
                rnd()
            self.rates[prop.id] = {}
            room_no = 101
            for k, (total, rate) in rooms.items():
                upsert(PropertyRoomCategory, {"property": prop, "room_category": self.cats[k]}, count=total)
                self.rates[prop.id][k] = rate
                if k == "DRM":
                    upsert(Room, {"property": prop, "room_no": "DORM"}, category=self.cats[k], beds=total, status=vc)
                    continue
                for _ in range(total):
                    upsert(Room, {"property": prop, "room_no": str(room_no)}, category=self.cats[k],
                           beds=self.cats[k].max_occupancy, status=vc)
                    room_no += 1

    # 5 ---------------------------------------------------------------
    def guests(self):
        for code, name, needs_id, needs_req, basis in D.GUEST_CATEGORIES:
            upsert(GuestCategory, {"code": code}, name=name, needs_id=needs_id, needs_requisition=needs_req,
                   tariff_basis=basis)
        codes(ProtocolLevel, [("STATE", "State guest"), ("VVIP", "VVIP"), ("VIP", "VIP"), ("NORMAL", "Normal")])
        for code, name, ex, cats, nights in [
            ("G-A", "Group A officers", "Secretary, Director, District Magistrate", ["SDX", "FS", "DLX"], 5),
            ("G-B", "Group B officers", "Deputy Secretary, SDM", ["DLX", "STD"], 3),
            ("G-C", "Group C staff", "Assistant, clerk", ["STD", "DRM"], 2),
        ]:
            g = upsert(GovtGrade, {"code": code}, name=name, designation_examples=ex, max_nights=nights,
                       approver_role=self.roles["PC"])
            g.allowed_room_categories.set([self.cats[c] for c in cats])
        codes(AccountType, [("GOVT", "Government"), ("CORP", "Corporate"), ("AGENT", "Travel agent")])
        govt = AccountType.objects.get(code="GOVT")
        # Sample departments that can be billed (bill-to at check-out). Replace with the real list.
        for code, name, grade in [("DEPT-TOURISM", "Tourism Department, Uttarakhand", "G-A"),
                                  ("DEPT-PWD", "Public Works Department", "G-B"),
                                  ("DEPT-DM-NTL", "District Administration, Nainital", "G-B")]:
            upsert(Account, {"code": code}, name=name, type=govt, govt_grade=GovtGrade.objects.get(code=grade),
                   payment_terms_days=30)
        codes(GuestBlockReason, D.BLOCK_REASONS)

    # 6 ---------------------------------------------------------------
    def tariffs(self):
        upsert(Season, {"code": "PEAK-SUMMER"}, name="Peak summer", kind="peak", start_date=date(2027, 4, 15),
               end_date=date(2027, 6, 30))
        upsert(Season, {"code": "PEAK-WINTER"}, name="Peak winter holidays", kind="peak",
               start_date=date(2026, 12, 20), end_date=date(2027, 1, 5))
        for code, name, inc, pp, on in [("EP", "Room only", "Stay only", 0, True),
                                        ("CP", "With breakfast", "Breakfast", 250, True),
                                        ("MAP", "Breakfast + dinner", "Breakfast and dinner", 600, True),
                                        ("AP", "All meals", "Breakfast, lunch and dinner", 950, False)]:
            upsert(MealPlan, {"code": code}, name=name, inclusions=inc, price_per_person=pp, offered=on)
        public = GuestCategory.objects.get(code="PUBLIC")
        govt = GuestCategory.objects.get(code="GOVT_DUTY")
        for prop in self.props:
            for k, rate in self.rates[prop.id].items():
                upsert(Tariff, {"property": prop, "room_category": self.cats[k], "guest_category": public,
                                "season": None}, base_rate=rate, extra_adult=500 if k != "DRM" else 0)
                # Govt rate: a starting assumption of 50% of public, for the department to confirm.
                upsert(Tariff, {"property": prop, "room_category": self.cats[k], "guest_category": govt,
                                "season": None}, base_rate=Decimal(rate) / 2)
        if not ExtraBedPolicy.objects.filter(property=None).exists():
            ExtraBedPolicy.objects.create()
        if not BookingRule.objects.filter(property=None).exists():
            BookingRule.objects.create()
        for code, name, pct, mx, appr in [("SENIOR", "Senior citizen", 10, 10, False),
                                          ("LONGSTAY", "Long stay (5+ nights)", 15, 15, False),
                                          ("PROMO", "Promo code", 0, 25, False),
                                          ("MANAGER", "Manager discount", 0, 20, True)]:
            upsert(DiscountType, {"code": code}, name=name, value=pct, max_percent=mx, needs_approval=appr)
        upsert(CancellationPolicy, {"code": "DEFAULT"}, name="Default: free cancellation up to 7 days",
               slabs=[{"days_before": 7, "refund_percent": 100}, {"days_before": 2, "refund_percent": 50},
                      {"days_before": 0, "refund_percent": 0}])
        for code, name, full in [("GUEST", "Guest asked", False), ("NOSHOW", "No-show", False),
                                 ("DUP", "Duplicate booking", True), ("PROPERTY", "Property issue", True)]:
            upsert(CancellationReason, {"code": code}, name=name, full_refund=full)

    # 7 ---------------------------------------------------------------
    def finance(self):
        sac = upsert(SacCode, {"code": "9963"}, name="Accommodation, food and beverage services")
        upsert(SacCode, {"code": "9985"}, name="Support services")
        rules = {}
        for code, name, typ, lo, hi, half in [("ROOM-5", "Room up to Rs 7,500", "room", 0, 7500, 2.5),
                                              ("ROOM-18", "Room above Rs 7,500", "room", 7500.01, None, 9),
                                              ("FOOD-5", "Food", "food", 0, None, 2.5),
                                              ("OTHER-18", "Other services", "other", 0, None, 9)]:
            rules[code] = upsert(TaxRule, {"code": code}, name=name, charge_type=typ, tariff_from=lo, tariff_to=hi,
                                 cgst_percent=half, sgst_percent=half, igst_percent=half * 2)
        heads = {}
        for code, name, rule in [("ROOM", "Room", "ROOM-5"), ("EXTRABED", "Extra bed", "ROOM-5"),
                                 ("FOOD", "Food", "FOOD-5"), ("LAUNDRY", "Laundry", "OTHER-18"),
                                 ("TAXI", "Taxi", "OTHER-18"), ("DAMAGE", "Damage", "OTHER-18"),
                                 ("LATECO", "Late checkout", "ROOM-5")]:
            heads[code] = upsert(ChargeHead, {"code": code}, name=name, sac=sac, tax_rule=rules[rule],
                                 revenue_ledger=f"{name} revenue")
        modes = {}
        for code, name, ref in [("CASH", "Cash", False), ("UPI", "UPI", True), ("CARD", "Card", True),
                                ("BANK", "Bank transfer", True), ("BILLTO", "Bill to company or department", False),
                                ("CHEQUE", "Cheque", True), ("OTA", "Through OTA", True),
                                ("ONLINE", "Online (payment gateway)", True)]:
            modes[code] = upsert(PaymentMode, {"code": code}, name=name, needs_reference=ref,
                                 settles_same_day=code in {"CASH", "UPI", "CARD"})
        codes(RefundMode, [("ORIGINAL", "Original payment"), ("BANK", "Bank transfer"), ("CASH", "Cash"),
                           ("OTA", "Through OTA")])
        upsert(PaymentGateway, {"code": "CENTRAL"}, name="Central gateway (head office)", provider="razorpay",
               mode="central", key_reference="PAYMENT_GATEWAY_KEY")
        # Ledger names are kept once made: Accounts matches them to the names in Tally.
        for head in heads.values():
            LedgerMapping.objects.get_or_create(charge_head=head, defaults={
                "tally_ledger": f"{head.name} Income", "tally_group": "Sales Accounts"})
        groups = {"CASH": "Cash-in-Hand", "OTA": "Sundry Debtors", "BILLTO": "Sundry Debtors"}
        for code, mode in modes.items():
            LedgerMapping.objects.get_or_create(payment_mode=mode, defaults={
                "tally_ledger": f"{mode.name} Account", "tally_group": groups.get(code, "Bank Accounts"),
                "per_property": code == "CASH"})
        # GST rule 46: an invoice number has at most 16 characters, unique in the financial year.
        # INV/SUKHAT/00001 = tax invoice, RCP receipt, CRN credit note, RFV refund voucher.
        for prop in self.props:
            short = prop.org_unit.code.replace("TRH-", "").replace("-", "")[:6].upper()
            for doc in ("INV", "RCP", "CRN", "RFV"):
                series = InvoiceSeries.objects.filter(property=prop, financial_year=self.fy, document_type=doc).first()
                if series is None or series.next_number == 1:  # never renumber a series in use
                    upsert(InvoiceSeries, {"property": prop, "financial_year": self.fy, "document_type": doc},
                           prefix=f"{doc}/{short}/")

    # 9 ---------------------------------------------------------------
    def channels(self):
        for code, name, typ, comm, collects, colour in D.BOOKING_SOURCES:
            src = upsert(BookingSource, {"code": code}, name=name, channel_type=typ, commission_percent=comm,
                         collects_payment=collects, colour=colour)
            if typ == "ota":
                upsert(ChannelMarkup, {"channel": src}, markup_percent=10, min_percent=-15, max_percent=15)
        events = [("BOOKED", "Booking confirmed"), ("ALLOTTED", "Allotment issued"), ("PAID", "Payment received"),
                  ("CHECKIN", "Check-in"), ("CHECKOUT", "Checkout"), ("CANCELLED", "Cancellation"),
                  ("APPROVAL", "Approval pending"), ("OVERDUE", "Overdue dues")]
        for code, name in events:
            ev = upsert(NotificationEvent, {"code": code}, name=name)
            upsert(NotificationTemplate, {"event": ev, "channel": "sms", "language": "en"},
                   body=f"{name}: {{booking_no}} at {{property}}. KMVN StayHub")

    # 10 --------------------------------------------------------------
    def system(self):
        if not OrganisationProfile.objects.exists():
            OrganisationProfile.objects.create(
                legal_name="Kumaon Mandal Vikas Nigam Ltd", head_office_address="Nainital, Uttarakhand",
                invoice_footer="Thank you for staying with us. Visit again.")
        for key, value, typ, desc in [("default_check_in", "12:00", "time", "Default check-in time"),
                                      ("default_check_out", "11:00", "time", "Default check-out time"),
                                      ("currency", "INR", "str", "Currency"),
                                      ("invoice_prefix", "INV-", "str", "Default invoice prefix"),
                                      ("business_date_rule", "night_audit", "str",
                                       "Business date changes at night audit")]:
            upsert(GeneralSetting, {"key": key}, value=value, value_type=typ, description=desc,
                   property_overridable=key.startswith("default_"))
        for key, value, desc in D.NIGHT_AUDIT_SETTINGS:  # kept if the Super admin has changed them
            GeneralSetting.objects.get_or_create(key=key, defaults={"value": value, "value_type": "time",
                                                                    "description": desc})
        GeneralSetting.objects.get_or_create(key="guest_vip_spend", defaults={
            "value": "40000", "value_type": "int",
            "description": "Guests who spent this much (Rs) are listed with the VIPs. 0 = only those marked VIP"})
        for key, value, desc in D.FEEDBACK_SETTINGS:
            GeneralSetting.objects.get_or_create(key=key, defaults={"value": value, "description": desc})
        for kind in ["sms", "whatsapp", "email", "tally", "state_accounts", "channel_manager"]:
            IntegrationSetting.objects.get_or_create(kind=kind, defaults={"is_active": False})
        for code, name, typ in [("INV-EN", "Tax invoice", "invoice"), ("RCP-EN", "Receipt", "receipt"),
                                ("ALLOT-EN", "Allotment letter", "allotment"), ("GRC-EN", "Guest registration card",
                                                                                 "grc"),
                                ("FORMB-EN", "Form B", "form_b"), ("FORMC-EN", "Form C draft", "form_c")]:
            upsert(DocumentTemplate, {"code": code}, name=name, type=typ)

    # restaurant --------------------------------------------------------
    def restaurant(self):
        """Standard menu and tables. Only added when missing, so prices head office has set are kept."""
        for c, (code, name, items) in enumerate(D.MENU):
            cat, _ = MenuCategory.objects.get_or_create(code=code, defaults={"name": name, "display_order": c})
            for i, (item, price, veg) in enumerate(items):
                MenuItem.objects.get_or_create(property=None, name=item, defaults={
                    "category": cat, "price": price, "is_veg": veg, "display_order": i})
        have = set(DiningTable.objects.values_list("property_id", flat=True))
        DiningTable.objects.bulk_create([
            DiningTable(property=p, name=str(n), display_order=n)
            for p in self.props if p.id not in have for n in range(1, D.TABLES_PER_PROPERTY + 1)])

    # users -----------------------------------------------------------
    def demo_users(self):
        pw = os.environ.get("DEMO_PASSWORD", "StayHub@2026")
        sukhatal = OrgUnit.objects.get(code="TRH-sukhatal")
        nainital = OrgUnit.objects.get(code="CL-nainital")
        almora = OrgUnit.objects.get(code="CL-almora")
        rows = [
            ("superadmin", "Super", "Admin", "SA", self.root, True),
            ("state.reservations", "State", "Reservations", "SR", self.root, True),
            ("ho.admin", "Head Office", "Admin", "HOA", self.ho, True),
            ("accounts", "Accounts", "Officer", "ACC", self.ho, True),
            ("protocol", "Protocol", "Cell", "PC", self.ho, False),
            ("reservation.centre", "Reservation", "Centre", "RC", self.ho, False),
            ("clm.nainital", "Cluster Manager", "Nainital", "CLM", nainital, True),
            ("clm.almora", "Cluster Manager", "Almora", "CLM", almora, True),
            ("pm.sukhatal", "Manager", "TRH Sukhatal", "PM", sukhatal, True),
            ("fd.sukhatal", "Front Desk", "TRH Sukhatal", "FD", sukhatal, False),
            ("hk.sukhatal", "Housekeeping", "TRH Sukhatal", "HK", sukhatal, False),
            ("hk2.sukhatal", "Housekeeping 2", "TRH Sukhatal", "HK", sukhatal, False),
            ("hks.sukhatal", "HK Supervisor", "TRH Sukhatal", "HKS", sukhatal, False),
            ("rs.sukhatal", "Restaurant", "TRH Sukhatal", "RST", sukhatal, False),
        ]
        for username, first, last, role, unit, staff in rows:
            user, created = User.objects.get_or_create(username=username)
            user.first_name, user.last_name = first, last
            user.role, user.org_unit = self.roles[role], unit
            user.is_staff = staff  # may open Django admin (still limited by role and scope)
            user.is_superuser = role == "SA"
            user.govt_rate_eligible = role in {"SA", "SR", "PC"}
            if created:
                user.set_password(pw)
            user.save()
        User.objects.get(username="protocol").approval_rights.set(ApprovalType.objects.filter(code="GOVT"))
        User.objects.get(username="ho.admin").approval_rights.set(ApprovalType.objects.all())
        Cluster.objects.filter(org_unit=nainital).update(manager=User.objects.get(username="clm.nainital"))
        Cluster.objects.filter(org_unit=almora).update(manager=User.objects.get(username="clm.almora"))
