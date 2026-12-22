"""
Restaurant API.

    GET  /api/restaurant/orders/options/        ?property= guest houses, tables, guests in house, payment modes, rights
    GET  /api/restaurant/orders/                ?property=&status=OPEN|CLOSED|CANCELLED&settled_as=&date=&search=
    POST /api/restaurant/orders/                {property, kind: TABLE|ROOM|TAKEAWAY, table, booking, room,
                                                customer_name, note, items: [{item, quantity, note}]}
                                                opens an order and sends the items to the kitchen
    GET  /api/restaurant/orders/<id>/
    POST /api/restaurant/orders/<id>/add/       {items} another round: a new kitchen ticket
    POST /api/restaurant/orders/<id>/void_item/ {line, reason}
    POST /api/restaurant/orders/<id>/cancel/    {reason} open order: cancel; closed order: cancel the bill or take it
                                                off the room bill (manager)
    POST /api/restaurant/orders/<id>/pay/       {payments: [{mode, amount, reference}], buyer_name, buyer_gstin}
    POST /api/restaurant/orders/<id>/to_room/   {booking, room} add to the guest's room bill
    POST /api/restaurant/orders/<id>/on_plan/   {booking, room} covered by the guest's meal plan
    GET  /api/restaurant/orders/summary/        ?property=&date= sales of the day

    GET  /api/restaurant/kitchen/               ?property= tickets the kitchen still has to finish or serve
    POST /api/restaurant/kitchen/<id>/status/   {status: COOKING|READY|SERVED}
    GET  /api/restaurant/kitchen/<id>/pdf/      kitchen slip (80 mm)

    GET  /api/restaurant/bills/                 ?property=&date_from=&date_to=&search= GST bills and their credit notes
    GET  /api/restaurant/bills/<id>/pdf/        bill for an 80 mm printer; ?doc=credit_note for the credit note

    GET  /api/restaurant/menu/                  ?property=&all=1 the menu of a guest house
    POST /api/restaurant/menu/                  {property or null for the standard menu, category, name, price, is_veg}
    PATCH /api/restaurant/menu/<id>/            change the item itself (its owner only)
    POST /api/restaurant/menu/<id>/here/        {property, price, offered, sold_out} change it at one guest house

    GET, POST, PATCH /api/restaurant/tables/    tables of a guest house (manager)

Rights are explained in ``services.py``. Every list is limited to the user's part of the organisation.
"""

from __future__ import annotations

import re
from decimal import Decimal

from django.db import transaction
from django.db.models import Q
from django.http import HttpResponse
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import BasePermission
from rest_framework.response import Response

from apps.billing.api import HAND_MODES, MoneyIn
from apps.core.scoping import scope_queryset
from apps.finance.models import PaymentMode
from apps.nightaudit.dates import business_date
from apps.org.models import Property

from . import services as S
from .models import (DiningTable, KitchenTicket, MenuCategory, MenuItem, MenuItemHere, Order, OrderItem,
                     RestaurantBill)
from .pdf import bill_pdf, kot_pdf

GSTIN = re.compile(r"^\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")


class RestaurantAccess(BasePermission):
    message = "Your role has no access to the restaurant."

    def has_permission(self, request, view) -> bool:
        u = request.user
        return bool(u and u.is_authenticated and S.can_view(u))


class BillAccess(BasePermission):
    message = "Your role has no access to restaurant bills."

    def has_permission(self, request, view) -> bool:
        u = request.user
        return bool(u and u.is_authenticated and S.can_see_bills(u))


def _name(u) -> str:
    return (u.get_full_name() or u.username) if u else ""


def _date(value, default=None):
    if not value:
        return default
    try:
        return serializers.DateField().to_internal_value(value)
    except serializers.ValidationError:
        raise ValidationError({"date": "Use YYYY-MM-DD."})


def _properties(user):
    return scope_queryset(Property.objects.filter(is_active=True), user).order_by("name")


def _id(value, field: str) -> int | None:
    if value in (None, ""):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        raise ValidationError({field: "Not a valid choice."})


def _property(user, pid) -> Property:
    """The guest house asked for; without one, the user's only guest house."""
    pid = _id(pid, "property")
    if pid is None:
        props = list(_properties(user)[:2])
        if len(props) == 1:
            return props[0]
        raise ValidationError({"property": "Choose a guest house."})
    prop = _properties(user).filter(pk=pid).first()
    if prop is None:
        raise ValidationError({"property": "That guest house is not in your part of the organisation."})
    return prop


def _reason(request) -> str:
    return str(request.data.get("reason") or "").strip()


def _pdf(data: bytes, name: str) -> HttpResponse:
    r = HttpResponse(data, content_type="application/pdf")
    r["Content-Disposition"] = f'inline; filename="{name.replace("/", "-")}.pdf"'
    return r


# What the screens send --------------------------------------------------------------------------

class LineIn(serializers.Serializer):
    item = serializers.IntegerField()
    quantity = serializers.IntegerField(min_value=1, max_value=200)
    note = serializers.CharField(max_length=120, required=False, allow_blank=True, default="")


class LinesIn(serializers.Serializer):
    items = LineIn(many=True, allow_empty=False)


class OrderIn(LinesIn):
    kind = serializers.ChoiceField(choices=Order.Kind.choices)
    table = serializers.IntegerField(required=False, allow_null=True)
    booking = serializers.IntegerField(required=False, allow_null=True)
    room = serializers.IntegerField(required=False, allow_null=True)
    customer_name = serializers.CharField(max_length=120, required=False, allow_blank=True, default="")
    note = serializers.CharField(max_length=200, required=False, allow_blank=True, default="")


class PayOrderIn(serializers.Serializer):
    payments = MoneyIn(many=True, allow_empty=False)
    buyer_name = serializers.CharField(max_length=150, required=False, allow_blank=True, default="")
    buyer_gstin = serializers.CharField(max_length=15, required=False, allow_blank=True, default="")

    def validate_buyer_gstin(self, v):
        v = v.strip().upper()
        if v and not GSTIN.match(v):
            raise serializers.ValidationError("A GSTIN has 15 characters, e.g. 05AAACK1234L1Z5.")
        return v

    def validate(self, attrs):
        if attrs["buyer_gstin"] and not attrs["buyer_name"].strip():
            raise serializers.ValidationError({"buyer_name": "Enter the business name for this GSTIN."})
        return attrs


class HereIn(serializers.Serializer):
    price = serializers.DecimalField(max_digits=8, decimal_places=2, min_value=Decimal("0.01"), allow_null=True,
                                     required=False)
    offered = serializers.BooleanField(required=False)
    sold_out = serializers.BooleanField(required=False)


class MenuItemIn(serializers.ModelSerializer):
    class Meta:
        model = MenuItem
        fields = ["category", "name", "name_hi", "price", "is_veg", "display_order", "is_active"]
        extra_kwargs = {"category": {"queryset": MenuCategory.objects.filter(is_active=True)}}

    def validate_name(self, v):
        v = v.strip()
        prop = self.context["property"]
        same = MenuItem.objects.filter(name__iexact=v).filter(Q(property=prop) | Q(property=None))
        if self.instance:
            same = same.exclude(pk=self.instance.pk)
        if same.exists():
            raise serializers.ValidationError("This name is already on the menu. Change that item instead.")
        return v


class TableIn(serializers.ModelSerializer):
    class Meta:
        model = DiningTable
        fields = ["name", "seats", "display_order", "is_active"]

    def validate_name(self, v):
        same = DiningTable.objects.filter(property=self.context["property"], name__iexact=v.strip())
        if self.instance:
            same = same.exclude(pk=self.instance.pk)
        if same.exists():
            raise serializers.ValidationError("This guest house already has a table with this name.")
        return v.strip()


# Rows ---------------------------------------------------------------------------------------------

def table_row(t: DiningTable) -> dict:
    return {"id": t.id, "name": t.name, "seats": t.seats, "display_order": t.display_order, "is_active": t.is_active}


def kot_row(k: KitchenTicket) -> dict:
    o = k.order
    return {"id": k.id, "number": k.number, "date": k.date, "status": k.status, "status_name": k.get_status_display(),
            "order": o.id, "order_no": o.order_no, "place": o.place, "customer_name": o.customer_name,
            "order_note": o.note, "sent_by_name": _name(k.sent_by), "created_at": k.created_at,
            "ready_at": k.ready_at,
            "items": [{"id": i.id, "name": i.name, "quantity": i.quantity, "note": i.note, "is_void": i.is_void}
                      for i in k.items.all()]}


def order_row(o: Order, user) -> dict:
    live = [i for i in o.items.all() if not i.is_void]
    bill = getattr(o, "bill", None)
    if bill:
        total = bill.total_amount
    elif o.folio_charge_id:
        total = o.folio_charge.total
    else:
        total = S.order_total(o)["total"]
    kots = list(o.kots.all())
    acts = []
    if o.status == Order.Status.OPEN and S.can_work(user):
        acts = ["add", "void_item", "cancel"] + (["bill"] if live else [])
    if o.status == Order.Status.CLOSED and S.is_manager(user):
        acts = ["undo"]
    return {
        "id": o.id, "order_no": o.order_no, "property": o.property_id, "date": o.date, "kind": o.kind,
        "kind_name": o.get_kind_display(), "place": o.place, "table": o.table_id, "booking": o.booking_id,
        "room": o.room_id, "room_no": o.room.room_no if o.room_id else "",
        "booking_no": o.booking.booking_no if o.booking_id else "",
        "guest_name": o.booking.guest.full_name if o.booking_id else "",
        "meal_plan": o.booking.meal_plan.name if o.booking_id and S.has_meal_plan(o.booking) else "",
        "customer_name": o.customer_name, "note": o.note, "status": o.status, "status_name": o.get_status_display(),
        "settled_as": o.settled_as, "settled_name": o.get_settled_as_display(), "cancel_reason": o.cancel_reason,
        "total": total, "item_count": sum(i.quantity for i in live),
        "summary": ", ".join(f"{i.quantity} x {i.name}" for i in live),
        "bill": bill.id if bill else None, "bill_no": bill.number if bill else "",
        "credit_note_no": bill.credit_note_no if bill else "",
        "kitchen": next((s for s in ("READY", "COOKING", "NEW") if any(k.status == s for k in kots)), ""),
        "created_at": o.created_at, "closed_at": o.closed_at, "taken_by_name": _name(o.created_by), "actions": acts,
    }


def order_detail(o: Order, user) -> dict:
    o = Order.objects.select_related(*OrderViewSet.RELATED).prefetch_related("items__voided_by", "kots").get(pk=o.pk)
    kots = {k.id: k for k in o.kots.all()}
    return {**order_row(o, user), "amounts": S.order_total(o),
            "items": [{"id": i.id, "item": i.item_id, "name": i.name, "price": i.price, "quantity": i.quantity,
                       "amount": i.amount, "note": i.note, "is_void": i.is_void, "void_reason": i.void_reason,
                       "kot": i.kot_id, "kot_number": kots[i.kot_id].number, "kot_status": kots[i.kot_id].status}
                      for i in o.items.all()],
            "kots": [{"id": k.id, "number": k.number, "status": k.status, "status_name": k.get_status_display(),
                      "created_at": k.created_at} for k in kots.values()]}


def bill_row(b: RestaurantBill, user) -> dict:
    o = b.order
    return {"id": b.id, "number": b.number, "date": b.date, "property": b.property_id,
            "property_name": b.property.short_name, "order": o.id, "order_no": o.order_no, "place": o.place,
            "buyer_name": b.buyer_name, "buyer_gstin": b.buyer_gstin, "taxable_amount": b.taxable_amount,
            "cgst_amount": b.cgst_amount, "sgst_amount": b.sgst_amount, "total_amount": b.total_amount,
            "status": b.status, "status_name": b.get_status_display(), "credit_note_no": b.credit_note_no,
            "credit_note_date": b.credit_note_date, "cancel_reason": b.cancel_reason,
            "modes": ", ".join(sorted({p.mode.name for p in b.payments.all() if p.kind == "PAYMENT"})),
            "created_by_name": _name(b.created_by), "created_at": b.created_at,
            "actions": ["cancel"] if b.status == "ISSUED" and S.is_manager(user) else []}


# Orders -------------------------------------------------------------------------------------------

class OrderViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    RELATED = ("table", "room", "booking__guest", "booking__meal_plan", "bill", "folio_charge", "created_by",
               "property")
    queryset = Order.objects.select_related(*RELATED).prefetch_related("items", "kots")
    permission_classes = [RestaurantAccess]

    def get_queryset(self):
        return scope_queryset(super().get_queryset(), self.request.user)

    def _work(self) -> None:
        S.need(S.can_work(self.request.user), "Your role may look at the restaurant but not change orders.")

    def _locked(self) -> Order:
        """The order, locked so that two people cannot bill or change it at the same moment."""
        self._work()
        o = self.get_object()
        Order.objects.select_for_update().get(pk=o.pk)
        return self.get_queryset().get(pk=o.pk)

    def _done(self, o: Order, code=status.HTTP_200_OK) -> Response:
        return Response(order_detail(o, self.request.user), status=code)

    @extend_schema(responses=OpenApiTypes.OBJECT)
    @action(detail=False, methods=["get"])
    def options(self, request):
        u = request.user
        props = list(_properties(u))
        pid = _id(request.query_params.get("property"), "property")
        prop = _property(u, pid) if pid else (props[0] if props else None)
        return Response({
            "properties": [{"id": p.id, "name": p.name, "short_name": p.short_name} for p in props],
            "property": prop.id if prop else None,
            "tables": [table_row(t) for t in DiningTable.objects.filter(property=prop, is_active=True)],
            "categories": [{"id": c.id, "code": c.code, "name": c.name}
                           for c in MenuCategory.objects.filter(is_active=True)],
            "in_house": S.in_house(prop) if prop else [],
            "payment_modes": [{"id": m.id, "code": m.code, "name": m.name, "needs_reference": m.needs_reference}
                              for m in PaymentMode.objects.filter(HAND_MODES).order_by("name")],
            "rights": S.rights(u), "today": business_date(prop) if prop else timezone.localdate(),
        })

    def list(self, request, *args, **kwargs):
        p = request.query_params
        qs = self.get_queryset().filter(property=_property(request.user, p.get("property")))
        for f in ("status", "settled_as", "kind"):
            if p.get(f):
                qs = qs.filter(**{f: p[f]})
        if p.get("date"):
            qs = qs.filter(date=_date(p["date"]))
        if p.get("search"):
            s = p["search"].strip()
            qs = qs.filter(Q(order_no__icontains=s) | Q(customer_name__icontains=s) | Q(room__room_no=s)
                           | Q(bill__number__icontains=s))
        page = self.paginate_queryset(qs)
        return self.get_paginated_response([order_row(o, request.user) for o in page])

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def retrieve(self, request, pk=None):
        return self._done(self.get_object())

    @extend_schema(request=OrderIn, responses=OpenApiTypes.OBJECT)
    def create(self, request):
        self._work()
        prop = _property(request.user, request.data.get("property"))
        s = OrderIn(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        table = DiningTable.objects.filter(pk=d["table"], property=prop).first() if d.get("table") else None
        o = S.open_order(prop, d["kind"], d["items"], request.user, table=table, booking_id=d.get("booking"),
                         room_id=d.get("room"), customer_name=d["customer_name"], note=d["note"])
        return self._done(o, status.HTTP_201_CREATED)

    @extend_schema(request=LinesIn, responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["post"])
    @transaction.atomic
    def add(self, request, pk=None):
        o = self._locked()
        s = LinesIn(data=request.data)
        s.is_valid(raise_exception=True)
        S.send_to_kitchen(o, s.validated_data["items"], request.user)
        return self._done(o)

    @extend_schema(request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["post"])
    @transaction.atomic
    def void_item(self, request, pk=None):
        o = self._locked()
        line = OrderItem.objects.filter(order=o, pk=_id(request.data.get("line"), "line")) \
            .select_related("order", "kot").first()
        if line is None:
            raise ValidationError({"line": "No such item on this order."})
        S.void_item(line, request.user, _reason(request))
        return self._done(o)

    @extend_schema(request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["post"])
    @transaction.atomic
    def cancel(self, request, pk=None):
        o = self._locked()
        if o.status == Order.Status.CLOSED:
            S.need(S.is_manager(request.user), "Only the property manager or above may cancel a closed order.")
            S.undo_closed(o, request.user, _reason(request))
        else:
            S.cancel_order(o, request.user, _reason(request))
        return self._done(o)

    @extend_schema(request=PayOrderIn, responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["post"])
    @transaction.atomic
    def pay(self, request, pk=None):
        o = self._locked()
        s = PayOrderIn(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        S.pay_order(o, d["payments"], request.user, d["buyer_name"].strip(), d["buyer_gstin"])
        return self._done(o)

    @extend_schema(request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["post"])
    @transaction.atomic
    def to_room(self, request, pk=None):
        o = self._locked()
        S.post_to_room(o, request.user, _id(request.data.get("booking"), "booking"),
                       _id(request.data.get("room"), "room"))
        return self._done(o)

    @extend_schema(request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["post"])
    @transaction.atomic
    def on_plan(self, request, pk=None):
        o = self._locked()
        S.close_on_plan(o, request.user, _id(request.data.get("booking"), "booking"),
                        _id(request.data.get("room"), "room"))
        return self._done(o)

    @extend_schema(responses=OpenApiTypes.OBJECT)
    @action(detail=False, methods=["get"])
    def summary(self, request):
        prop = _property(request.user, request.query_params.get("property"))
        return Response(S.day_summary(prop, _date(request.query_params.get("date"), business_date(prop))))


# Kitchen ------------------------------------------------------------------------------------------

class KitchenViewSet(viewsets.GenericViewSet):
    queryset = KitchenTicket.objects.select_related("order__table", "order__room", "sent_by", "property") \
        .prefetch_related("items")
    permission_classes = [RestaurantAccess]
    pagination_class = None

    def get_queryset(self):
        return scope_queryset(super().get_queryset(), self.request.user)

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def list(self, request):
        prop = _property(request.user, request.query_params.get("property"))
        qs = self.get_queryset().filter(property=prop, status__in=KitchenTicket.ACTIVE)
        return Response({"tickets": [kot_row(k) for k in qs], "now": timezone.now(), "rights": S.rights(request.user)})

    @extend_schema(request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["post"])
    @transaction.atomic
    def status(self, request, pk=None):
        S.need(S.can_work(request.user), "Your role may look at the kitchen list but not change it.")
        KitchenTicket.objects.select_for_update().get(pk=self.get_object().pk)
        k = self.get_object()
        S.move_kot(k, str(request.data.get("status") or ""))
        return Response(kot_row(k))

    @extend_schema(responses={(200, "application/pdf"): OpenApiTypes.BINARY})
    @action(detail=True, methods=["get"])
    def pdf(self, request, pk=None):
        k = self.get_object()
        return _pdf(kot_pdf(k), f"KOT-{k.date}-{k.number}")


# Bills --------------------------------------------------------------------------------------------

class RestaurantBillViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    queryset = RestaurantBill.objects.select_related("order__table", "order__room", "property", "created_by") \
        .prefetch_related("payments__mode")
    permission_classes = [BillAccess]

    def get_queryset(self):
        return scope_queryset(super().get_queryset(), self.request.user)

    def list(self, request, *args, **kwargs):
        qs, p = self.get_queryset(), request.query_params
        if p.get("property"):
            qs = qs.filter(property=_property(request.user, p["property"]))
        if p.get("date_from"):
            qs = qs.filter(date__gte=_date(p["date_from"]))
        if p.get("date_to"):
            qs = qs.filter(date__lte=_date(p["date_to"]))
        if p.get("search"):
            s = p["search"].strip()
            qs = qs.filter(Q(number__icontains=s) | Q(buyer_name__icontains=s) | Q(buyer_gstin__icontains=s)
                           | Q(order__order_no__icontains=s) | Q(credit_note_no__icontains=s))
        page = self.paginate_queryset(qs)
        return self.get_paginated_response([bill_row(b, request.user) for b in page])

    @extend_schema(responses={(200, "application/pdf"): OpenApiTypes.BINARY})
    @action(detail=True, methods=["get"])
    def pdf(self, request, pk=None):
        b = self.get_object()
        note = request.query_params.get("doc") == "credit_note"
        if note and not b.credit_note_no:
            raise ValidationError({"detail": "This bill has no credit note."})
        return _pdf(bill_pdf(b, credit_note=note), b.credit_note_no if note else b.number)


# Menu and tables ----------------------------------------------------------------------------------

class MenuViewSet(viewsets.GenericViewSet):
    queryset = MenuItem.objects.select_related("category", "property")
    permission_classes = [RestaurantAccess]
    pagination_class = None

    def _item(self, pk) -> MenuItem:
        """A standard item, or one of a guest house the user can see."""
        item = self.queryset.filter(pk=_id(pk, "item")).filter(
            Q(property=None) | Q(property__in=_properties(self.request.user))).first()
        if item is None:
            raise ValidationError({"item": "No such menu item."})
        return item

    def _need_owner(self, prop) -> None:
        if prop is None:
            S.need(S.can_edit_standard_menu(self.request.user), "Only head office changes the standard menu. You can "
                                                                "set your own price or add your own item.")
        else:
            S.need(S.is_manager(self.request.user), "Only the property manager or above changes the menu.")

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def list(self, request):
        prop = _property(request.user, request.query_params.get("property"))
        return Response({"items": S.menu_for(prop, everything=bool(request.query_params.get("all")))})

    @extend_schema(request=MenuItemIn, responses=OpenApiTypes.OBJECT)
    def create(self, request):
        prop = _property(request.user, request.data["property"]) if request.data.get("property") else None
        self._need_owner(prop)
        s = MenuItemIn(data=request.data, context={"property": prop})
        s.is_valid(raise_exception=True)
        i = s.save(property=prop, created_by=request.user, updated_by=request.user)
        return Response({"id": i.id, **s.data}, status=status.HTTP_201_CREATED)

    @extend_schema(request=MenuItemIn, responses=OpenApiTypes.OBJECT)
    def partial_update(self, request, pk=None):
        i = self._item(pk)
        self._need_owner(i.property)
        s = MenuItemIn(i, data=request.data, partial=True, context={"property": i.property})
        s.is_valid(raise_exception=True)
        s.save(updated_by=request.user)
        return Response({"id": i.id, **s.data})

    @extend_schema(request=HereIn, responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["post"])
    @transaction.atomic
    def here(self, request, pk=None):
        prop = _property(request.user, request.data.get("property"))
        i = self._item(pk)
        if i.property_id not in (None, prop.id):
            raise ValidationError({"item": "That item belongs to another guest house."})
        s = HereIn(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        S.need(S.can_work(request.user), "Your role may not change the menu.")
        if "price" in d or "offered" in d:
            self._need_owner(prop)
        h, _ = MenuItemHere.objects.get_or_create(property=prop, item=i, defaults={"created_by": request.user})
        if "price" in d:
            h.price = d["price"]
        if "offered" in d:
            h.offered = d["offered"]
        if "sold_out" in d:
            h.sold_out_on = timezone.localdate() if d["sold_out"] else None
        h.updated_by = request.user
        h.save()
        return Response(next(m for m in S.menu_for(prop, everything=True) if m["id"] == i.id)
                        if i.is_active and i.category.is_active else {"id": i.id})


class TableViewSet(viewsets.GenericViewSet):
    queryset = DiningTable.objects.select_related("property")
    permission_classes = [RestaurantAccess]
    pagination_class = None

    def get_queryset(self):
        return scope_queryset(super().get_queryset(), self.request.user)

    def _manager(self) -> None:
        S.need(S.is_manager(self.request.user), "Only the property manager or above changes the tables.")

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def list(self, request):
        prop = _property(request.user, request.query_params.get("property"))
        return Response({"tables": [table_row(t) for t in self.get_queryset().filter(property=prop)]})

    @extend_schema(request=TableIn, responses=OpenApiTypes.OBJECT)
    def create(self, request):
        self._manager()
        prop = _property(request.user, request.data.get("property"))
        s = TableIn(data=request.data, context={"property": prop})
        s.is_valid(raise_exception=True)
        last = DiningTable.objects.filter(property=prop).order_by("-display_order").first()
        extra = {} if "display_order" in s.validated_data else {
            "display_order": last.display_order + 1 if last else 1}
        t = s.save(property=prop, created_by=request.user, updated_by=request.user, **extra)
        return Response(table_row(t), status=status.HTTP_201_CREATED)

    @extend_schema(request=TableIn, responses=OpenApiTypes.OBJECT)
    def partial_update(self, request, pk=None):
        self._manager()
        t = self.get_object()
        s = TableIn(t, data=request.data, partial=True, context={"property": t.property})
        s.is_valid(raise_exception=True)
        if s.validated_data.get("is_active") is False and t.orders.filter(status=Order.Status.OPEN).exists():
            raise ValidationError({"detail": f"Table {t.name} has an open order. Bill it first."})
        s.save(updated_by=request.user)
        return Response(table_row(t))
