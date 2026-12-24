"""
Bookings API.

    GET   /api/bookings/                     booking register in the user's scope
                                             ?view=arrivals|in_house|departures|upcoming|pending
                                             ?status= ?property= ?date_from= ?date_to= ?search=
    POST  /api/bookings/                     make a booking (may wait for approval)
    GET   /api/bookings/<id>/                one booking with rooms, approvals, payments and allowed actions
                                             ?account= ?official=1 (every booking with an account)
    PATCH /api/bookings/<id>/                change dates, rooms, guests or guest details
    GET   /api/bookings/options/             lists the booking form needs (guest categories, channels...)
    GET   /api/bookings/availability/        ?property=&check_in=&check_out=&guest_category= free rooms + rates
    POST  /api/bookings/quote/               price a stay without saving it
    GET   /api/bookings/guest_lookup/        ?mobile= has this guest stayed before, VIP, note, block list
    POST  /api/bookings/<id>/cancel/         cancel; refund from the cancellation policy
    POST  /api/bookings/<id>/check_in/       assign rooms and check in (front desk)
    POST  /api/bookings/<id>/check_out/      settle and check out (front desk)
    POST  /api/bookings/<id>/no_show/        mark a guest who never came
    POST  /api/bookings/<id>/payments/       record a payment
    POST  /api/bookings/<id>/members/        {members: [{name, designation}]} names in a group, until check-out
    GET   /api/bookings/<id>/letter/         allotment letter (PDF) for a department, company or requisition
    GET   /api/bookings/calendar/            ?property=&start=&days= room-by-night grid (see calendar.py)
    GET   /api/govt-quotas/                  govt room quotas in the user's scope (?property=)
    POST  /api/govt-quotas/                  add a quota (Super admin only); PATCH /api/govt-quotas/<id>/ to change
    GET   /api/approvals/                    approval requests in the user's scope (?status=PENDING)
    POST  /api/approvals/<id>/decide/        {"decision": "approve" | "reject", "note": "..."}
"""

from __future__ import annotations

from decimal import Decimal

from django.db import transaction
from django.db.models import Count, Q
from django.http import HttpResponse
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response

from apps.billing import credit as C
from apps.billing import services as B
from apps.core.api import ScopedModelViewSet
from apps.core.permissions import ModulePermission
from apps.core.scoping import FULL, can_edit_model, is_super, module_access, scope_queryset
from apps.channels.models import BookingSource
from apps.finance.models import PaymentMode
from apps.geography.models import IdProofType
from apps.guests.models import Account, GovtGrade, GuestCategory
from apps.housekeeping import services as HK
from apps.nightaudit.dates import hotel_night
from apps.org.models import Property
from apps.restaurant.services import open_orders_of
from apps.rooms.models import PropertyRoomCategory, Room, RoomCategory
from apps.tariffs.models import CancellationReason, DiscountType, MealPlan

from . import formc as F
from . import guests as G
from . import services as S
from .calendar import room_calendar
from .models import ApprovalRequest, Booking, BookingRoom, GovtQuota, GroupMember, Guest, Payment

ACTIVE = {"is_active": True}
ZERO = Decimal(0)


def _fk(model, **filters):
    return serializers.PrimaryKeyRelatedField(queryset=model.objects.filter(**filters))


class GuestIn(serializers.Serializer):
    full_name = serializers.CharField(max_length=150)
    mobile = serializers.RegexField(r"^\+?[0-9 -]{8,15}$", error_messages={"invalid": "Enter a valid mobile number."})
    email = serializers.EmailField(required=False, allow_blank=True)
    id_proof_type = serializers.PrimaryKeyRelatedField(queryset=IdProofType.objects.filter(**ACTIVE),
                                                       required=False, allow_null=True)
    id_proof_no = serializers.CharField(max_length=40, required=False, allow_blank=True)
    address = serializers.CharField(required=False, allow_blank=True)
    city = serializers.CharField(max_length=80, required=False, allow_blank=True)
    designation = serializers.CharField(max_length=120, required=False, allow_blank=True)


class GuestPatchIn(GuestIn):
    """Guest details inside a changed booking: only what is sent changes."""

    full_name = serializers.CharField(max_length=150, required=False)
    mobile = serializers.RegexField(r"^\+?[0-9 -]{8,15}$", required=False,
                                    error_messages={"invalid": "Enter a valid mobile number."})


class RoomsIn(serializers.Serializer):
    room_category = _fk(RoomCategory, **ACTIVE)
    quantity = serializers.IntegerField(min_value=0, max_value=60)


class MemberIn(serializers.Serializer):
    name = serializers.CharField(max_length=150)
    designation = serializers.CharField(max_length=120, required=False, allow_blank=True, default="")


class PaymentIn(serializers.Serializer):
    amount = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0.01"))
    # "Bill to account" happens by itself at check-out and "Online" goes through a gateway order (billing app).
    mode = serializers.PrimaryKeyRelatedField(
        queryset=PaymentMode.objects.filter(is_active=True).exclude(code__in=["BILLTO", "ONLINE"]))
    reference = serializers.CharField(max_length=80, required=False, allow_blank=True)
    kind = serializers.ChoiceField(choices=["PAYMENT", "DEPOSIT"], required=False, default="PAYMENT")

    def validate(self, attrs):
        if attrs["mode"].needs_reference and not attrs.get("reference"):
            raise serializers.ValidationError({"reference": f"{attrs['mode'].name} needs a reference number."})
        return attrs


class StayIn(serializers.Serializer):
    """The parts of a booking that decide price and availability."""

    property = _fk(Property, **ACTIVE)
    check_in = serializers.DateField()
    check_out = serializers.DateField()
    rooms = RoomsIn(many=True)
    adults = serializers.IntegerField(min_value=1, max_value=200, default=1)
    children = serializers.IntegerField(min_value=0, max_value=100, default=0)
    guest_category = _fk(GuestCategory, **ACTIVE)
    govt_grade = serializers.PrimaryKeyRelatedField(queryset=GovtGrade.objects.filter(**ACTIVE), required=False,
                                                    allow_null=True)
    meal_plan = serializers.PrimaryKeyRelatedField(queryset=MealPlan.objects.filter(is_active=True, offered=True),
                                                   required=False, allow_null=True)
    discount_type = serializers.PrimaryKeyRelatedField(queryset=DiscountType.objects.filter(**ACTIVE),
                                                       required=False, allow_null=True)
    discount_percent = serializers.DecimalField(max_digits=5, decimal_places=2, min_value=Decimal(0),
                                                max_value=Decimal(100), required=False, default=Decimal(0))
    account = serializers.PrimaryKeyRelatedField(queryset=Account.objects.filter(**ACTIVE), required=False,
                                                 allow_null=True)
    pay_at_desk = serializers.BooleanField(required=False, default=False)
    members = MemberIn(many=True, required=False)

    def validate(self, attrs):
        user = self.context["request"].user
        if not scope_queryset(Property.objects.filter(pk=attrs["property"].pk), user).exists():
            raise serializers.ValidationError({"property": "That guest house is outside your part of the organisation."})
        rooms = {}
        for r in attrs["rooms"]:
            rooms[r["room_category"].id] = rooms.get(r["room_category"].id, 0) + r["quantity"]
        attrs["room_map"] = rooms
        dt, pct = attrs.get("discount_type"), attrs.get("discount_percent") or Decimal(0)
        if dt and not pct:
            pct = attrs["discount_percent"] = dt.value if dt.is_percent else Decimal(0)
        if pct and not dt:
            raise serializers.ValidationError({"discount_type": "Choose the kind of discount."})
        if dt and dt.max_percent and pct > dt.max_percent:
            raise serializers.ValidationError({"discount_percent": f"{dt.name} is at most {dt.max_percent:g}%."})
        grade = attrs.get("govt_grade")
        if grade and attrs["guest_category"].tariff_basis == "public":
            raise serializers.ValidationError({"govt_grade": "A govt grade applies only to govt guest categories."})
        acc = attrs.get("account")
        if acc and acc.govt_grade_id and not grade and attrs["guest_category"].tariff_basis != "public":
            attrs["govt_grade"] = acc.govt_grade
        # The discount head office agreed with this account comes off by itself and needs no approval.
        attrs["agreed_rate"] = bool(acc and acc.discount_percent and not dt
                                    and attrs["guest_category"].tariff_basis == "public")
        if attrs["agreed_rate"]:
            attrs["discount_percent"] = acc.discount_percent
        people = len(attrs.get("members") or [])
        if people and people + 1 > attrs["adults"] + attrs["children"]:
            raise serializers.ValidationError({"adults": f"{people + 1} people are named (with the leader), but the "
                                                         f"booking is for {attrs['adults'] + attrs['children']}."})
        return attrs


class BookingIn(StayIn):
    source = _fk(BookingSource, **ACTIVE)
    requisition_ref = serializers.CharField(max_length=80, required=False, allow_blank=True)
    ota_ref = serializers.CharField(max_length=60, required=False, allow_blank=True)
    purpose = serializers.CharField(max_length=200, required=False, allow_blank=True)
    special_requests = serializers.CharField(required=False, allow_blank=True)
    guest = GuestIn()
    advance = PaymentIn(required=False, allow_null=True)

    def validate(self, attrs):
        attrs = super().validate(attrs)
        cat = attrs["guest_category"]
        if cat.needs_requisition and not attrs.get("requisition_ref"):
            raise serializers.ValidationError({"requisition_ref": f"{cat.name} needs the requisition or letter number."})
        if attrs["source"].channel_type == "ota" and not attrs.get("ota_ref"):
            raise serializers.ValidationError({"ota_ref": "Enter the OTA's booking reference."})
        return attrs


class ModifyIn(serializers.Serializer):
    check_in = serializers.DateField(required=False)
    check_out = serializers.DateField(required=False)
    rooms = RoomsIn(many=True, required=False)
    adults = serializers.IntegerField(min_value=1, max_value=200, required=False)
    children = serializers.IntegerField(min_value=0, max_value=100, required=False)
    meal_plan = serializers.PrimaryKeyRelatedField(queryset=MealPlan.objects.filter(is_active=True, offered=True),
                                                   required=False, allow_null=True)
    purpose = serializers.CharField(max_length=200, required=False, allow_blank=True)
    special_requests = serializers.CharField(required=False, allow_blank=True)
    requisition_ref = serializers.CharField(max_length=80, required=False, allow_blank=True)
    guest = GuestPatchIn(required=False)


def _errors(errs: dict):
    if errs:
        raise ValidationError(errs)


def _guest_for(data: dict, user) -> Guest:
    g = G.find(data["mobile"], data["full_name"])
    if g is None:
        g = Guest(created_by=user)
    for k, v in data.items():
        if v not in (None, "") or not getattr(g, k, None):
            setattr(g, k, v.strip() if isinstance(v, str) else v)
    g.updated_by = user
    g.save()
    return g


def _actions(user, b: Booking) -> list[str]:
    if not can_edit_model(user, Booking):
        return []
    today = timezone.localdate()
    desk = is_super(user) or module_access(user, "FRONTDESK") == FULL
    st = Booking.Status
    out = []
    if b.status in (st.PENDING, st.CONFIRMED):
        out += ["modify", "cancel"]
    if desk and b.status == st.CONFIRMED and any(b.check_in <= d < b.check_out for d in {today, hotel_night()}):
        out.append("check_in")
    if desk and b.status == st.CONFIRMED and b.check_in < today:
        out.append("no_show")
    if desk and b.status == st.CHECKED_IN:
        out.append("check_out")
    if b.status in (st.PENDING, st.CONFIRMED, st.CHECKED_IN, st.CHECKED_OUT) and b.balance > B.SETTLED:
        out.append("pay")
    if b.account_id and b.status in (st.PENDING, st.CONFIRMED, st.CHECKED_IN):
        out.append("members")
    return out


def has_letter(b: Booking) -> bool:
    """An allotment letter goes to a department or company once the rooms are confirmed."""
    return bool(b.account_id or b.requisition_ref) and b.status in Booking.SOLD


def booking_row(b: Booking) -> dict:
    return {
        "id": b.id, "booking_no": b.booking_no, "status": b.status, "status_name": b.get_status_display(),
        "property": b.property_id, "property_name": b.property.short_name,
        "guest_name": b.guest.full_name, "guest_mobile": b.guest.mobile,
        "guest_category": b.guest_category_id, "guest_category_name": b.guest_category.name,
        "rate_type": b.rate_type, "source_name": b.source.name, "source_colour": b.source.colour,
        "check_in": b.check_in, "check_out": b.check_out, "nights": b.nights,
        "adults": b.adults, "children": b.children,
        "rooms_count": b.rooms_count if hasattr(b, "rooms_count") else b.rooms.count(),
        "total_amount": b.total_amount, "created_at": b.created_at,
        "account": b.account_id, "account_name": str(b.account or ""), "pay_at_desk": b.pay_at_desk,
        "requisition_ref": b.requisition_ref, "purpose": b.purpose,
    }


def booking_detail(b: Booking, user) -> dict:
    d = booking_row(b)
    g = b.guest
    blocked = G.block_of(g)
    d.update({
        "guest": {"id": g.id, "full_name": g.full_name, "mobile": g.mobile, "email": g.email,
                  "id_proof_type": g.id_proof_type_id, "id_proof_type_name": str(g.id_proof_type or ""),
                  "id_proof_no": g.id_proof_no, "address": g.address, "city": g.city, "designation": g.designation,
                  "is_vip": g.pk in G.vips([g.pk], user), "staff_note": g.staff_note,
                  "blocked": G.block_text(blocked) if blocked else ""},
        "form_c": F.summary(b, user),
        "source": b.source_id,
        "members": [{"name": m.name, "designation": m.designation} for m in b.members.all()],
        "has_letter": has_letter(b),
        "govt_grade": b.govt_grade_id, "govt_grade_name": str(b.govt_grade or ""),
        "ota_ref": b.ota_ref,
        "special_requests": b.special_requests, "from_channel": b.from_channel,
        "commission_amount": b.commission_amount,
        "channel_notes": list(b.channel_messages.filter(status="ATTENTION").values_list("text", flat=True)),
        "meal_plan": b.meal_plan_id, "meal_plan_name": str(b.meal_plan or "Room only"),
        "discount_type_name": str(b.discount_type or ("agreed rate" if b.discount_percent else "")),
        "discount_percent": b.discount_percent,
        "room_amount": b.room_amount, "discount_amount": b.discount_amount, "extra_amount": b.extra_amount,
        "meal_amount": b.meal_amount, "tax_amount": b.tax_amount,
        "paid_amount": b.paid_amount, "balance": b.balance,
        "refund_amount": b.refund_amount, "refund_status": b.refund_status,
        "cancel_reason_name": str(b.cancel_reason or ""), "cancel_note": b.cancel_note,
        "checked_in_at": b.checked_in_at, "checked_out_at": b.checked_out_at, "cancelled_at": b.cancelled_at,
        "created_by_name": b.created_by.get_full_name() if b.created_by_id else "",
        "property_check_in_time": b.property.check_in_time, "property_check_out_time": b.property.check_out_time,
        "lines": [{"id": ln.id, "room_category": ln.room_category_id, "room_category_name": ln.room_category.short_name,
                   "sold_per_bed": ln.room_category.sold_per_bed,
                   "room": ln.room_id, "room_no": ln.room.room_no if ln.room_id else None,
                   "rate": ln.rate, "net_rate": ln.net_rate}
                  for ln in b.rooms.select_related("room_category", "room")],
        "approvals": [approval_row(a, user) for a in b.approvals.select_related(
            "approval_type", "requested_by", "decided_by", "booking__property", "booking__guest")],
        "bill_total": b.bill_total, "deposit_held": b.deposit_held,
        "payments": [{"id": p.id, "kind": p.kind, "kind_name": p.get_kind_display(), "amount": p.amount,
                      "mode_name": p.mode.name, "receipt_no": p.receipt_no, "adjustment": p.adjustment,
                      "reference": p.reference, "created_at": p.created_at,
                      "received_by_name": p.received_by.get_full_name() if p.received_by_id else ""}
                     for p in b.payments.select_related("mode", "received_by")],
        "actions": _actions(user, b),
    })
    return d


def approval_row(a: ApprovalRequest, user) -> dict:
    ok, why = S.can_decide(user, a)
    b = a.booking
    return {
        "id": a.id, "type": a.approval_type.code, "type_name": a.approval_type.name, "status": a.status,
        "status_name": a.get_status_display(), "amount": a.amount, "percent": a.percent, "reason": a.reason,
        "requested_by_name": a.requested_by.get_full_name() if a.requested_by_id else "",
        "requested_at": a.requested_at, "decided_by_name": a.decided_by.get_full_name() if a.decided_by_id else "",
        "decided_at": a.decided_at, "note": a.note, "can_decide": ok, "why_not": why,
        "booking": b.id, "booking_no": b.booking_no, "property_name": b.property.short_name,
        "guest_name": b.guest.full_name, "check_in": b.check_in, "check_out": b.check_out,
        "booking_total": b.total_amount,
    }


def _replace_lines(booking: Booking, quote: S.Quote) -> None:
    booking.rooms.all().delete()
    BookingRoom.objects.bulk_create([
        BookingRoom(booking=booking, room_category_id=ln["room_category"], rate=ln["rate"], net_rate=ln["net_rate"],
                    night_rates=ln["nights"])
        for ln in quote.lines
    ])
    for f in ("room_amount", "discount_amount", "extra_amount", "meal_amount", "tax_amount", "total_amount"):
        setattr(booking, f, getattr(quote, f))
    booking.rate_type = quote.rate_type
    booking.commission_amount = S.commission_for(booking.source, quote)


def _lock_property(prop_id):
    """Serialise bookings for one guest house so two desks cannot sell the last room twice."""
    Property.objects.select_for_update().filter(pk=prop_id).first()


def _set_members(b: Booking, members) -> None:
    b.members.all().delete()
    GroupMember.objects.bulk_create([GroupMember(booking=b, name=m["name"].strip(),
                                                 designation=m.get("designation", "").strip()) for m in members])


@transaction.atomic
def create_booking(data: dict, request) -> Booking:
    """Check, price and save a booking. Used by the booking screens and by requisitions (corporate app)."""
    s = BookingIn(data=data, context={"request": request})
    s.is_valid(raise_exception=True)
    d = s.validated_data
    user = request.user
    prop = d["property"]
    members = d.get("members") or []
    _lock_property(prop.id)
    if d.get("account"):  # two bookings at once must not both use the last of an account's credit
        Account.objects.select_for_update().filter(pk=d["account"].pk).first()
    _errors(S.check_stay(prop, d["check_in"], d["check_out"], d["room_map"], d.get("govt_grade"),
                         rate_type=S.rate_type_for(d["guest_category"], d.get("govt_grade")),
                         officers=1 + len(members)))
    q = S.price(prop, d["check_in"], d["check_out"], d["room_map"], d["guest_category"], d["adults"],
                d["children"], d.get("meal_plan"), d["discount_percent"], d.get("govt_grade"))
    _errors(q.errors)
    guest = _guest_for(d["guest"], user)
    needed = S.approvals_needed(user, q.rate_type, ZERO if d["agreed_rate"] else d["discount_percent"],
                                d.get("discount_type"), d["guest_category"])
    b = Booking(
        property=prop, guest=guest, guest_category=d["guest_category"], source=d["source"],
        account=d.get("account"), pay_at_desk=bool(d.get("account") and d["pay_at_desk"]),
        govt_grade=d.get("govt_grade"), requisition_ref=d.get("requisition_ref", ""),
        ota_ref=d.get("ota_ref", ""), purpose=d.get("purpose", ""), special_requests=d.get("special_requests", ""),
        check_in=d["check_in"], check_out=d["check_out"], adults=d["adults"], children=d["children"],
        meal_plan=d.get("meal_plan"), discount_type=d.get("discount_type"),
        discount_percent=d["discount_percent"],
        status=Booking.Status.PENDING if needed else Booking.Status.CONFIRMED,
        created_by=user, updated_by=user,
    )
    for f in ("room_amount", "discount_amount", "extra_amount", "meal_amount", "tax_amount", "total_amount"):
        setattr(b, f, getattr(q, f))
    b.rate_type = q.rate_type
    b.commission_amount = S.commission_for(b.source, q)
    b.save()
    BookingRoom.objects.bulk_create([
        BookingRoom(booking=b, room_category_id=ln["room_category"], rate=ln["rate"], net_rate=ln["net_rate"],
                    night_rates=ln["nights"])
        for ln in q.lines
    ])
    _set_members(b, members)
    S.create_approvals(b, user, needed)
    adv = d.get("advance")
    if adv:
        B.record_payment(b, adv.get("kind", "PAYMENT"), adv["amount"], adv["mode"], user,
                         reference=adv.get("reference", ""), note="Advance with the booking")
    G.check_booking(b, user)
    C.check_booking(b, user)
    return b


class BookingViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    queryset = Booking.objects.select_related("property", "guest", "guest_category", "source", "account")
    permission_classes = [ModulePermission]
    module = "BOOKINGS"
    serializer_class = BookingIn

    def get_queryset(self):
        return scope_queryset(super().get_queryset(), self.request.user)

    def list(self, request, *args, **kwargs):
        qs = self.get_queryset().annotate(rooms_count=Count("rooms"))
        p = request.query_params
        today = timezone.localdate()
        view = p.get("view")
        st = Booking.Status
        if view == "arrivals":
            qs = qs.filter(check_in=today, status__in=[st.CONFIRMED, st.PENDING, st.CHECKED_IN])
        elif view == "in_house":
            qs = qs.filter(status=st.CHECKED_IN)
        elif view == "departures":
            qs = qs.filter(Q(status=st.CHECKED_IN, check_out__lte=today) | Q(status=st.CHECKED_OUT, check_out=today))
        elif view == "upcoming":
            qs = qs.filter(check_in__gte=today, status__in=[st.CONFIRMED, st.PENDING])
        elif view == "pending":
            qs = qs.filter(status=st.PENDING)
        if p.get("status"):
            qs = qs.filter(status__in=p["status"].split(","))
        if p.get("property"):
            qs = qs.filter(property_id=p["property"])
        if p.get("account"):
            qs = qs.filter(account_id=p["account"])
        if p.get("official") == "1":
            qs = qs.filter(account__isnull=False)
        if p.get("date_from"):
            qs = qs.filter(check_out__gt=p["date_from"])
        if p.get("date_to"):
            qs = qs.filter(check_in__lte=p["date_to"])
        if p.get("search"):
            s = p["search"].strip()
            qs = qs.filter(Q(booking_no__icontains=s) | Q(guest__full_name__icontains=s) | Q(guest__mobile__icontains=s)
                           | Q(ota_ref__icontains=s) | Q(requisition_ref__icontains=s) | Q(account__name__icontains=s))
        qs = qs.order_by("check_in", "id") if view in ("arrivals", "upcoming", "in_house", "departures") \
            else qs.order_by("-check_in", "-id")
        page = self.paginate_queryset(qs)
        return self.get_paginated_response([booking_row(b) for b in page])

    def retrieve(self, request, *args, **kwargs):
        return Response(booking_detail(self.get_object(), request.user))

    # -- form helpers -----------------------------------------------------------------------
    @extend_schema(responses=OpenApiTypes.OBJECT)
    @action(detail=False, methods=["get"])
    def options(self, request):
        """Everything the booking form needs, already limited to the user's scope."""
        u = request.user

        def rows(qs, *extra):
            return [{"id": o.id, "code": getattr(o, "code", ""), "name": str(o),
                     **{k: getattr(o, k) for k in extra}} for o in qs]

        props = scope_queryset(Property.objects.filter(is_active=True, open_for_booking=True), u).order_by("name")
        return Response({
            "properties": [{"id": p.id, "name": p.name, "short_name": p.short_name} for p in props],
            "guest_categories": rows(GuestCategory.objects.filter(**ACTIVE), "tariff_basis", "needs_id",
                                     "needs_requisition"),
            "sources": rows(BookingSource.objects.filter(**ACTIVE), "channel_type"),
            "meal_plans": rows(MealPlan.objects.filter(is_active=True, offered=True), "price_per_person"),
            "discount_types": rows(DiscountType.objects.filter(**ACTIVE), "is_percent", "value", "max_percent",
                                   "needs_approval"),
            "accounts": [{"id": a.id, "code": a.code, "name": a.name, "type_code": a.type.code,
                          "govt_grade_id": a.govt_grade_id, "discount_percent": a.discount_percent}
                         for a in Account.objects.filter(**ACTIVE).select_related("type")],
            "govt_grades": rows(GovtGrade.objects.filter(**ACTIVE), "max_nights", "max_rooms", "rate_type"),
            "id_proof_types": rows(IdProofType.objects.filter(**ACTIVE)),
            "payment_modes": rows(PaymentMode.objects.filter(**ACTIVE).exclude(code__in=["BILLTO", "ONLINE"]),
                                  "needs_reference"),
            "cancellation_reasons": rows(CancellationReason.objects.filter(**ACTIVE), "full_refund"),
            "my_limits": {"govt_rate_eligible": bool(is_super(u) or u.govt_rate_eligible),
                          "discount_percent": S.own_discount_limit(u)},
        })

    @extend_schema(responses=OpenApiTypes.OBJECT)
    @action(detail=False, methods=["get"])
    def availability(self, request):
        p = request.query_params
        try:
            prop = scope_queryset(Property.objects.all(), request.user).get(pk=p.get("property"))
            ci = serializers.DateField().to_internal_value(p.get("check_in"))
            co = serializers.DateField().to_internal_value(p.get("check_out"))
        except (Property.DoesNotExist, ValueError, serializers.ValidationError):
            raise ValidationError({"detail": "Give property, check_in and check_out (YYYY-MM-DD)."})
        if co <= ci:
            raise ValidationError({"check_out": "Check-out must be after check-in."})
        gc = p.get("guest_category") or ""
        cat = (GuestCategory.objects.filter(pk=gc).first() if gc.isdigit() else None) \
            or GuestCategory.objects.filter(tariff_basis="public").first()
        free = S.availability(prop, ci, co, govt=S.is_govt_rate(S.rate_type_for(cat)))
        out = []
        for row in sorted(free.values(), key=lambda r: r["room_category"]):
            q = S.price(prop, ci, co, {row["room_category"]: 1}, cat, adults=1)
            row["rate"] = q.lines[0]["rate"] if q.lines else None
            out.append(row)
        order = {c.id: c.display_order for c in RoomCategory.objects.all()}
        out.sort(key=lambda r: order.get(r["room_category"], 99))
        return Response({"property": prop.id, "check_in": ci, "check_out": co, "nights": (co - ci).days,
                         "rate_type": S.rate_type_for(cat), "room_types": out})

    @extend_schema(responses=OpenApiTypes.OBJECT)
    @action(detail=False, methods=["get"])
    def guest_lookup(self, request):
        """
        What the desk should know when a mobile number is typed. The whole number is needed, and only the
        details that fill the form come back: a guest may have stayed outside the user's scope.
        """
        if not can_edit_model(request.user, Booking):
            raise PermissionDenied("Only those who make bookings may look up a guest.")
        found = list(G.same_number(request.query_params.get("mobile", "")).select_related("block_reason")
                     .annotate(stays=Count("bookings", filter=Q(bookings__status__in=G.STAYED)))
                     .order_by("-stays", "full_name")[:8])
        blocked = next((g for g in found if g.is_blocked), None)
        vips = G.vips([g.pk for g in found], request.user)
        return Response({
            "guests": [{"id": g.id, "full_name": g.full_name, "email": g.email, "city": g.city,
                        "designation": g.designation, "stays": g.stays, "is_vip": g.pk in vips,
                        "staff_note": g.staff_note, "is_blocked": g.is_blocked} for g in found],
            "blocked": G.block_text(blocked) if blocked else "",
            "may_allow": G.may_allow(request.user),
        })

    @extend_schema(responses=OpenApiTypes.OBJECT)
    @action(detail=False, methods=["get"])
    def calendar(self, request):
        p = request.query_params
        try:
            prop = scope_queryset(Property.objects.filter(is_active=True), request.user).get(pk=p.get("property"))
            start = serializers.DateField().to_internal_value(p.get("start")) if p.get("start") \
                else timezone.localdate()
            days = int(p.get("days") or 14)
        except (Property.DoesNotExist, ValueError, serializers.ValidationError):
            raise ValidationError({"detail": "Give a guest house in your part of the organisation (property), "
                                             "and optionally start (YYYY-MM-DD) and days."})
        data = room_calendar(prop, start, days)
        data["can_book"] = can_edit_model(request.user, Booking)
        return Response(data)

    @extend_schema(request=StayIn, responses=OpenApiTypes.OBJECT)
    @action(detail=False, methods=["post"])
    def quote(self, request):
        s = StayIn(data=request.data, context={"request": request})
        s.is_valid(raise_exception=True)
        d = s.validated_data
        problems = S.check_stay(d["property"], d["check_in"], d["check_out"], d["room_map"], d.get("govt_grade"),
                                rate_type=S.rate_type_for(d["guest_category"], d.get("govt_grade")),
                                officers=1 + len(d.get("members") or []))
        q = S.price(d["property"], d["check_in"], d["check_out"], d["room_map"], d["guest_category"], d["adults"],
                    d["children"], d.get("meal_plan"), d["discount_percent"], d.get("govt_grade"))
        needed = S.approvals_needed(request.user, q.rate_type, ZERO if d["agreed_rate"] else d["discount_percent"],
                                    d.get("discount_type"), d["guest_category"])
        acc = d.get("account")
        credit = C.position(acc, q.total_amount) if acc and not d["pay_at_desk"] else None
        if credit and credit["over"] and not C.may_exceed(request.user, q.total_amount):
            needed.append({"reason": C.reason(acc, credit)})
        return Response({**q.as_dict(), "problems": {**problems, **q.errors}, "credit": credit,
                         "agreed_percent": d["discount_percent"] if d["agreed_rate"] else None,
                         "approvals_needed": [n["reason"] for n in needed]})

    # -- make and change ----------------------------------------------------------------------
    def create(self, request, *args, **kwargs):
        b = create_booking(request.data, request)
        return Response(booking_detail(b, request.user), status=status.HTTP_201_CREATED)

    @extend_schema(request=ModifyIn, responses=OpenApiTypes.OBJECT)
    @transaction.atomic
    def partial_update(self, request, *args, **kwargs):
        b = self.get_object()
        user = request.user
        if b.status not in (Booking.Status.PENDING, Booking.Status.CONFIRMED):
            raise ValidationError({"detail": f"A booking that is {b.get_status_display().lower()} cannot be changed."})
        s = ModifyIn(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        _lock_property(b.property_id)
        ci, co = d.get("check_in", b.check_in), d.get("check_out", b.check_out)
        if "rooms" in d:
            rooms = {}
            for r in d["rooms"]:
                rooms[r["room_category"].id] = rooms.get(r["room_category"].id, 0) + r["quantity"]
        else:
            rooms = {}
            for ln in b.rooms.all():
                rooms[ln.room_category_id] = rooms.get(ln.room_category_id, 0) + 1
        stay_changed = ci != b.check_in or co != b.check_out or "rooms" in d or "adults" in d or \
            "children" in d or "meal_plan" in d
        if stay_changed and b.from_channel:
            raise ValidationError({"detail": f"{b.source.name} sent this booking. Dates, rooms and guests are changed on "
                                             f"{b.source.name}, and the change then arrives here by itself."})
        if stay_changed:
            _errors(S.check_stay(b.property, ci, co, rooms, b.govt_grade, exclude_booking=b, rate_type=b.rate_type,
                                 allow_past=ci == b.check_in, officers=1 + b.members.count()))
            q = S.price(b.property, ci, co, rooms, b.guest_category, d.get("adults", b.adults),
                        d.get("children", b.children), d.get("meal_plan", b.meal_plan), b.discount_percent,
                        b.govt_grade)
            _errors(q.errors)
            b.check_in, b.check_out = ci, co
            b.adults, b.children = d.get("adults", b.adults), d.get("children", b.children)
            if "meal_plan" in d:
                b.meal_plan = d["meal_plan"]
            _replace_lines(b, q)
        for f in ("purpose", "special_requests", "requisition_ref"):
            if f in d:
                setattr(b, f, d[f])
        if d.get("guest"):
            g = b.guest
            G.check_identity(g, d["guest"], user)
            for k, v in d["guest"].items():
                setattr(g, k, v)
            g.updated_by = user
            g.save()
        b.updated_by = user
        b.save()
        if "mobile" in d.get("guest", {}):
            G.check_booking(b, user)
        if stay_changed:
            C.check_booking(b, user)
        return Response(booking_detail(b, user))

    @extend_schema(request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["post"])
    @transaction.atomic
    def members(self, request, pk=None):
        b = self.get_object()
        if "members" not in _actions(request.user, b):
            raise ValidationError({"detail": "Names can be changed until the group checks out."})
        s = MemberIn(data=request.data.get("members"), many=True)
        s.is_valid(raise_exception=True)
        if len(s.validated_data) + 1 > b.adults + b.children:
            raise ValidationError({"members": f"The booking is for {b.adults + b.children} people, with the leader. "
                                              "Change the number of guests first."})
        _set_members(b, s.validated_data)
        return Response(booking_detail(b, request.user))

    @extend_schema(responses={(200, "application/pdf"): OpenApiTypes.BINARY})
    @action(detail=True, methods=["get"])
    def letter(self, request, pk=None):
        from apps.corporate.pdf import allotment_letter

        b = self.get_object()
        if not has_letter(b):
            raise ValidationError({"detail": "A letter is made once an official booking is confirmed."})
        r = HttpResponse(allotment_letter(b), content_type="application/pdf")
        r["Content-Disposition"] = f'inline; filename="Allotment-{b.booking_no}.pdf"'
        return r

    # -- life cycle ---------------------------------------------------------------------------
    def _desk(self, request):
        if not (is_super(request.user) or module_access(request.user, "FRONTDESK") == FULL):
            raise PermissionDenied("Check-in and check-out need Front desk access.")

    @extend_schema(request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["post"])
    @transaction.atomic
    def cancel(self, request, pk=None):
        b = self.get_object()
        user = request.user
        if b.status not in (Booking.Status.PENDING, Booking.Status.CONFIRMED):
            raise ValidationError({"detail": "Only a waiting or confirmed booking can be cancelled."})
        reason = CancellationReason.objects.filter(pk=request.data.get("reason"), is_active=True).first()
        if reason is None:
            raise ValidationError({"reason": "Choose why the booking is cancelled."})
        refund, pct = S.refund_for(b, reason)
        if request.data.get("preview"):
            return Response({"refund_amount": refund, "refund_percent": pct, "paid_amount": b.paid_amount})
        b.status = Booking.Status.CANCELLED
        b.cancelled_at = timezone.now()
        b.cancel_reason = reason
        b.cancel_note = str(request.data.get("note", ""))[:200]
        b.refund_amount = refund
        b.approvals.filter(status=ApprovalRequest.Status.PENDING).update(
            status=ApprovalRequest.Status.WITHDRAWN, note="Booking cancelled")
        if refund > 0:
            limit = S.own_refund_limit(user)
            if limit is None or refund <= limit:
                _refund(b, refund, user)
                b.refund_status = "APPROVED"
            else:
                S.create_approvals(b, user, [{"type": "REFUND", "amount": refund, "percent": None,
                                              "reason": f"Refund Rs {refund:,.0f} ({pct}% of Rs {b.paid_amount:,.0f} "
                                                        f"paid): above your limit of Rs {limit:,.0f}."}])
                b.refund_status = "PENDING"
        b.updated_by = user
        b.save()
        return Response(booking_detail(b, user))

    @extend_schema(request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["post"])
    @transaction.atomic
    def check_in(self, request, pk=None):
        self._desk(request)
        b = self.get_object()
        user = request.user
        today = timezone.localdate()
        if b.status != Booking.Status.CONFIRMED:
            raise ValidationError({"detail": f"This booking is {b.get_status_display().lower()}, not confirmed."})
        # A guest who arrives after midnight is still last night's arrival (until the night audit cut-off).
        if not any(b.check_in <= d < b.check_out for d in {today, hotel_night()}):
            raise ValidationError({"detail": f"Check-in is for {b.check_in:%d %b %Y}. Change the dates first."})
        g = b.guest
        if request.data.get("id_proof_no"):
            g.id_proof_no = str(request.data["id_proof_no"])[:40]
            g.id_proof_type = IdProofType.objects.filter(pk=request.data.get("id_proof_type")).first() or g.id_proof_type
            g.save()
        if b.guest_category.needs_id and not g.id_proof_no:
            raise ValidationError({"id_proof_no": "Enter the guest's ID proof before check-in."})
        _lock_property(b.property_id)
        wanted = {int(k): int(v) for k, v in (request.data.get("assignments") or {}).items() if v}
        _assign_rooms(b, wanted, user)
        b.status = Booking.Status.CHECKED_IN
        b.checked_in_at = timezone.now()
        b.updated_by = user
        b.save()
        B.post_stay_charges(b, user)  # the booked nights, extra adults and meals go on the folio
        return Response(booking_detail(b, user))

    @extend_schema(request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["post"])
    @transaction.atomic
    def check_out(self, request, pk=None):
        self._desk(request)
        b = self.get_object()
        user = request.user
        if b.status != Booking.Status.CHECKED_IN:
            raise ValidationError({"detail": "Only a checked-in guest can check out."})
        Booking.objects.select_for_update().get(pk=b.pk)  # no restaurant order may be posted meanwhile
        unbilled = open_orders_of(b)
        if unbilled:
            raise ValidationError({"detail": f"Restaurant order {', '.join(o.order_no for o in unbilled)} is still "
                                             "open for this guest. Bill it or cancel it under Restaurant first."})
        B.ensure_stay_charges(b)
        if request.data.get("payment"):
            s = PaymentIn(data=request.data["payment"])
            s.is_valid(raise_exception=True)
            p = s.validated_data
            B.record_payment(b, "PAYMENT", p["amount"], p["mode"], user, reference=p.get("reference", ""))
        if b.deposit_held > 0:
            # The security deposit pays what is left of the bill; the rest goes back to the guest.
            B.return_deposit(b, user, adjust=request.data.get("deposit", "adjust") != "return")
        if b.balance > B.SETTLED:
            if b.pay_at_desk:
                raise ValidationError({"payment": f"This booking is to be paid at the guest house. Collect the balance "
                                                  f"of Rs {b.balance:,.2f} before check-out."})
            if not b.account_id:
                raise ValidationError({"payment": f"Collect the balance of Rs {b.balance:,.2f} before check-out, "
                                                  "or bill it to a department or company account."})
            acc = b.account
            if acc.credit_limit:
                owed = B.account_outstanding(acc)
                agreed = C.approved_amount(b)  # head office already allowed this much above the limit
                if owed + b.balance > acc.credit_limit and b.balance > agreed:
                    if agreed:
                        raise ValidationError({"payment": f"Head office approved credit of Rs {agreed:,.0f} for this "
                                                          f"booking. Collect at least Rs {b.balance - agreed:,.2f} "
                                                          "now."})
                    raise ValidationError({"payment": f"{acc.name} already owes Rs {owed:,.0f}; this bill takes it "
                                                      f"over its credit limit of Rs {acc.credit_limit:,.0f}. Collect "
                                                      "payment, or ask Accounts to raise the limit."})
        b.status = Booking.Status.CHECKED_OUT
        b.checked_out_at = timezone.now()
        b.updated_by = user
        b.save()
        if not B.active_invoice(b) and b.charges.filter(is_void=False, invoice=None).exists():
            B.issue_invoice(b, user)
        _release_rooms(b, user)
        return Response(booking_detail(b, user))

    @extend_schema(request=None, responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["post"])
    @transaction.atomic
    def no_show(self, request, pk=None):
        self._desk(request)
        b = self.get_object()
        if b.status != Booking.Status.CONFIRMED or b.check_in >= timezone.localdate():
            raise ValidationError({"detail": "Only a confirmed booking whose check-in day has passed is a no-show."})
        S.mark_no_show(b, request.user)
        return Response(booking_detail(b, request.user))

    @extend_schema(request=PaymentIn, responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["post"])
    @transaction.atomic
    def payments(self, request, pk=None):
        b = self.get_object()
        if b.status in (Booking.Status.CANCELLED, Booking.Status.REJECTED, Booking.Status.NO_SHOW):
            raise ValidationError({"detail": "This booking takes no more payments."})
        s = PaymentIn(data=request.data)
        s.is_valid(raise_exception=True)
        p = s.validated_data
        B.record_payment(b, p.get("kind", "PAYMENT"), p["amount"], p["mode"], request.user,
                         reference=p.get("reference", ""))
        return Response(booking_detail(b, request.user), status=status.HTTP_201_CREATED)


def _refund(b: Booking, amount, user):
    first = b.payments.filter(kind="PAYMENT").select_related("mode").first()
    mode = first.mode if first else PaymentMode.objects.filter(code="CASH").first()
    note = "Refund on cancellation" if b.status == Booking.Status.CANCELLED else "Refund of money paid over the bill"
    B.record_payment(b, "REFUND", amount, mode, user, note=note)


def _assign_rooms(b: Booking, wanted: dict[int, int], user=None) -> None:
    """
    Give every line of the booking a real room. ``wanted`` maps line id -> room id chosen at the desk.

    Only rooms housekeeping has made ready may be given: inspected (VI) first, then clean (VC).
    A dirty (VD), out of order or blocked room, or one a maintenance ticket takes out of order
    during the stay, is refused.
    """
    today = timezone.localdate()
    HK.sync_blocks(b.property, today)
    off_sale = HK.blocked_rooms(b.property, max(b.check_in, today), b.check_out, today)
    in_use = (BookingRoom.objects.filter(booking__property=b.property, booking__status=Booking.Status.CHECKED_IN,
                                         room__isnull=False)
              .values("room").annotate(n=Count("id")))
    used = {r["room"]: r["n"] for r in in_use}
    rooms = {r.id: r for r in Room.objects.filter(property=b.property, is_active=True)
             .select_related("status", "category")}

    def has_space(room):
        return used.get(room.id, 0) < (room.beds if room.category.sold_per_bed else 1)

    def ready(room):
        code = HK.code_of(room)
        # A dorm with guests in it stays OCC; new guests may join while beds are free.
        return room.id not in off_sale and (code in HK.READY or (code == HK.OCC and room.category.sold_per_bed)
                                            or code == "")

    def free(room, cat_id):
        return room.category_id == cat_id and ready(room) and has_space(room)

    lines = list(b.rooms.select_related("room_category"))
    done = set()
    for ln in lines:
        rid = wanted.get(ln.id) or ln.room_id
        if rid:
            room = rooms.get(rid)
            if room is None or room.category_id != ln.room_category_id or not has_space(room):
                raise ValidationError({"assignments": f"Room {room.room_no if room else rid} is not free for "
                                                      f"{ln.room_category.short_name}."})
            if not ready(room):
                why = HK.check_room_for_stay(room, b.check_in, b.check_out, today) or \
                    f"Room {room.room_no} is not ready ({room.status.name.lower()})."
                raise ValidationError({"assignments": why})
            ln.room = room
            used[room.id] = used.get(room.id, 0) + 1
            done.add(ln.id)
    for ln in lines:
        if ln.id in done:
            continue
        # Inspected rooms first, then clean ones.
        rank = {HK.VI: 0, HK.VC: 1}
        choices = sorted((r for r in rooms.values() if free(r, ln.room_category_id)),
                         key=lambda r: (rank.get(HK.code_of(r), 2), r.room_no))
        if not choices:
            dirty = [r.room_no for r in rooms.values() if r.category_id == ln.room_category_id and has_space(r)
                     and HK.code_of(r) == HK.VD and r.id not in off_sale]
            if dirty:
                raise ValidationError({"assignments": f"No {ln.room_category.short_name} room is clean yet. "
                                                      f"Waiting for housekeeping: {', '.join(sorted(dirty))}."})
            raise ValidationError({"assignments": f"No {ln.room_category.short_name} room is free to give now."})
        ln.room = choices[0]
        used[ln.room.id] = used.get(ln.room.id, 0) + 1
    BookingRoom.objects.bulk_update(lines, ["room"])
    for room_id in {ln.room_id for ln in lines}:
        HK.room_occupied(rooms[room_id], b, user)


def _release_rooms(b: Booking, user=None) -> None:
    """
    After check-out the rooms need cleaning: vacant dirty, with a checkout clean task for
    housekeeping (or out of order if a ticket says so). A dorm others still share stays occupied.
    """
    for room in Room.objects.filter(pk__in=set(b.rooms.exclude(room=None).values_list("room", flat=True))):
        HK.room_vacated(room, b, user)


class ApprovalViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    queryset = ApprovalRequest.objects.select_related(
        "approval_type", "requested_by", "decided_by", "booking__property", "booking__guest")
    permission_classes = [ModulePermission]
    module = "APPROVALS"

    def get_queryset(self):
        return scope_queryset(super().get_queryset(), self.request.user)

    def list(self, request, *args, **kwargs):
        qs = self.get_queryset()
        st = request.query_params.get("status")
        if st:
            qs = qs.filter(status__in=st.split(","))
        if request.query_params.get("mine") == "1":
            qs = [a for a in qs if S.can_decide(request.user, a)[0]]
        page = self.paginate_queryset(qs)
        return self.get_paginated_response([approval_row(a, request.user) for a in page])

    @extend_schema(request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["post"])
    @transaction.atomic
    def decide(self, request, pk=None):
        a = self.get_object()
        user = request.user
        ok, why = S.can_decide(user, a)
        if not ok:
            raise PermissionDenied(why)
        decision = request.data.get("decision")
        if decision not in ("approve", "reject"):
            raise ValidationError({"decision": "Send approve or reject."})
        note = str(request.data.get("note", ""))[:250]
        if decision == "reject" and not note:
            raise ValidationError({"note": "Say why you reject it."})
        a.status = ApprovalRequest.Status.APPROVED if decision == "approve" else ApprovalRequest.Status.REJECTED
        a.decided_by, a.decided_at, a.note = user, timezone.now(), note
        a.save()
        b = a.booking
        if a.approval_type.code == "REFUND":
            if a.status == ApprovalRequest.Status.APPROVED:
                _refund(b, a.amount, user)
                b.refund_status = "APPROVED"
            else:
                b.refund_status, b.refund_amount = "REJECTED", 0
            b.save(update_fields=["refund_status", "refund_amount", "updated_at"])
        else:
            S.after_decision(b)
        return Response(approval_row(a, user))


class GovtQuotaSerializer(serializers.ModelSerializer):
    property_name = serializers.CharField(source="property.short_name", read_only=True)
    room_category_name = serializers.CharField(source="room_category.short_name", read_only=True)
    rooms_total = serializers.SerializerMethodField()

    class Meta:
        model = GovtQuota
        fields = ["id", "property", "property_name", "room_category", "room_category_name", "rooms", "rooms_total",
                  "release_days", "valid_from", "valid_to", "note", "is_active", "updated_at"]

    def get_rooms_total(self, q):
        return (PropertyRoomCategory.objects.filter(property_id=q.property_id, room_category_id=q.room_category_id)
                .values_list("count", flat=True).first() or 0)

    def validate(self, attrs):
        from django.core.exceptions import ValidationError as DjangoError

        obj = GovtQuota(**{**({f: getattr(self.instance, f) for f in self.Meta.fields
                               if f not in ("id", "property_name", "room_category_name", "rooms_total", "updated_at")}
                              if self.instance else {}), **attrs})
        obj.pk = self.instance.pk if self.instance else None
        try:
            obj.clean()
        except DjangoError as e:
            raise serializers.ValidationError(e.message_dict)
        return attrs


class GovtQuotaViewSet(ScopedModelViewSet):
    """Govt room quotas. Everyone with bookings access sees them for their guest houses; only the Super admin edits."""

    queryset = GovtQuota.objects.select_related("property", "room_category")
    serializer_class = GovtQuotaSerializer
    permission_classes = [ModulePermission]
    filterset_fields = ["property", "room_category", "is_active"]
