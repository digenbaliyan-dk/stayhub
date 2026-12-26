"""Every GST document of a period in one shape: stay invoices, restaurant bills and their credit notes."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from django.db.models import Sum

from apps.billing.models import Invoice, InvoiceLine
from apps.billing.services import ZERO, money
from apps.org.models import Property
from apps.restaurant.models import RestaurantBill

from .scope import Scope


@dataclass
class Part:
    """The part of a document at one GST rate."""

    rate: Decimal
    sac: str
    quantity: Decimal
    taxable: Decimal
    cgst: Decimal
    sgst: Decimal


@dataclass
class Doc:
    kind: str  # Invoice, Restaurant bill, Credit note
    number: str
    date: date
    property: Property
    seller_gstin: str
    buyer: str
    buyer_gstin: str
    place: str
    taxable: Decimal
    cgst: Decimal
    sgst: Decimal
    total: Decimal
    against: str = ""
    against_date: date | None = None
    status: str = ""
    parts: list[Part] = field(default_factory=list)

    @property
    def credit(self) -> bool:
        return self.kind == "Credit note"

    @property
    def sign(self) -> int:
        return -1 if self.credit else 1


def documents(s: Scope) -> list[Doc]:
    props = {p.id: p for p in s.props}
    during = {"date__range": (s.start, s.end), "property__in": s.ids}
    parts = defaultdict(list)
    for r in InvoiceLine.objects.filter(**{f"invoice__{k}": v for k, v in during.items()}).order_by() \
            .values("invoice", "sac", "cgst_percent", "sgst_percent") \
            .annotate(q=Sum("quantity"), t=Sum("taxable_amount"), c=Sum("cgst_amount"), g=Sum("sgst_amount")):
        parts[r["invoice"]].append(Part(r["cgst_percent"] + r["sgst_percent"], r["sac"], money(r["q"]),
                                        money(r["t"]), money(r["c"]), money(r["g"])))
    out = []
    for i in Invoice.objects.filter(**during).select_related("cancels"):
        out.append(Doc("Credit note" if i.doc_type == "CRN" else "Invoice", i.number, i.date, props[i.property_id],
                       i.seller_gstin, i.buyer_name, i.buyer_gstin.strip().upper(),
                       f"{i.place_of_supply_code}-{i.place_of_supply}" if i.place_of_supply_code else "",
                       i.taxable_amount, i.cgst_amount, i.sgst_amount, i.total_amount,
                       i.cancels.number if i.cancels_id else "", i.cancels.date if i.cancels_id else None,
                       i.get_status_display() if i.doc_type == "INV" else "", parts[i.id]))
    bills = RestaurantBill.objects.filter(property__in=s.ids)
    for credit, qs in ((False, bills.filter(date__range=(s.start, s.end))),
                       (True, bills.filter(status=RestaurantBill.Status.CANCELLED,
                                           credit_note_date__range=(s.start, s.end)))):
        for b in qs:
            p = props[b.property_id]
            state = p.district.state if p.district_id else None
            out.append(Doc("Credit note" if credit else "Restaurant bill", b.credit_note_no if credit else b.number,
                           b.credit_note_date if credit else b.date, p, b.seller_gstin,
                           b.buyer_name or "Restaurant guest", b.buyer_gstin.strip().upper(),
                           f"{state.gst_state_code}-{state.name}" if state else "", b.taxable_amount, b.cgst_amount,
                           b.sgst_amount, b.total_amount, b.number if credit else "", b.date if credit else None,
                           "" if credit else ("Cancelled" if b.status == "CANCELLED" else "Issued"),
                           [Part(b.cgst_percent + b.sgst_percent, b.sac, Decimal(1), b.taxable_amount, b.cgst_amount,
                                 b.sgst_amount)]))
    out.sort(key=lambda d: (d.date, d.property.name, d.number))
    return out


def net(docs: list[Doc], what: str) -> Decimal:
    return sum((d.sign * getattr(d, what) for d in docs), ZERO)
