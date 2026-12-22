"""
The accounting entries behind StayHub's bills and payments, in double entry.

    Stay invoice        Dr guest or department    Cr income by charge head, CGST, SGST   (Sales)
    Restaurant bill     Dr guests                 Cr restaurant income, CGST, SGST       (Sales)
    Credit note         the same, the other way round                                    (Credit Note)
    Money received      Dr cash, UPI, card...     Cr guest or department                 (Receipt)
    Refund              Dr guest or department    Cr cash, bank...                       (Payment)
    Security deposit    Dr cash...  Cr deposits; returned: the other way; moved to the bill: Journal

An advance therefore sits as a credit in the guests' ledger until the invoice is made at check-out.
Bills are dated as printed, money by its business date. Ledger names and state head codes come from the
Ledger mapping master, so the same entries feed Tally and the state accounts system.
"""

from __future__ import annotations

import hashlib
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from django.db.models import Max, Q, Sum
from django.utils import timezone

from apps.billing.models import Invoice, InvoiceLine
from apps.billing.pdf import _inr
from apps.billing.services import ZERO, money
from apps.bookings.models import Booking, Payment
from apps.finance.models import ChargeHead, LedgerMapping, PaymentMode
from apps.nightaudit.models import DayClose
from apps.org.models import Property
from apps.restaurant.models import RestaurantBill, RestaurantPayment

from .models import AccountingExport
from .scope import Scope

P = LedgerMapping.Purpose


@dataclass(frozen=True)
class Ledger:
    name: str
    group: str
    code: str = ""  # state accounts head code
    billwise: bool = False


@dataclass
class Entry:
    ledger: Ledger
    amount: Decimal  # debit plus, credit minus
    bill: tuple[str, str] | None = None  # (Tally bill type, reference) for a department


@dataclass
class Voucher:
    uid: str
    type: str  # Sales, Credit Note, Receipt, Payment, Journal
    date: date
    number: str
    property: Property
    narration: str
    entries: list[Entry] = field(default_factory=list)

    def add(self, ledger: Ledger, amount: Decimal, bill=None) -> None:
        if amount:
            self.entries.append(Entry(ledger, amount, bill))

    @property
    def total(self) -> Decimal:
        return sum((e.amount for e in self.entries if e.amount > 0), ZERO)

    @property
    def balanced(self) -> bool:
        return sum((e.amount for e in self.entries), ZERO) == 0


class Ledgers:
    """Finds the ledger for a charge head, payment mode, department or fixed purpose."""

    def __init__(self):
        self.heads, self.modes, self.fixed = {}, {}, {}
        for m in LedgerMapping.objects.filter(is_active=True).order_by("-id"):
            if m.purpose:
                self.fixed[m.purpose] = m
            elif m.charge_head_id:
                self.heads[m.charge_head_id] = m
            elif m.payment_mode_id:
                self.modes[m.payment_mode_id] = m
        self.unmapped: set[str] = set()

    def _ledger(self, m: LedgerMapping | None, prop, name: str, group: str) -> Ledger:
        if m is None or not m.tally_ledger.strip():
            self.unmapped.add(name)
            return Ledger(name, group)
        text = m.tally_ledger.strip()
        return Ledger(f"{text} - {prop.short_name}" if m.per_property else text, m.tally_group or group,
                      m.state_head_code.strip())

    def head(self, head: ChargeHead | None, prop) -> Ledger:
        if head is None:
            return self.purpose(P.OTHER, prop)
        return self._ledger(self.heads.get(head.id), prop, f"{head.name} Income", "Sales Accounts")

    def mode(self, mode: PaymentMode, prop) -> Ledger:
        return self._ledger(self.modes.get(mode.id), prop, f"{mode.name} Account", "Bank Accounts")

    def purpose(self, purpose: str, prop) -> Ledger:
        name, group = LedgerMapping.DEFAULTS[purpose]
        return self._ledger(self.fixed.get(purpose), prop, name, group)

    def party(self, account, prop) -> Ledger:
        if account is None:
            return self.purpose(P.GUESTS, prop)
        m = self.fixed.get(P.DEPARTMENTS)
        return Ledger(account.tally_ledger.strip() or account.name, (m.tally_group if m else "") or "Sundry Debtors",
                      m.state_head_code.strip() if m else "", billwise=True)


def vouchers(s: Scope, ledgers: Ledgers | None = None) -> list[Voucher]:
    led = ledgers or Ledgers()
    props = {p.id: p for p in s.props}
    out = _stay_bills(s, led, props) + _restaurant_bills(s, led, props) + _payments(s, led, props) + \
        _restaurant_payments(s, led, props)
    order = {"Sales": 0, "Credit Note": 1, "Receipt": 2, "Journal": 3, "Payment": 4}
    out.sort(key=lambda v: (v.date, v.property.name, order[v.type], v.number, v.uid))
    return out


def _stay_bills(s, led, props) -> list[Voucher]:
    heads = {h.id: h for h in ChargeHead.objects.all()}
    during = {"invoice__date__range": (s.start, s.end), "invoice__property__in": s.ids}
    lines = defaultdict(list)
    for r in InvoiceLine.objects.filter(**during).order_by().values("invoice", "charge_head") \
            .annotate(t=Sum("taxable_amount")):
        lines[r["invoice"]].append((r["charge_head"], money(r["t"])))
    out = []
    for i in Invoice.objects.filter(date__range=(s.start, s.end), property__in=s.ids) \
            .select_related("account", "booking", "cancels"):
        p, credit = props[i.property_id], i.doc_type == "CRN"
        sign = -1 if credit else 1
        text = f"{i.booking.booking_no}, {i.guest_name}, {i.stay}"
        v = Voucher(f"INV-{i.id}", "Credit Note" if credit else "Sales", i.date, i.number, p,
                    f"Cancels {i.cancels.number}: {i.cancel_reason}. {text}" if credit else text)
        account = i.account if i.bill_to == "account" else None
        bill = (("Agst Ref", i.cancels.number) if credit else ("New Ref", i.number)) if account else None
        v.add(led.party(account, p), sign * i.total_amount, bill)
        for head, amount in lines[i.id]:
            v.add(led.head(heads.get(head), p), -sign * amount)
        v.add(led.purpose(P.CGST, p), -sign * i.cgst_amount)
        v.add(led.purpose(P.SGST, p), -sign * i.sgst_amount)
        out.append(v)
    return out


def _restaurant_bills(s, led, props) -> list[Voucher]:
    days = (s.start, s.end)
    out = []
    for b in RestaurantBill.objects.filter(property__in=s.ids).filter(
            Q(date__range=days) | Q(credit_note_date__range=days)).select_related("order"):
        p = props[b.property_id]
        text = f"Restaurant {b.order.order_no}, {b.buyer_name or 'guest'}"
        for credit, on in ((False, b.date), (True, b.credit_note_date if b.status == "CANCELLED" else None)):
            if on is None or not s.start <= on <= s.end:
                continue
            sign = -1 if credit else 1
            v = Voucher(f"{'RCN' if credit else 'RST'}-{b.id}", "Credit Note" if credit else "Sales", on,
                        b.credit_note_no if credit else b.number, p,
                        f"Cancels {b.number}: {b.cancel_reason}. {text}" if credit else text)
            v.add(led.purpose(P.GUESTS, p), sign * b.total_amount)
            v.add(led.purpose(P.RESTAURANT, p), -sign * b.taxable_amount)
            v.add(led.purpose(P.CGST, p), -sign * b.cgst_amount)
            v.add(led.purpose(P.SGST, p), -sign * b.sgst_amount)
            out.append(v)
    return out


def _payments(s, led, props) -> list[Voucher]:
    rows = Payment.objects.filter(booking__property__in=s.ids, business_date__range=(s.start, s.end)) \
        .select_related("mode", "booking__account", "booking__guest", "booking__source")
    bills = {}  # the invoice a department pays
    for i in Invoice.objects.filter(property__in=s.ids, doc_type="INV", status=Invoice.Status.ISSUED,
                                    bill_to="account").values("booking", "number", "date"):
        bills[i["booking"]] = i
    out = []
    for x in rows.iterator():
        b = x.booking
        p = props[b.property_id]
        if x.adjustment and x.kind == "PAYMENT":
            continue  # the other half of a deposit moved onto the bill: one journal covers both
        party = led.party(b.account, p)
        ref = None
        if b.account_id:
            i = bills.get(b.id)
            ref = ("Agst Ref", i["number"]) if i and i["date"] <= x.business_date else ("On Account", "")
        parts = [b.booking_no, b.guest.full_name, x.mode.name, x.reference, x.note]
        if x.mode.code == "OTA":
            parts.insert(2, b.source.name)
        kind = "Journal" if x.adjustment else "Receipt" if x.kind in Payment.MONEY_IN else "Payment"
        v = Voucher(f"PAY-{x.id}", kind, x.business_date, x.receipt_no, p, ", ".join(t for t in parts if t))
        if x.adjustment:
            v.add(led.purpose(P.DEPOSITS, p), x.amount)
            v.add(party, -x.amount, ref)
        else:
            sign = 1 if x.kind in Payment.MONEY_IN else -1
            v.add(led.mode(x.mode, p), sign * x.amount)
            if x.kind in ("DEPOSIT", "DEP_RET"):
                v.add(led.purpose(P.DEPOSITS, p), -sign * x.amount)
            else:
                v.add(party, -sign * x.amount, ref)
        out.append(v)
    return out


def _restaurant_payments(s, led, props) -> list[Voucher]:
    out = []
    for x in RestaurantPayment.objects.filter(bill__property__in=s.ids, business_date__range=(s.start, s.end)) \
            .select_related("mode", "bill"):
        p, back = props[x.bill.property_id], x.kind == "REFUND"
        sign = -1 if back else 1
        v = Voucher(f"RPY-{x.id}", "Payment" if back else "Receipt", x.business_date,
                    x.bill.credit_note_no if back else x.bill.number, p,
                    ", ".join(t for t in ["Restaurant", x.bill.number, x.mode.name, x.reference] if t))
        v.add(led.mode(x.mode, p), sign * x.amount)
        v.add(led.purpose(P.GUESTS, p), -sign * x.amount)
        out.append(v)
    return out


def digest(vs: list[Voucher]) -> str:
    """Changes when any entry is added, removed or altered (but not when a ledger is renamed)."""
    h = hashlib.sha256()
    for v in sorted(vs, key=lambda v: v.uid):
        h.update(f"{v.uid}|{v.date}|{','.join(str(e.amount) for e in v.entries)}\n".encode())
    return h.hexdigest()


def balances(vs: list[Voucher]) -> list[tuple[Ledger, Decimal, Decimal, int]]:
    """Debit, credit and number of entries per ledger."""
    sums: dict[Ledger, list] = defaultdict(lambda: [ZERO, ZERO, 0])
    for v in vs:
        for e in v.entries:
            row = sums[e.ledger]
            row[0 if e.amount > 0 else 1] += abs(e.amount)
            row[2] += 1
    return [(k, *v) for k, v in sorted(sums.items(), key=lambda kv: (kv[0].group, kv[0].name))]


# What Accounts should look at before the file goes out ----------------------------------------------------

def _some(names: list[str], limit: int = 5) -> str:
    return ", ".join(names[:limit]) + (f" and {len(names) - limit} more" if len(names) > limit else "")


def checks(s: Scope, led: Ledgers, vs: list[Voucher]) -> list[dict]:
    """``stop`` blocks the export; the others are for Accounts to decide on."""
    out = []

    def add(text, link="", stop=False):
        out.append({"text": text, "link": link, "stop": stop})

    odd = [v.number or v.uid for v in vs if not v.balanced]
    if odd:
        add(f"Debit and credit do not match on {_some(odd)}. Tell your StayHub support before you export.", stop=True)
    today = timezone.localdate()
    if s.end >= today:
        add("The period includes today. More bills and payments may still come in.")
    closed = dict(DayClose.objects.filter(property__in=s.ids, status=DayClose.Status.CLOSED).order_by()
                  .values_list("property").annotate(d=Max("date")))
    names = {p.id: p.short_name for p in s.props}
    late = sorted(names[p] for p, d in closed.items() if d < min(s.end, today))
    if late:
        add(f"Night audit not closed up to the last day: {_some(late)}. Payments of an open day can still change.",
            "/night-audit")
    unbilled = Booking.objects.filter(property__in=s.ids, status=Booking.Status.CHECKED_OUT,
                                      check_out__range=(s.start, s.end)) \
        .exclude(invoices__doc_type="INV", invoices__status=Invoice.Status.ISSUED).count()
    if unbilled:
        add(f"{unbilled:,} guest{'s' if unbilled > 1 else ''} checked out in this period without an invoice. Their "
            "income is not in the file, only their payments.", "/front-desk")
    kept = ZERO
    for kind, t in Payment.objects.filter(booking__property__in=s.ids, kind__in=["PAYMENT", "REFUND"]).filter(
            Q(booking__status=Booking.Status.CANCELLED, booking__cancelled_at__date__range=(s.start, s.end))
            | Q(booking__status=Booking.Status.NO_SHOW, booking__check_in__range=(s.start, s.end))) \
            .order_by().values_list("kind").annotate(t=Sum("amount")):
        kept += t if kind == "PAYMENT" else -t
    if kept > 0:
        add(f"Rs {_inr(kept)} is held from cancelled bookings and no-shows. It stays in the guests' ledger: Accounts "
            "decides whether it is refunded or becomes income, and the GST on it.", "/reports")
    if led.unmapped:
        add(f"No ledger set for {_some(sorted(led.unmapped))}. These names are used as they are.")
    return out


def earlier_exports(system: str, s: Scope) -> list[AccountingExport]:
    """Files already made for this system that share a day and a guest house with ``s``."""
    qs = AccountingExport.objects.filter(system=system, date_from__lte=s.end, date_to__gte=s.start) \
        .select_related("org_unit", "created_by")
    mine = s.unit.path
    return [e for e in qs if e.org_unit.path == mine or e.org_unit.path.startswith(f"{mine}.")
            or mine.startswith(f"{e.org_unit.path}.")]
