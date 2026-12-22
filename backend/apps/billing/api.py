"""
Front desk billing API.

    GET  /api/folios/                         guests and their bills (?view=in_house|arrivals|departures|checked_out
                                              ?property= ?search=)
    GET  /api/folios/<booking id>/            the folio: charges, payments, deposit, invoices, allowed actions
    POST /api/folios/<id>/charges/            add a charge {charge_head, description, quantity, rate}
    POST /api/folios/<id>/void/               remove a charge {charge, reason}
    POST /api/folios/<id>/pay/                take money {kind: PAYMENT|DEPOSIT, amount, mode, reference}
    POST /api/folios/<id>/refund/             pay back money paid over the bill {amount, mode, reason}
    POST /api/folios/<id>/return_deposit/     {adjust: true} moves the deposit onto the bill, false gives it back
    POST /api/folios/<id>/invoice/            issue the tax invoice (done for you at check-out)
    POST /api/folios/<id>/gateway/            start an online payment {amount, kind}
    POST /api/gateway-orders/<id>/finish/     {paid: true, gateway_txn} or {paid: false} (until the gateway is connected)
    GET  /api/invoices/                       invoice and credit note register (?property= ?date_from= ?date_to=
                                              ?bill_to=guest|account ?account= ?search=)
    GET  /api/invoices/<id>/pdf/              printable GST invoice
    POST /api/invoices/<id>/cancel/           cancel with a credit note {reason} (Accounts)
    GET  /api/payments/<id>/receipt/          printable receipt or refund voucher
    GET  /api/credit/                         what departments and companies owe (?account= for one account's bills)
    POST /api/credit/settle/                  a department pays {account, amount, mode, reference, invoices: [ids]}
    GET  /api/cash-report/                    ?date= ?property= money in and out for one business day

Who may do what: seeing bills needs Front desk or Accounts (view). Taking money and adding charges
needs Front desk (full). Cancelling invoices and recording department payments needs Accounts (full).
Every list is limited to the user's part of the organisation.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from django.db import transaction
from django.db.models import Q
from django.http import HttpResponse
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, serializers, status, viewsets
from rest_framework.decorators import action, api_view
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import BasePermission
from rest_framework.response import Response

from apps.bookings.models import ApprovalRequest, Booking, Payment
from apps.core.scoping import FULL, can_view, is_super, module_access, scope_queryset, user_level
from apps.finance.models import ChargeHead, PaymentMode
from apps.guests.models import Account
from apps.org.models import Property
from apps.restaurant.models import RestaurantBill, RestaurantPayment

from . import services as S
from .models import FolioCharge, GatewayOrder, Invoice
from .pdf import invoice_pdf, receipt_pdf

# Payment modes the desk picks by hand. "Bill to account" happens by itself at check-out;
# "Online" only through a gateway order.
HAND_MODES = Q(is_active=True) & ~Q(code__in=["BILLTO", "ONLINE"])


def desk(user) -> bool:
    return is_super(user) or module_access(user, "FRONTDESK") == FULL


def accounts(user) -> bool:
    return is_super(user) or module_access(user, "ACCOUNTS") == FULL


class BillingAccess(BasePermission):
    """Read: Front desk or Accounts (view). Write: checked in each action (desk / accounts)."""

    message = "Your role has no access to billing."

    def has_permission(self, request, view) -> bool:
        u = request.user
        if not (u and u.is_authenticated):
            return False
        return can_view(u, "FRONTDESK") or can_view(u, "ACCOUNTS")


def _need_desk(user):
    if not desk(user):
        raise PermissionDenied("This needs Front desk access.")


def _need_accounts(user):
    if not accounts(user):
        raise PermissionDenied("This needs Accounts access.")


def _date(value, default=None) -> date | None:
    if not value:
        return default
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        raise ValidationError({"date": "Use the form YYYY-MM-DD."})


def _person(u) -> str:
    return u.get_full_name() if u else ""


# -- Serialisers ------------------------------------------------------------------------------------

class MoneyIn(serializers.Serializer):
    amount = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0.01"))
    mode = serializers.PrimaryKeyRelatedField(queryset=PaymentMode.objects.filter(HAND_MODES))
    reference = serializers.CharField(max_length=80, required=False, allow_blank=True, default="")

    def validate(self, attrs):
        if attrs["mode"].needs_reference and not attrs.get("reference"):
            raise serializers.ValidationError({"reference": f"{attrs['mode'].name} needs a reference number."})
        return attrs


class PayIn(MoneyIn):
    kind = serializers.ChoiceField(choices=["PAYMENT", "DEPOSIT"], default="PAYMENT")


class RefundIn(serializers.Serializer):
    amount = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0.01"))
    mode = serializers.PrimaryKeyRelatedField(queryset=PaymentMode.objects.filter(HAND_MODES))
    reason = serializers.CharField(max_length=200)


class ChargeIn(serializers.Serializer):
    charge_head = serializers.PrimaryKeyRelatedField(queryset=ChargeHead.objects.filter(is_active=True))
    description = serializers.CharField(max_length=200, required=False, allow_blank=True, default="")
    quantity = serializers.DecimalField(max_digits=8, decimal_places=2, min_value=Decimal("0.01"), default=1)
    rate = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=Decimal("0"))


class SettleIn(MoneyIn):
    account = serializers.PrimaryKeyRelatedField(queryset=Account.objects.all())
    invoices = serializers.ListField(child=serializers.IntegerField(), required=False)


# -- Shapes -------------------------------------------------------------------------------------------

def charge_row(c: FolioCharge) -> dict:
    return {"id": c.id, "date": c.date, "charge_head": c.charge_head_id, "charge_head_name": c.charge_head.name,
            "description": c.description, "sac": c.sac, "quantity": c.quantity, "rate": c.rate, "amount": c.amount,
            "cgst_percent": c.cgst_percent, "sgst_percent": c.sgst_percent, "tax_amount": c.tax_amount,
            "total": c.total, "source": c.source, "is_void": c.is_void, "void_reason": c.void_reason,
            "invoice": c.invoice_id, "posted_by_name": _person(c.posted_by), "created_at": c.created_at}


def payment_row(p: Payment) -> dict:
    return {"id": p.id, "kind": p.kind, "kind_name": p.get_kind_display(), "amount": p.amount,
            "signed_amount": p.signed_amount, "mode": p.mode_id, "mode_name": p.mode.name, "reference": p.reference,
            "receipt_no": p.receipt_no, "business_date": p.business_date, "adjustment": p.adjustment, "note": p.note,
            "bank_account_name": str(p.bank_account or ""), "received_by_name": _person(p.received_by),
            "created_at": p.created_at}


def invoice_row(i: Invoice, paid: Decimal | None = None) -> dict:
    d = {"id": i.id, "number": i.number, "doc_type": i.doc_type, "doc_type_name": i.get_doc_type_display(),
         "date": i.date, "status": i.status, "status_name": i.get_status_display(), "booking": i.booking_id,
         "booking_no": i.booking.booking_no, "property": i.property_id, "property_name": i.property.short_name,
         "bill_to": i.bill_to, "account": i.account_id, "buyer_name": i.buyer_name, "buyer_gstin": i.buyer_gstin,
         "guest_name": i.guest_name, "taxable_amount": i.taxable_amount, "cgst_amount": i.cgst_amount,
         "sgst_amount": i.sgst_amount, "total_amount": i.total_amount, "due_date": i.due_date,
         "cancels_number": i.cancels.number if i.cancels_id else "", "cancel_reason": i.cancel_reason,
         "created_by_name": _person(i.created_by)}
    if paid is not None:
        d["paid"] = paid
        d["due"] = i.total_amount - paid if i.doc_type == "INV" and i.status == "ISSUED" else Decimal(0)
    return d


def folio_row(b: Booking) -> dict:
    inv = S.active_invoice(b)
    return {"id": b.id, "booking_no": b.booking_no, "status": b.status, "status_name": b.get_status_display(),
            "property": b.property_id, "property_name": b.property.short_name, "guest_name": b.guest.full_name,
            "guest_mobile": b.guest.mobile, "account_name": str(b.account or ""), "check_in": b.check_in,
            "check_out": b.check_out, "nights": b.nights,
            "rooms": ", ".join(sorted(ln.room.room_no for ln in b.rooms.all() if ln.room_id)),
            "bill_total": b.bill_total, "paid": b.paid_amount, "balance": b.balance, "deposit_held": b.deposit_held,
            "invoice_no": inv.number if inv else "", "invoice": inv.id if inv else None}


def folio_detail(b: Booking, user) -> dict:
    S.ensure_stay_charges(b)
    d = folio_row(b)
    charges = list(b.charges.select_related("charge_head", "posted_by"))
    live = [c for c in charges if not c.is_void]
    inv = S.active_invoice(b)
    bal = b.balance
    held = b.deposit_held
    is_desk = desk(user)
    st = Booking.Status
    pending_refund = b.approvals.filter(approval_type__code="REFUND", status=ApprovalRequest.Status.PENDING).exists()
    acts = []
    if is_desk:
        if b.status == st.CHECKED_IN and not inv:
            acts.append("add_charge")
        if b.status in (st.CONFIRMED, st.CHECKED_IN, st.CHECKED_OUT) and bal > S.SETTLED:
            acts.append("pay")
            if S.gateway_for(b.property):
                acts.append("gateway")
        if b.status in (st.CONFIRMED, st.CHECKED_IN):
            acts.append("deposit")
        if held > 0:
            acts.append("return_deposit")
        if bal < -S.SETTLED and not pending_refund:
            acts.append("refund")
        if b.status == st.CHECKED_OUT and not inv and live:
            acts.append("invoice")
        if b.status == st.CHECKED_IN:
            acts.append("check_out")
    if accounts(user) and inv:
        acts.append("cancel_invoice")
    g = b.guest
    gw = S.gateway_for(b.property)
    d.update({
        "guest": {"full_name": g.full_name, "mobile": g.mobile, "email": g.email, "address": g.address,
                  "city": g.city, "designation": g.designation},
        "account": b.account_id, "guest_category_name": b.guest_category.name, "rate_type": b.rate_type,
        "adults": b.adults, "children": b.children, "booking_total": b.total_amount,
        "credit_limit": b.account.credit_limit if b.account_id else None,
        "account_outstanding": S.account_outstanding(b.account) if b.account_id else None,
        "charges": [charge_row(c) for c in charges],
        "totals": {
            "taxable": sum((c.amount for c in live), Decimal(0)),
            "cgst": sum((c.cgst_amount for c in live), Decimal(0)),
            "sgst": sum((c.sgst_amount for c in live), Decimal(0)),
            "charges": sum((c.total for c in live), Decimal(0)),
            "bill_total": b.bill_total, "paid": b.paid_amount, "balance": bal, "deposit_held": held,
        },
        "payments": [payment_row(p) for p in b.payments.select_related("mode", "received_by", "bank_account")],
        "invoices": [invoice_row(i) for i in b.invoices.select_related("booking", "property", "cancels", "created_by")
                     .order_by("id")],
        "gateway_orders": [{"id": o.id, "order_ref": o.order_ref, "amount": o.amount, "kind": o.kind,
                            "status": o.status, "status_name": o.get_status_display(), "gateway_name": o.gateway.name,
                            "provider": o.gateway.get_provider_display(), "gateway_txn": o.gateway_txn,
                            "created_at": o.created_at}
                           for o in b.gateway_orders.select_related("gateway")],
        "gateway": {"name": gw.name, "mode": gw.mode, "provider": gw.get_provider_display()} if gw else None,
        "refund_pending": pending_refund,
        "actions": acts,
        "charge_heads": [{"id": h.id, "code": h.code, "name": h.name} for h in
                         ChargeHead.objects.filter(is_active=True).exclude(code="ROOM").order_by("name")],
        "payment_modes": [{"id": m.id, "code": m.code, "name": m.name, "needs_reference": m.needs_reference}
                          for m in PaymentMode.objects.filter(HAND_MODES).order_by("name")],
    })
    return d


# -- Folios -----------------------------------------------------------------------------------------

class FolioViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    queryset = Booking.objects.select_related("property", "guest", "guest_category", "account")
    permission_classes = [BillingAccess]

    def get_queryset(self):
        return scope_queryset(super().get_queryset(), self.request.user)

    def list(self, request, *args, **kwargs):
        qs = self.get_queryset().prefetch_related("rooms__room")
        p = request.query_params
        today = timezone.localdate()
        st = Booking.Status
        view = p.get("view") or "in_house"
        if view == "in_house":
            qs = qs.filter(status=st.CHECKED_IN).order_by("check_out", "id")
        elif view == "arrivals":
            qs = qs.filter(check_in=today, status__in=[st.CONFIRMED, st.CHECKED_IN]).order_by("id")
        elif view == "departures":
            qs = qs.filter(status=st.CHECKED_IN, check_out__lte=today).order_by("check_out", "id")
        elif view == "checked_out":
            qs = qs.filter(status=st.CHECKED_OUT, checked_out_at__date=today).order_by("-checked_out_at")
        if p.get("property"):
            qs = qs.filter(property_id=p["property"])
        if p.get("search"):
            s = p["search"].strip()
            qs = qs.filter(Q(booking_no__icontains=s) | Q(guest__full_name__icontains=s) | Q(guest__mobile__icontains=s))
        page = self.paginate_queryset(qs)
        return self.get_paginated_response([folio_row(b) for b in page])

    def retrieve(self, request, *args, **kwargs):
        return Response(folio_detail(self.get_object(), request.user))

    def _locked(self):
        """The booking, locked so two desks cannot post against it at the same moment."""
        b = self.get_object()
        return Booking.objects.select_for_update().select_related("property", "guest", "guest_category",
                                                                  "account").get(pk=b.pk)

    @extend_schema(request=ChargeIn, responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["post"])
    @transaction.atomic
    def charges(self, request, pk=None):
        _need_desk(request.user)
        b = self._locked()
        s = ChargeIn(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        if d["charge_head"].code == "ROOM":
            raise ValidationError({"charge_head": "Room nights are posted by StayHub. Change the booking instead."})
        S.add_charge(b, d["charge_head"], d["description"], d["quantity"], d["rate"], request.user)
        return Response(folio_detail(b, request.user), status=status.HTTP_201_CREATED)

    @extend_schema(request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["post"])
    @transaction.atomic
    def void(self, request, pk=None):
        _need_desk(request.user)
        b = self._locked()
        c = b.charges.filter(pk=request.data.get("charge")).select_related("invoice").first()
        if c is None:
            raise ValidationError({"charge": "No such charge on this folio."})
        if c.source == FolioCharge.Source.STAY and user_level(request.user) > 4:
            raise PermissionDenied("Only the guest house manager or above may remove a room night.")
        if c.source == FolioCharge.Source.RESTAURANT:
            raise ValidationError({"detail": "This is a restaurant order. Cancel it under Restaurant > Bills, so the "
                                             "restaurant's sales stay right."})
        S.void_charge(c, request.user, str(request.data.get("reason", "")).strip())
        return Response(folio_detail(b, request.user))

    @extend_schema(request=PayIn, responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["post"])
    @transaction.atomic
    def pay(self, request, pk=None):
        _need_desk(request.user)
        b = self._locked()
        s = PayIn(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        if b.status not in (Booking.Status.CONFIRMED, Booking.Status.CHECKED_IN, Booking.Status.CHECKED_OUT,
                            Booking.Status.PENDING):
            raise ValidationError({"detail": "This booking takes no more payments."})
        if d["kind"] == "DEPOSIT" and b.status == Booking.Status.CHECKED_OUT:
            raise ValidationError({"kind": "The guest has left; take a payment, not a deposit."})
        S.record_payment(b, d["kind"], d["amount"], d["mode"], request.user, reference=d["reference"])
        return Response(folio_detail(b, request.user), status=status.HTTP_201_CREATED)

    @extend_schema(request=RefundIn, responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["post"])
    @transaction.atomic
    def refund(self, request, pk=None):
        _need_desk(request.user)
        b = self._locked()
        s = RefundIn(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        S.refund(b, d["amount"], d["mode"], request.user, d["reason"])
        return Response(folio_detail(b, request.user))

    @extend_schema(request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["post"])
    @transaction.atomic
    def return_deposit(self, request, pk=None):
        _need_desk(request.user)
        b = self._locked()
        if b.deposit_held <= 0:
            raise ValidationError({"detail": "No security deposit is held."})
        S.return_deposit(b, request.user, adjust=bool(request.data.get("adjust")))
        return Response(folio_detail(b, request.user))

    @extend_schema(request=None, responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["post"])
    @transaction.atomic
    def invoice(self, request, pk=None):
        _need_desk(request.user)
        b = self._locked()
        if b.status != Booking.Status.CHECKED_OUT:
            raise ValidationError({"detail": "The invoice is made at check-out."})
        S.issue_invoice(b, request.user)
        return Response(folio_detail(b, request.user), status=status.HTTP_201_CREATED)

    @extend_schema(request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["post"])
    @transaction.atomic
    def gateway(self, request, pk=None):
        _need_desk(request.user)
        b = self._locked()
        kind = request.data.get("kind") or "PAYMENT"
        if kind not in ("PAYMENT", "DEPOSIT"):
            raise ValidationError({"kind": "PAYMENT or DEPOSIT."})
        try:
            amount = Decimal(str(request.data.get("amount") or 0))
        except ArithmeticError:
            raise ValidationError({"amount": "Enter an amount."})
        o = S.start_gateway_order(b, amount, kind, request.user)
        data = folio_detail(b, request.user)
        data["started_order"] = {"id": o.id, "order_ref": o.order_ref, "amount": o.amount,
                                 "gateway_name": o.gateway.name, "provider": o.gateway.get_provider_display(),
                                 "merchant_id": o.gateway.merchant_id,
                                 "note": "The gateway is not connected yet. Take the payment in the gateway's own "
                                         "dashboard or payment link, then mark this order paid with its transaction id."}
        return Response(data, status=status.HTTP_201_CREATED)


class GatewayOrderViewSet(viewsets.GenericViewSet):
    queryset = GatewayOrder.objects.select_related("booking__property", "gateway")
    permission_classes = [BillingAccess]

    def get_queryset(self):
        return scope_queryset(super().get_queryset(), self.request.user)

    @extend_schema(request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["post"])
    @transaction.atomic
    def finish(self, request, pk=None):
        _need_desk(request.user)
        o = GatewayOrder.objects.select_for_update().get(pk=self.get_object().pk)
        S.finish_gateway_order(o, bool(request.data.get("paid")), str(request.data.get("gateway_txn", "")).strip(),
                               request.user)
        return Response(folio_detail(o.booking, request.user))


# -- Invoices and receipts -----------------------------------------------------------------------------

def _pdf(data: bytes, name: str) -> HttpResponse:
    r = HttpResponse(data, content_type="application/pdf")
    r["Content-Disposition"] = f'inline; filename="{name.replace("/", "-")}.pdf"'
    return r


class InvoiceViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    queryset = Invoice.objects.select_related("booking", "property", "cancels", "created_by", "account")
    permission_classes = [BillingAccess]

    def get_queryset(self):
        return scope_queryset(super().get_queryset(), self.request.user)

    def list(self, request, *args, **kwargs):
        qs = self.get_queryset()
        p = request.query_params
        if p.get("property"):
            qs = qs.filter(property_id=p["property"])
        if p.get("date_from"):
            qs = qs.filter(date__gte=_date(p["date_from"]))
        if p.get("date_to"):
            qs = qs.filter(date__lte=_date(p["date_to"]))
        for f in ("bill_to", "doc_type", "status"):
            if p.get(f):
                qs = qs.filter(**{f: p[f]})
        if p.get("account"):
            qs = qs.filter(account_id=p["account"])
        if p.get("search"):
            s = p["search"].strip()
            qs = qs.filter(Q(number__icontains=s) | Q(buyer_name__icontains=s) | Q(guest_name__icontains=s)
                           | Q(booking__booking_no__icontains=s) | Q(buyer_gstin__icontains=s))
        page = self.paginate_queryset(qs)
        paid = S.paid_by_booking([i.booking_id for i in page])
        return self.get_paginated_response([invoice_row(i, paid.get(i.booking_id, Decimal(0))) for i in page])

    def retrieve(self, request, *args, **kwargs):
        i = self.get_object()
        d = invoice_row(i, S.paid_by_booking([i.booking_id]).get(i.booking_id, Decimal(0)))
        d["lines"] = list(i.lines.values("date", "description", "sac", "quantity", "rate", "taxable_amount",
                                         "cgst_percent", "cgst_amount", "sgst_percent", "sgst_amount", "total"))
        d["can_cancel"] = accounts(request.user) and i.doc_type == "INV" and i.status == "ISSUED"
        return Response(d)

    @extend_schema(responses={(200, "application/pdf"): OpenApiTypes.BINARY})
    @action(detail=True, methods=["get"])
    def pdf(self, request, pk=None):
        i = self.get_object()
        return _pdf(invoice_pdf(i), i.number)

    @extend_schema(request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["post"])
    @transaction.atomic
    def cancel(self, request, pk=None):
        _need_accounts(request.user)
        crn = S.cancel_invoice(self.get_object(), request.user, str(request.data.get("reason", "")).strip())
        return Response(invoice_row(crn), status=status.HTTP_201_CREATED)


class PaymentViewSet(viewsets.GenericViewSet):
    queryset = Payment.objects.select_related("booking__property", "booking__guest", "booking__account", "mode",
                                              "received_by")
    permission_classes = [BillingAccess]

    def get_queryset(self):
        return scope_queryset(super().get_queryset(), self.request.user)

    @extend_schema(responses={(200, "application/pdf"): OpenApiTypes.BINARY})
    @action(detail=True, methods=["get"])
    def receipt(self, request, pk=None):
        p = self.get_object()
        return _pdf(receipt_pdf(p), p.receipt_no or f"receipt-{p.pk}")


# -- Department / company credit ----------------------------------------------------------------------

@extend_schema(responses=OpenApiTypes.OBJECT)
@api_view(["GET"])
def credit_outstanding(request):
    """Unpaid bills of departments and companies, with ageing. ?account= lists one account's bills."""
    u = request.user
    if not (can_view(u, "ACCOUNTS") or can_view(u, "CORPORATE") or can_view(u, "FRONTDESK")):
        raise PermissionDenied("Your role has no access to department credit.")
    qs = scope_queryset(Invoice.objects.all(), u)
    if request.query_params.get("property"):
        qs = qs.filter(property_id=request.query_params["property"])
    rows = S.credit_invoices(qs)
    acc_id = request.query_params.get("account")
    if acc_id:
        rows = sorted((r for r in rows if str(r["invoice"].account_id) == acc_id),
                      key=lambda r: (r["invoice"].date, r["invoice"].id))  # oldest first, as payments are shared
        return Response({"invoices": [{**invoice_row(r["invoice"], r["paid"]), "age": r["age"], "bucket": r["bucket"],
                                       "overdue": r["overdue"]} for r in rows],
                         "can_settle": accounts(u)})
    by_acc: dict[int, dict] = {}
    for r in rows:
        a = r["invoice"].account
        row = by_acc.setdefault(a.id, {"account": a.id, "account_name": a.name, "gstin": a.gstin,
                                       "credit_limit": a.credit_limit, "payment_terms_days": a.payment_terms_days,
                                       "invoices": 0, "due": Decimal(0), "overdue": Decimal(0),
                                       "0-30": Decimal(0), "31-60": Decimal(0), "61-90": Decimal(0),
                                       "90+": Decimal(0), "oldest": r["invoice"].date})
        row["invoices"] += 1
        row["due"] += r["due"]
        row[r["bucket"]] += r["due"]
        if r["overdue"]:
            row["overdue"] += r["due"]
        row["oldest"] = min(row["oldest"], r["invoice"].date)
    accs = sorted(by_acc.values(), key=lambda x: -x["due"])
    for a in accs:
        a["over_limit"] = bool(a["credit_limit"] and a["due"] > a["credit_limit"])
    total = {k: sum((a[k] for a in accs), Decimal(0)) for k in ("due", "overdue", "0-30", "31-60", "61-90", "90+")}
    return Response({"accounts": accs, "totals": total, "can_settle": accounts(u)})


@extend_schema(request=SettleIn, responses=OpenApiTypes.OBJECT)
@api_view(["POST"])
@transaction.atomic
def credit_settle(request):
    _need_accounts(request.user)
    s = SettleIn(data=request.data)
    s.is_valid(raise_exception=True)
    d = s.validated_data
    qs = scope_queryset(Invoice.objects.filter(account=d["account"], doc_type="INV", status="ISSUED"), request.user)
    if d.get("invoices"):
        qs = qs.filter(pk__in=d["invoices"])
    made = S.settle_account(list(qs), d["amount"], d["mode"], d["reference"], request.user)
    return Response({"payments": [payment_row(p) for p in made],
                     "outstanding": S.account_outstanding(d["account"], scope_queryset(Invoice.objects.all(),
                                                                                       request.user))},
                    status=status.HTTP_201_CREATED)


# -- Daily cash report -------------------------------------------------------------------------------------

@extend_schema(responses=OpenApiTypes.OBJECT)
@api_view(["GET"])
def cash_report(request):
    u = request.user
    if not (can_view(u, "FRONTDESK") or can_view(u, "ACCOUNTS")):
        raise PermissionDenied("Your role has no access to the cash report.")
    day = _date(request.query_params.get("date"), timezone.localdate())
    pays = scope_queryset(Payment.objects.all(), u)
    invs = scope_queryset(Invoice.objects.all(), u)
    food_pays = scope_queryset(RestaurantPayment.objects.all(), u)
    food_bills = scope_queryset(RestaurantBill.objects.all(), u)
    props = scope_queryset(Property.objects.filter(is_active=True), u).order_by("name")
    prop_name = "All guest houses in your area"
    pid = request.query_params.get("property") or (str(props[0].pk) if props.count() == 1 else "")
    if pid:
        prop = scope_queryset(Property.objects.all(), u).filter(pk=pid).first()
        if prop is None:
            raise ValidationError({"property": "That guest house is outside your part of the organisation."})
        pays, invs, prop_name = pays.filter(booking__property=prop), invs.filter(property=prop), prop.name
        food_pays, food_bills = food_pays.filter(bill__property=prop), food_bills.filter(property=prop)
    data = S.cash_report(pays, invs, day, food_pays, food_bills)
    data["property_name"] = prop_name
    data["properties"] = [{"id": p.id, "name": p.name, "short_name": p.short_name} for p in props]
    return Response(data)
