"""
Billing rules: folio charges and their GST, document numbers, invoices, payments, deposits,
refunds, the payment gateway choice, department credit and the daily cash report.

Kept apart from the API so the rules can be tested and reused (night audit, exports).
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.bookings import services as BS
from apps.bookings.models import ApprovalRequest, Booking, Payment
from apps.finance.models import BankAccount, ChargeHead, InvoiceSeries, PaymentGateway, PaymentMode, TaxRule
from apps.nightaudit.dates import posting_date
from apps.org.models import FinancialYear
from apps.system.models import OrganisationProfile

from .models import FolioCharge, GatewayOrder, Invoice, InvoiceLine

ZERO = Decimal("0.00")
CENT = Decimal("0.01")
# A balance smaller than this (paise left from rounding GST) counts as settled.
SETTLED = Decimal("0.99")


def money(x) -> Decimal:
    return Decimal(x or 0).quantize(CENT, rounding=ROUND_HALF_UP)


# -- GST ------------------------------------------------------------------------------------------

def gst_percent(head: ChargeHead, unit_rate: Decimal) -> tuple[Decimal, Decimal]:
    """(CGST %, SGST %) for one unit of ``head`` at ``unit_rate``.

    A room-type tax rule is a slab by tariff (e.g. 5% up to Rs 7,500 a night, 18% above), so the slab
    is picked by the rate. Any other rule (food, laundry...) applies as it is.
    Hotel stays are taxed where the guest house is (IGST Act s.12(3)), so it is always CGST + SGST.
    """
    rule = head.tax_rule
    if rule is None:
        return ZERO, ZERO
    if rule.charge_type == "room":
        for r in TaxRule.objects.filter(charge_type="room", is_active=True).order_by("tariff_from"):
            if unit_rate >= r.tariff_from and (r.tariff_to is None or unit_rate <= r.tariff_to):
                return r.cgst_percent, r.sgst_percent
        return ZERO, ZERO
    return rule.cgst_percent, rule.sgst_percent


def _fill_tax(c: FolioCharge, per_unit: bool = False) -> FolioCharge:
    c.amount = money(c.quantity * c.rate)
    c.cgst_percent, c.sgst_percent = gst_percent(c.charge_head, c.rate)
    pct = c.cgst_percent + c.sgst_percent
    # Room nights are taxed per room per night (as the booking quote does), the rest on the line amount.
    tax = money(c.rate * pct / 100) * c.quantity if per_unit else money(c.amount * pct / 100)
    tax = money(tax)
    if pct:
        c.cgst_amount = money(tax * c.cgst_percent / pct)
        c.sgst_amount = tax - c.cgst_amount
    else:
        c.cgst_amount = c.sgst_amount = ZERO
    c.total = c.amount + tax
    c.sac = c.charge_head.sac.code if c.charge_head.sac_id else ""
    return c


def _head(code: str) -> ChargeHead:
    head = ChargeHead.objects.filter(code=code, is_active=True).select_related("sac", "tax_rule").first()
    if head is None:
        raise ValidationError({"detail": f"The charge head {code} is missing. Ask head office to add it "
                                         "(Masters > Taxes and payments > Charge heads)."})
    return head


# -- Folio --------------------------------------------------------------------------------------------

def post_stay_charges(b: Booking, user=None, nights: list[date] | None = None) -> list[FolioCharge]:
    """
    Post the booked stay to the folio: one room charge per room type per night, extra adults, meals.
    Done once per stay. ``nights`` adds only those nights, for a guest who stays longer.
    """
    if nights is None and b.charges.filter(source=FolioCharge.Source.STAY).exists():
        return []
    room, extra, food = _head("ROOM"), None, None
    nights = nights or BS.nights_between(b.check_in, b.check_out)
    first = nights[0] if nights else b.check_in
    disc = Decimal(b.discount_percent or 0)
    by_cat: dict[int, int] = defaultdict(int)
    cats = {}
    for ln in b.rooms.select_related("room_category"):
        by_cat[ln.room_category_id] += 1
        cats[ln.room_category_id] = ln.room_category
    rooms_of = defaultdict(list)
    for ln in b.rooms.exclude(room=None).select_related("room"):
        rooms_of[ln.room_category_id].append(ln.room.room_no)
    out = []
    capacity, extra_rate = 0, ZERO
    for cat_id, qty in by_cat.items():
        cat = cats[cat_id]
        capacity += (1 if cat.sold_per_bed else cat.max_occupancy) * qty
        tariffs = BS._tariffs(b.property, cat, b.guest_category, b.rate_type)
        nos = ", ".join(sorted(rooms_of.get(cat_id, [])))
        for night in nights:
            t = BS._pick(tariffs, night)
            base = ZERO if (t is None or b.rate_type == "free") else t.base_rate
            if t is not None and b.rate_type != "free":
                extra_rate = max(extra_rate, t.extra_adult)
            net = money(base * (100 - disc) / 100)
            unit = "bed" if cat.sold_per_bed else "room"
            what = f"{cat.short_name} {unit}{'s' if qty > 1 else ''}" + (f" {nos}" if nos else "")
            desc = f"Room charge: {what}, night of {night:%d %b}" + (f" (after {disc:g}% discount)" if disc else "")
            out.append(_fill_tax(FolioCharge(booking=b, date=night, charge_head=room, description=desc[:200],
                                             quantity=qty, rate=net, source=FolioCharge.Source.STAY, posted_by=user),
                                 per_unit=True))
    extra_adults = max(0, b.adults - capacity)
    if extra_adults and extra_rate and nights:
        extra = ChargeHead.objects.filter(code="EXTRABED", is_active=True).select_related("sac", "tax_rule").first() \
            or room
        c = FolioCharge(booking=b, date=first, charge_head=extra, source=FolioCharge.Source.STAY, posted_by=user,
                        description=f"Extra adults: {extra_adults} x {len(nights)} night{'s' if len(nights) > 1 else ''}",
                        quantity=extra_adults * len(nights), rate=extra_rate)
        _fill_tax(c)
        # The booking quote taxes extra adults at the room slab of the extra-adult rate.
        out.append(c)
    if b.meal_plan_id and b.rate_type != "free" and nights:
        food = _head("FOOD")
        persons = b.adults + b.children
        out.append(_fill_tax(FolioCharge(
            booking=b, date=first, charge_head=food, source=FolioCharge.Source.STAY, posted_by=user,
            description=f"Meals: {b.meal_plan.name}, {persons} person{'s' if persons > 1 else ''} x {len(nights)} "
                        f"night{'s' if len(nights) > 1 else ''}",
            quantity=persons * len(nights), rate=b.meal_plan.price_per_person)))
    FolioCharge.objects.bulk_create(out)
    return out


def ensure_stay_charges(b: Booking) -> None:
    """Guests already in house (or gone) before billing existed get their room nights posted once."""
    if b.status in (Booking.Status.CHECKED_IN, Booking.Status.CHECKED_OUT) and \
            not b.charges.filter(source=FolioCharge.Source.STAY).exists() and \
            not b.invoices.filter(doc_type="INV").exists():
        post_stay_charges(b)


def active_invoice(b: Booking) -> Invoice | None:
    return b.invoices.filter(doc_type="INV", status=Invoice.Status.ISSUED).first()


def add_charge(b: Booking, head: ChargeHead, description: str, quantity, rate, user, day=None,
               source: str = FolioCharge.Source.DESK) -> FolioCharge:
    if b.status != Booking.Status.CHECKED_IN:
        raise ValidationError({"detail": "Charges go on the folio while the guest is checked in."})
    if active_invoice(b):
        raise ValidationError({"detail": "The invoice is already issued. Ask Accounts to cancel it first."})
    c = FolioCharge(booking=b, date=day or posting_date(b.property), charge_head=head,
                    description=(description or head.name)[:200], quantity=Decimal(quantity), rate=money(rate),
                    source=source, posted_by=user)
    _fill_tax(c)
    c.save()
    return c


def void_charge(c: FolioCharge, user, reason: str) -> FolioCharge:
    if c.is_void:
        raise ValidationError({"detail": "This charge is already void."})
    if c.invoice_id and c.invoice.status == Invoice.Status.ISSUED:
        raise ValidationError({"detail": "This charge is on an issued invoice. Ask Accounts to cancel the invoice."})
    if not reason:
        raise ValidationError({"reason": "Say why the charge is removed."})
    c.is_void, c.void_reason, c.voided_by, c.voided_at = True, reason[:200], user, timezone.now()
    c.save(update_fields=["is_void", "void_reason", "voided_by", "voided_at"])
    return c


# -- Numbers -------------------------------------------------------------------------------------------

def financial_year_for(day: date) -> FinancialYear:
    fy = FinancialYear.objects.filter(start_date__lte=day, end_date__gte=day).first()
    if fy is None:  # Indian financial year: 1 April to 31 March
        start = date(day.year if day.month >= 4 else day.year - 1, 4, 1)
        code = f"{start.year}-{str(start.year + 1)[2:]}"
        fy, _ = FinancialYear.objects.get_or_create(
            code=code, defaults={"name": f"FY {code}", "start_date": start,
                                 "end_date": date(start.year + 1, 3, 31)})
    return fy


def series_code(prop) -> str:
    return prop.org_unit.code.replace("TRH-", "").replace("-", "")[:6].upper()


def next_number(prop, doc_type: str, day: date) -> tuple[str, FinancialYear]:
    """Next number of a document series for one guest house, e.g. INV/SUKHAT/00012 (at most 16 characters)."""
    fy = financial_year_for(day)
    s, _ = InvoiceSeries.objects.get_or_create(property=prop, financial_year=fy, document_type=doc_type,
                                               defaults={"prefix": f"{doc_type}/{series_code(prop)}/"})
    s = InvoiceSeries.objects.select_for_update().get(pk=s.pk)
    no = f"{s.prefix}{s.next_number:05d}"
    s.next_number += 1
    s.save(update_fields=["next_number", "updated_at"])
    return no, fy


# -- Payments -------------------------------------------------------------------------------------------

def settlement_account(prop, mode: PaymentMode) -> BankAccount | None:
    """Where non-cash money goes: the guest house's own account for this mode, else a head office account."""
    if mode.code == "CASH":
        return None
    for qs in (BankAccount.objects.filter(property=prop), BankAccount.objects.filter(property=None)):
        acc = qs.filter(is_active=True, payment_modes=mode).first()
        if acc:
            return acc
    return None


def record_payment(b: Booking, kind: str, amount, mode: PaymentMode, user, reference: str = "", note: str = "",
                   adjustment: bool = False, bank_account: BankAccount | None = None) -> Payment:
    amount = money(amount)
    if amount <= 0:
        raise ValidationError({"amount": "The amount must be more than zero."})
    day = posting_date(b.property)
    doc = "RCP" if kind in Payment.MONEY_IN else "RFV"
    no, _ = next_number(b.property, doc, day)
    return Payment.objects.create(
        booking=b, kind=kind, amount=amount, mode=mode, reference=reference[:80], note=note[:200],
        adjustment=adjustment, receipt_no=no, business_date=day, received_by=user,
        bank_account=bank_account if bank_account is not None else settlement_account(b.property, mode))


def deposit_modes(b: Booking) -> list[tuple[PaymentMode, Decimal]]:
    """Deposit still held, by the mode it was taken in."""
    held: dict[int, Decimal] = defaultdict(Decimal)
    modes = {}
    for p in b.payments.filter(kind__in=["DEPOSIT", "DEP_RET"]).select_related("mode"):
        held[p.mode_id] += p.amount if p.kind == "DEPOSIT" else -p.amount
        modes[p.mode_id] = p.mode
    return [(modes[k], v) for k, v in held.items() if v > 0]


def return_deposit(b: Booking, user, adjust: bool) -> Decimal:
    """Give back the whole security deposit, or move it onto the bill (up to the balance; the rest is returned)."""
    moved = ZERO
    for mode, held in deposit_modes(b):
        take = min(held, max(ZERO, b.balance)) if adjust else ZERO
        if take > 0:
            record_payment(b, "DEP_RET", take, mode, user, reference="Moved to bill", adjustment=True,
                           note="Security deposit adjusted against the bill")
            record_payment(b, "PAYMENT", take, mode, user, reference="From security deposit", adjustment=True,
                           note="Security deposit adjusted against the bill")
            moved += take
        if held - take > 0:
            record_payment(b, "DEP_RET", held - take, mode, user, note="Security deposit returned")
    return moved


def refund(b: Booking, amount, mode: PaymentMode, user, reason: str) -> tuple[Payment | None, ApprovalRequest | None]:
    """Pay back money paid over the bill. Above the user's refund limit it waits for approval."""
    amount = money(amount)
    over = -b.balance
    if amount <= 0:
        raise ValidationError({"amount": "The amount must be more than zero."})
    if amount > over:
        raise ValidationError({"amount": f"Only Rs {max(over, ZERO):,.2f} has been paid over the bill."})
    if not reason:
        raise ValidationError({"reason": "Say why the money is refunded."})
    limit = BS.own_refund_limit(user)
    if limit is None or amount <= limit:
        return record_payment(b, "REFUND", amount, mode, user, note=reason), None
    BS.create_approvals(b, user, [{"type": "REFUND", "amount": amount, "percent": None,
                                   "reason": f"Refund Rs {amount:,.0f} paid over the bill ({reason}): above your "
                                             f"limit of Rs {limit:,.0f}."}])
    b.refund_amount, b.refund_status = amount, "PENDING"
    b.save(update_fields=["refund_amount", "refund_status", "updated_at"])
    return None, b.approvals.order_by("-id").first()


# -- Payment gateway (placeholder) -------------------------------------------------------------------

def gateway_for(prop) -> PaymentGateway | None:
    """The guest house's own gateway if the Super admin set one up, else the central gateway."""
    own = PaymentGateway.objects.filter(is_active=True, mode="property", properties=prop).first()
    return own or PaymentGateway.objects.filter(is_active=True, mode="central").first()


def start_gateway_order(b: Booking, amount, kind: str, user) -> GatewayOrder:
    gw = gateway_for(b.property)
    if gw is None:
        raise ValidationError({"detail": "No payment gateway is set up. The Super admin adds one under Masters "
                                         "(Payment gateways): central, or one for this guest house."})
    amount = money(amount)
    if amount <= 0:
        raise ValidationError({"amount": "The amount must be more than zero."})
    o = GatewayOrder.objects.create(booking=b, gateway=gw, amount=amount, kind=kind, created_by=user)
    o.order_ref = f"SH{timezone.localdate():%y%m%d}{o.pk:06d}"
    o.save(update_fields=["order_ref"])
    return o


def finish_gateway_order(o: GatewayOrder, paid: bool, txn: str, user) -> GatewayOrder:
    if o.status != GatewayOrder.Status.CREATED:
        raise ValidationError({"detail": f"This order is already {o.get_status_display().lower()}."})
    if paid:
        if not txn:
            raise ValidationError({"gateway_txn": "Enter the gateway's transaction id."})
        mode = PaymentMode.objects.filter(code="ONLINE").first() or PaymentMode.objects.get(code="CARD")
        o.payment = record_payment(o.booking, o.kind, o.amount, mode, user, reference=txn,
                                   note=f"{o.gateway.name} order {o.order_ref}",
                                   bank_account=o.gateway.settlement_account)
        o.status, o.gateway_txn = GatewayOrder.Status.PAID, txn[:80]
    else:
        o.status = GatewayOrder.Status.FAILED
    o.save()
    return o


# -- Invoices ---------------------------------------------------------------------------------------------

def _seller(prop) -> tuple[str, str, str, str, str]:
    org = OrganisationProfile.objects.filter(is_active=True).first()
    name = org.legal_name if org else "Guest house"
    addr = prop.address.strip()
    address = addr if addr.lower().startswith(prop.name.lower()) else ", ".join(x for x in [prop.name, addr] if x)
    state = prop.district.state if prop.district_id else None
    return (name, address, prop.gstin or (org.gstin if org else ""),
            state.name if state else "", state.gst_state_code if state else "")


@transaction.atomic
def issue_invoice(b: Booking, user, day: date | None = None) -> Invoice:
    if b.status not in (Booking.Status.CHECKED_IN, Booking.Status.CHECKED_OUT):
        raise ValidationError({"detail": "An invoice is made when the guest checks out."})
    if active_invoice(b):
        raise ValidationError({"detail": "This stay already has an invoice."})
    ensure_stay_charges(b)
    charges = list(b.charges.filter(is_void=False, invoice=None).select_related("charge_head"))
    if not charges:
        raise ValidationError({"detail": "There is nothing on the folio to bill."})
    counts_on = day or posting_date(b.property)
    day = day or timezone.localdate()  # a tax invoice carries the real date, whatever the business date
    no, fy = next_number(b.property, "INV", day)
    seller, address, gstin, pos, pos_code = _seller(b.property)
    acc = b.account
    rooms = sorted({ln.room.room_no for ln in b.rooms.exclude(room=None).select_related("room")})
    inv = Invoice.objects.create(
        property=b.property, booking=b, doc_type="INV", number=no, financial_year=fy, date=day,
        business_date=counts_on, seller_name=seller, seller_address=address, seller_gstin=gstin, place_of_supply=pos,
        place_of_supply_code=pos_code, bill_to="account" if acc else "guest", account=acc,
        buyer_name=acc.name if acc else b.guest.full_name,
        buyer_address=(acc.billing_address if acc else ", ".join(x for x in [b.guest.address, b.guest.city] if x)),
        buyer_gstin=acc.gstin if acc else "", guest_name=b.guest.full_name,
        stay=(f"Room{'s' if len(rooms) > 1 else ''} {', '.join(rooms)} · " if rooms else "")
        + f"{b.check_in:%d %b} to {b.check_out:%d %b %Y}",
        due_date=day + timedelta(days=acc.payment_terms_days) if acc else None,
        taxable_amount=sum((c.amount for c in charges), ZERO), cgst_amount=sum((c.cgst_amount for c in charges), ZERO),
        sgst_amount=sum((c.sgst_amount for c in charges), ZERO), total_amount=sum((c.total for c in charges), ZERO),
        created_by=user)
    InvoiceLine.objects.bulk_create([
        InvoiceLine(invoice=inv, date=c.date, description=c.description, sac=c.sac, quantity=c.quantity, rate=c.rate,
                    taxable_amount=c.amount, cgst_percent=c.cgst_percent, cgst_amount=c.cgst_amount,
                    sgst_percent=c.sgst_percent, sgst_amount=c.sgst_amount, total=c.total)
        for c in charges])
    FolioCharge.objects.filter(pk__in=[c.pk for c in charges]).update(invoice=inv)
    return inv


@transaction.atomic
def cancel_invoice(inv: Invoice, user, reason: str) -> Invoice:
    """Cancel an issued invoice with a credit note. Its charges go back on the folio for a new invoice."""
    if inv.doc_type != "INV" or inv.status != Invoice.Status.ISSUED:
        raise ValidationError({"detail": "Only an issued tax invoice can be cancelled."})
    if not reason:
        raise ValidationError({"reason": "Say why the invoice is cancelled."})
    day = timezone.localdate()
    no, fy = next_number(inv.property, "CRN", day)
    crn = Invoice.objects.create(
        **{f.name: getattr(inv, f.name) for f in Invoice._meta.concrete_fields
           if f.name not in ("id", "number", "financial_year", "date", "business_date", "doc_type", "status", "cancels",
                             "cancel_reason", "created_by", "created_at", "due_date")},
        doc_type="CRN", number=no, financial_year=fy, date=day, business_date=posting_date(inv.property), cancels=inv, cancel_reason=reason[:200],
        created_by=user)
    InvoiceLine.objects.bulk_create([
        InvoiceLine(invoice=crn, **{f.name: getattr(ln, f.name) for f in InvoiceLine._meta.concrete_fields
                                    if f.name not in ("id", "invoice")})
        for ln in inv.lines.all()])
    inv.status, inv.cancel_reason = Invoice.Status.CANCELLED, reason[:200]
    inv.save(update_fields=["status", "cancel_reason"])
    inv.charges.update(invoice=None)
    return crn


# -- Department / company credit ----------------------------------------------------------------------

def paid_by_booking(booking_ids) -> dict[int, Decimal]:
    rows = (Payment.objects.filter(booking_id__in=booking_ids, kind__in=["PAYMENT", "REFUND"])
            .values("booking_id", "kind").annotate(t=Sum("amount")))
    out: dict[int, Decimal] = defaultdict(Decimal)
    for r in rows:
        out[r["booking_id"]] += r["t"] if r["kind"] == "PAYMENT" else -r["t"]
    return out


def credit_invoices(qs, today: date | None = None) -> list[dict]:
    """Issued invoices billed to an account that are not fully paid, with their age."""
    today = today or timezone.localdate()
    invs = list(qs.filter(doc_type="INV", status=Invoice.Status.ISSUED, bill_to="account")
                .select_related("account", "property", "booking"))
    paid = paid_by_booking([i.booking_id for i in invs])
    out = []
    for i in invs:
        due = i.total_amount - paid.get(i.booking_id, ZERO)
        if due <= SETTLED:
            continue
        age = (today - i.date).days
        out.append({"invoice": i, "paid": paid.get(i.booking_id, ZERO), "due": due, "age": age,
                    "overdue": bool(i.due_date and i.due_date < today),
                    "bucket": "0-30" if age <= 30 else "31-60" if age <= 60 else "61-90" if age <= 90 else "90+"})
    return out


def account_outstanding(account, qs=None) -> Decimal:
    qs = qs if qs is not None else Invoice.objects.all()
    return sum((r["due"] for r in credit_invoices(qs.filter(account=account))), ZERO)


@transaction.atomic
def settle_account(invoices: list[Invoice], amount, mode: PaymentMode, reference: str, user) -> list[Payment]:
    """A department pays: share the amount over its unpaid invoices, oldest first."""
    left = money(amount)
    if left <= 0:
        raise ValidationError({"amount": "The amount must be more than zero."})
    rows = sorted(credit_invoices(Invoice.objects.filter(pk__in=[i.pk for i in invoices])),
                  key=lambda r: (r["invoice"].date, r["invoice"].id))
    total_due = sum((r["due"] for r in rows), ZERO)
    if not rows:
        raise ValidationError({"invoices": "None of these invoices has anything due."})
    if left > total_due:
        raise ValidationError({"amount": f"These invoices have Rs {total_due:,.2f} due. Enter that or less."})
    made = []
    for r in rows:
        if left <= 0:
            break
        take = min(left, r["due"])
        inv = r["invoice"]
        made.append(record_payment(inv.booking, "PAYMENT", take, mode, user, reference=reference,
                                   note=f"{inv.account.name if inv.account_id else ''} against {inv.number}"))
        left -= take
    return made


# -- Daily cash report ----------------------------------------------------------------------------------

def cash_report(payments, invoices, day: date, food_payments=None, food_bills=None) -> dict:
    """
    Money taken and paid out on one business day, by payment mode and by cashier, plus invoices issued.
    ``food_payments`` and ``food_bills`` are the restaurant's payments and bills, counted in the same drawer.
    """
    pays = list(payments.filter(business_date=day).select_related("mode", "received_by", "booking__guest",
                                                                   "booking__property"))
    modes: dict[str, dict] = {}
    cashiers: dict[str, dict] = {}
    food = list(food_payments.filter(business_date=day).select_related("mode", "received_by", "bill__property")
                if food_payments is not None else [])
    for p in pays + food:
        m = modes.setdefault(p.mode.name, {"mode": p.mode.name, "code": p.mode.code, "received": ZERO,
                                           "deposits": ZERO, "refunds": ZERO, "deposits_returned": ZERO,
                                           "net": ZERO, "count": 0})
        if getattr(p, "adjustment", False):  # deposit moved onto the bill: no money changed hands today
            continue
        key = {"PAYMENT": "received", "DEPOSIT": "deposits", "REFUND": "refunds", "DEP_RET": "deposits_returned"}[p.kind]
        m[key] += p.amount
        m["net"] += p.signed_amount
        m["count"] += 1
        who = p.received_by.get_full_name() if p.received_by_id else "Not recorded"
        c = cashiers.setdefault(who, {"name": who, "cash": ZERO, "other": ZERO})
        c["cash" if p.mode.code == "CASH" else "other"] += p.signed_amount
    inv = list(invoices.filter(business_date=day).select_related("account"))
    issued = [i for i in inv if i.doc_type == "INV"]
    credit_notes = [i for i in inv if i.doc_type == "CRN"]
    # Restaurant bills are paid when made and refunded when cancelled, so their payments give the day.
    bills, food_notes = [], []
    if food_bills is not None and food_payments is not None:
        on_day = food_payments.filter(business_date=day)
        bills = list(food_bills.filter(pk__in=on_day.filter(kind="PAYMENT").values("bill")))
        food_notes = list(food_bills.filter(pk__in=on_day.filter(kind="REFUND").values("bill")))
    total = {k: sum((m[k] for m in modes.values()), ZERO)
             for k in ("received", "deposits", "refunds", "deposits_returned", "net")}
    cash = sum((m["net"] for m in modes.values() if m["code"] == "CASH"), ZERO)
    return {
        "date": day,
        "modes": sorted(modes.values(), key=lambda m: (m["code"] != "CASH", m["mode"])),
        "totals": total,
        "cash_in_hand": cash,
        "cashiers": sorted(cashiers.values(), key=lambda c: c["name"]),
        "entries": [{"id": p.id, "time": timezone.localtime(p.created_at).strftime("%H:%M"), "receipt_no": p.receipt_no,
                     "kind": p.kind, "kind_name": p.get_kind_display(), "mode": p.mode.name, "amount": p.amount,
                     "signed_amount": p.signed_amount, "reference": p.reference, "adjustment": p.adjustment,
                     "booking": p.booking_id, "booking_no": p.booking.booking_no, "guest_name": p.booking.guest.full_name,
                     "property_name": p.booking.property.short_name,
                     "received_by_name": p.received_by.get_full_name() if p.received_by_id else ""}
                    for p in pays] + [
                    {"id": f"R{p.id}", "time": timezone.localtime(p.created_at).strftime("%H:%M"),
                     "receipt_no": p.bill.number if p.kind == "PAYMENT" else p.bill.credit_note_no,
                     "kind": p.kind, "kind_name": p.get_kind_display(), "mode": p.mode.name, "amount": p.amount,
                     "signed_amount": p.signed_amount, "reference": p.reference, "adjustment": False,
                     "booking": None, "booking_no": "", "guest_name": p.bill.buyer_name or "Restaurant guest",
                     "property_name": p.bill.property.short_name,
                     "received_by_name": p.received_by.get_full_name() if p.received_by_id else ""}
                    for p in food],
        "restaurant": {
            "count": len(bills),
            "taxable": sum((i.taxable_amount for i in bills), ZERO),
            "cgst": sum((i.cgst_amount for i in bills), ZERO),
            "sgst": sum((i.sgst_amount for i in bills), ZERO),
            "total": sum((i.total_amount for i in bills), ZERO),
            "credit_notes": len(food_notes),
            "credit_notes_total": sum((i.total_amount for i in food_notes), ZERO),
        },
        "invoices": {
            "count": len(issued),
            "taxable": sum((i.taxable_amount for i in issued), ZERO),
            "cgst": sum((i.cgst_amount for i in issued), ZERO),
            "sgst": sum((i.sgst_amount for i in issued), ZERO),
            "total": sum((i.total_amount for i in issued), ZERO),
            "billed_to_accounts": sum((i.total_amount for i in issued if i.bill_to == "account"), ZERO),
            "credit_notes": len(credit_notes),
            "credit_notes_total": sum((i.total_amount for i in credit_notes), ZERO),
        },
    }
