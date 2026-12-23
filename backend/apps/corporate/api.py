"""
Corporate and govt API.

    GET   /api/corporate/accounts/summary/          totals for the top of the screen
    GET   /api/corporate/accounts/                  accounts with what they owe (?search= ?type=GOVT ?inactive=1)
    POST  /api/corporate/accounts/                  add an account (head office); PATCH /<id>/ to change it
    GET   /api/corporate/accounts/<id>/             one account: contacts, credit, ageing
    GET   /api/corporate/accounts/<id>/statement/   ?date_from= &date_to= &file=pdf|xlsx  statement of account
    GET   /api/corporate/requisitions/              letters asking for rooms (?view=waiting|answered ?account= ?search=)
    POST  /api/corporate/requisitions/              enter a letter; PATCH /<id>/ until it is answered
    POST  /api/corporate/requisitions/<id>/allot/   {property, check_in, check_out, rooms, adults} makes the booking
    POST  /api/corporate/requisitions/<id>/refuse/  {note}
    POST  /api/corporate/requisitions/<id>/withdraw/ {note}
    GET   /api/corporate/requisitions/<id>/regret/  regret letter (PDF)

Unpaid bills and payments of an account are under /api/credit/, official and group bookings under
/api/bookings/?official=1, the allotment letter under /api/bookings/<id>/letter/.

Needs Corporate & govt: view to look, full to change. Allotting rooms also needs Bookings (full).
"""

from __future__ import annotations

import uuid
from datetime import date

from django.db import transaction
from django.db.models import Count, Q
from django.http import HttpResponse
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response

from apps.bookings.api import MemberIn, RoomsIn, booking_detail, create_booking
from apps.bookings.models import Booking
from apps.channels.models import BookingSource
from apps.core.api import ScopedModelViewSet
from apps.core.permissions import ModulePermission
from apps.core.scoping import can_edit_model, can_view, is_super, scope_queryset
from apps.guests.models import Account, AccountContact, AccountType, GovtGrade
from apps.reports.table import pdf, workbook

from . import services as S
from .models import Requisition, RequisitionRoom
from .pdf import regret_letter

GSTIN = r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$"
PAN = r"^[A-Z]{5}[0-9]{4}[A-Z]$"
MOBILE = r"^\+?[0-9 -]{8,15}$"


def _file(data: bytes, name: str, kind: str) -> HttpResponse:
    types = {"pdf": "application/pdf",
             "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}
    r = HttpResponse(data, content_type=types[kind])
    r["Content-Disposition"] = f'{"inline" if kind == "pdf" else "attachment"}; filename="{name}.{kind}"'
    return r


def _person(u) -> str:
    return u.get_full_name() if u else ""


# -- Accounts ----------------------------------------------------------------------------------------

class ContactSerializer(serializers.ModelSerializer):
    mobile = serializers.RegexField(MOBILE, required=False, allow_blank=True,
                                    error_messages={"invalid": "Enter a valid mobile number."})

    class Meta:
        model = AccountContact
        fields = ["name", "designation", "mobile", "email", "can_authorise_bookings"]


class AccountSerializer(serializers.ModelSerializer):
    type_name = serializers.CharField(source="type.name", read_only=True)
    type_code = serializers.CharField(source="type.code", read_only=True)
    govt_grade_name = serializers.CharField(source="govt_grade.name", read_only=True, default="")
    contacts = ContactSerializer(many=True, required=False)

    class Meta:
        model = Account
        fields = ["id", "code", "name", "type", "type_name", "type_code", "gstin", "pan", "billing_address",
                  "contact_phone", "contact_email", "credit_limit", "payment_terms_days", "discount_percent",
                  "govt_grade", "govt_grade_name", "is_active", "contacts"]
        read_only_fields = ["code"]
        extra_kwargs = {"credit_limit": {"min_value": 0}, "discount_percent": {"min_value": 0, "max_value": 100}}

    def _code(self, value, pattern, what):
        import re

        value = value.strip().upper()
        if value and not re.match(pattern, value):
            raise serializers.ValidationError(f"This is not a valid {what}. Check it against the certificate.")
        return value

    def validate_gstin(self, v):
        return self._code(v, GSTIN, "GSTIN (15 characters)")

    def validate_pan(self, v):
        return self._code(v, PAN, "PAN (10 characters)")

    def validate_name(self, v):
        v = v.strip()
        if len(v) < 3:
            raise serializers.ValidationError("Enter the full name.")
        same = Account.objects.filter(name__iexact=v)
        if self.instance:
            same = same.exclude(pk=self.instance.pk)
        if same.exists():
            raise serializers.ValidationError("An account with this name is already there.")
        return v

    def _contacts(self, account, rows):
        if rows is not None:
            account.contacts.all().delete()
            AccountContact.objects.bulk_create([AccountContact(account=account, **r) for r in rows])

    def create(self, data):
        rows = data.pop("contacts", None)
        account = Account.objects.create(code=uuid.uuid4().hex[:30], **data)
        account.code = f"AC{account.pk:05d}"
        account.save(update_fields=["code"])
        self._contacts(account, rows)
        return account

    def update(self, account, data):
        rows = data.pop("contacts", None)
        account = super().update(account, data)
        self._contacts(account, rows)
        return account


class AccountViewSet(ScopedModelViewSet):
    queryset = Account.objects.select_related("type", "govt_grade").prefetch_related("contacts")
    serializer_class = AccountSerializer
    permission_classes = [ModulePermission]
    filter_backends = []

    def _row(self, a, figures) -> dict:
        f = figures[a.id]
        return {**AccountSerializer(a).data, **f, "over_limit": bool(a.credit_limit and f["used"] > a.credit_limit)}

    def list(self, request, *args, **kwargs):
        p = request.query_params
        qs = self.get_queryset().order_by("name")
        if p.get("inactive") != "1":
            qs = qs.filter(is_active=True)
        if p.get("type"):
            qs = qs.filter(type__code=p["type"])
        if p.get("search"):
            s = p["search"].strip()
            qs = qs.filter(Q(name__icontains=s) | Q(gstin__icontains=s) | Q(code__icontains=s)
                           | Q(pk__in=AccountContact.objects.filter(Q(name__icontains=s) | Q(mobile__icontains=s))
                               .values("account")))
        page = self.paginate_queryset(qs)
        figures = S.figures(request.user)
        return self.get_paginated_response([self._row(a, figures) for a in page])

    def retrieve(self, request, *args, **kwargs):
        a = self.get_object()
        return Response({**self._row(a, S.figures(request.user)), "ageing": S.ageing(a, request.user),
                         "can_edit": can_edit_model(request.user, Account)})

    @extend_schema(responses=OpenApiTypes.OBJECT)
    @action(detail=False, methods=["get"])
    def summary(self, request):
        """Totals, and the lists the account form needs."""
        u = request.user
        rows = S.figures(u).values()
        active = Account.objects.filter(is_active=True)
        ahead = scope_queryset(Booking.objects.filter(account__isnull=False, check_out__gt=timezone.localdate(),
                                                      status__in=Booking.HOLDING), u)
        waiting = [r for r in scope_queryset(Requisition.objects.select_related("booking"), u)
                   .filter(status__in=["NEW", "ALLOTTED"]) if r.is_waiting()]
        return Response({
            "accounts": active.count(), "govt_accounts": active.filter(type__code="GOVT").count(),
            "due": sum(r["due"] for r in rows), "overdue": sum(r["overdue"] for r in rows),
            "bookings_ahead": ahead.count(), "rooms_ahead": ahead.aggregate(n=Count("rooms"))["n"],
            "requests_waiting": len(waiting),
            "types": [{"id": t.id, "code": t.code, "name": t.name} for t in AccountType.objects.filter(is_active=True)],
            "grades": [{"id": g.id, "name": g.name} for g in GovtGrade.objects.filter(is_active=True)],
            "can_edit_accounts": can_edit_model(u, Account), "can_set_grade": is_super(u),
            "can_enter_requests": can_edit_model(u, Requisition), "can_book": can_edit_model(u, Booking),
            "can_see_bookings": can_view(u, "BOOKINGS"),
        })

    @extend_schema(responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["get"])
    def statement(self, request, pk=None):
        a = self.get_object()
        p = request.query_params
        today = timezone.localdate()
        try:
            end = date.fromisoformat(p["date_to"]) if p.get("date_to") else today
            start = date.fromisoformat(p["date_from"]) if p.get("date_from") else \
                date(end.year if end.month >= 4 else end.year - 1, 4, 1)
        except ValueError:
            raise ValidationError({"detail": "Dates have the form YYYY-MM-DD."})
        if end < start:
            raise ValidationError({"detail": "The end date is before the start date."})
        table, totals = S.statement(a, request.user, start, end)
        kind = p.get("file")
        if kind in ("pdf", "xlsx"):
            unit = request.user.org_unit.name if request.user.org_unit_id else "All guest houses"
            sub = f"{a.name}" + (f" · GSTIN {a.gstin}" if a.gstin else "") + \
                  f" · {start:%d %b %Y} to {end:%d %b %Y} · {unit}"
            name = f"Statement-{a.code}-{start:%Y%m%d}-{end:%Y%m%d}"
            note = f"Payment is due {a.payment_terms_days} days after each bill. Advances for stays that are not " \
                   "billed yet are not shown."
            data = pdf("Statement of account", sub, [table], note) if kind == "pdf" else \
                workbook([("Statement", table)], sub)
            return _file(data, name, kind)
        return Response({**table.json(), **totals, "date_from": start, "date_to": end})


# -- Requisitions --------------------------------------------------------------------------------------

class RequisitionSerializer(serializers.ModelSerializer):
    leader_mobile = serializers.RegexField(MOBILE, error_messages={"invalid": "Enter a valid mobile number."})
    rooms = RoomsIn(many=True, write_only=True)
    members = MemberIn(many=True, required=False)

    class Meta:
        model = Requisition
        fields = ["account", "letter_no", "letter_date", "received_on", "property", "check_in", "check_out",
                  "guest_category", "meal_plan", "adults", "purpose", "leader_name", "leader_mobile",
                  "leader_designation", "members", "pay_at_desk", "note", "rooms"]
        extra_kwargs = {"received_on": {"required": False}, "adults": {"min_value": 1}}

    def validate(self, d):
        def now(k, default=None):
            return d.get(k, getattr(self.instance, k, default) if self.instance else default)

        today = timezone.localdate()
        if not self.instance:
            d.setdefault("received_on", today)
        if now("check_out") <= now("check_in"):
            raise serializers.ValidationError({"check_out": "Check-out must be after check-in."})
        if now("received_on") > today:
            raise serializers.ValidationError({"received_on": "This day has not come yet."})
        if now("letter_date") > now("received_on"):
            raise serializers.ValidationError({"letter_date": "The letter is dated after the day it was received."})
        if len(now("members") or []) + 1 > now("adults", 1):
            raise serializers.ValidationError({"adults": f"{len(now('members')) + 1} people are named, with the "
                                                         "leader. Raise the number of people."})
        if "rooms" in d and not any(r["quantity"] for r in d["rooms"]):
            raise serializers.ValidationError({"rooms": "Enter how many rooms are asked for."})
        same = Requisition.objects.filter(
            account=now("account"), letter_no__iexact=now("letter_no").strip(), property=now("property"),
            check_in=now("check_in")).exclude(status=Requisition.Status.WITHDRAWN)
        if self.instance:
            same = same.exclude(pk=self.instance.pk)
        if same.exists():
            raise serializers.ValidationError({"letter_no": f"This letter is already entered as {same.first()}."})
        return d

    def _rooms(self, req, rooms):
        if rooms is None:
            return
        want: dict[int, int] = {}
        for r in rooms:
            want[r["room_category"].id] = want.get(r["room_category"].id, 0) + r["quantity"]
        req.rooms.all().delete()
        RequisitionRoom.objects.bulk_create([RequisitionRoom(requisition=req, room_category_id=c, quantity=n)
                                             for c, n in want.items() if n])

    def create(self, data):
        rooms = data.pop("rooms")
        data["members"] = [dict(m) for m in data.get("members", [])]
        req = Requisition.objects.create(**data)
        self._rooms(req, rooms)
        return req

    def update(self, req, data):
        rooms = data.pop("rooms", None)
        if "members" in data:
            data["members"] = [dict(m) for m in data["members"]]
        for k, v in data.items():
            setattr(req, k, v)
        req.save()
        self._rooms(req, rooms)
        return req


class AllotIn(serializers.Serializer):
    property = serializers.IntegerField(required=False)
    check_in = serializers.DateField(required=False)
    check_out = serializers.DateField(required=False)
    rooms = serializers.ListField(child=serializers.DictField(), required=False)


def requisition_row(r: Requisition, user) -> dict:
    b = r.booking
    # The booking may be at a guest house outside this user's part of the organisation.
    open_it = bool(b) and can_view(user, "BOOKINGS") and \
        scope_queryset(Booking.objects.filter(pk=b.pk), user).exists()
    waiting = r.is_waiting()
    edit = can_edit_model(user, Requisition)
    return {
        "id": r.id, "req_no": r.req_no, "status": r.status, "status_name": r.get_status_display(), "waiting": waiting,
        "account": r.account_id, "account_name": r.account.name, "letter_no": r.letter_no,
        "letter_date": r.letter_date, "received_on": r.received_on, "property": r.property_id,
        "property_name": r.property.short_name, "check_in": r.check_in, "check_out": r.check_out,
        "guest_category": r.guest_category_id, "guest_category_name": r.guest_category.name,
        "meal_plan": r.meal_plan_id, "adults": r.adults, "purpose": r.purpose, "leader_name": r.leader_name,
        "leader_mobile": r.leader_mobile, "leader_designation": r.leader_designation, "members": r.members,
        "pay_at_desk": r.pay_at_desk, "note": r.note, "reply_note": r.reply_note,
        "decided_by_name": _person(r.decided_by), "decided_at": r.decided_at,
        "rooms": [{"room_category": x.room_category_id, "name": x.room_category.short_name, "quantity": x.quantity}
                  for x in r.rooms.all()],
        "booking": b.id if open_it else None, "booking_no": b.booking_no if b else "",
        "booking_status": b.status if b else "", "booking_status_name": b.get_status_display() if b else "",
        "booking_property_name": b.property.short_name if b else "",
        "has_letter": open_it and b.status in Booking.SOLD,
        "late": waiting and r.check_in < timezone.localdate(),
        "actions": (["allot"] if waiting and edit and can_edit_model(user, Booking) else [])
        + (["edit", "refuse", "withdraw"] if waiting and edit else []),
    }


class RequisitionViewSet(ScopedModelViewSet):
    queryset = Requisition.objects.select_related("account", "property", "guest_category", "booking__property",
                                                  "decided_by").prefetch_related("rooms__room_category")
    serializer_class = RequisitionSerializer
    permission_classes = [ModulePermission]
    filter_backends = []

    def list(self, request, *args, **kwargs):
        p = request.query_params
        qs = self.get_queryset()
        waiting = Q(status="NEW") | (Q(status="ALLOTTED") & (Q(booking=None) | Q(booking__status__in=Requisition.LOST)))
        if p.get("view") == "waiting":
            qs = qs.filter(waiting).order_by("check_in", "id")
        elif p.get("view") == "answered":
            qs = qs.exclude(pk__in=Requisition.objects.filter(waiting).values("pk"))
        if p.get("account"):
            qs = qs.filter(account_id=p["account"])
        if p.get("search"):
            s = p["search"].strip()
            qs = qs.filter(Q(req_no__icontains=s) | Q(letter_no__icontains=s) | Q(account__name__icontains=s)
                           | Q(leader_name__icontains=s) | Q(booking__booking_no__icontains=s))
        page = self.paginate_queryset(qs)
        return self.get_paginated_response([requisition_row(r, request.user) for r in page])

    def retrieve(self, request, *args, **kwargs):
        return Response(requisition_row(self.get_object(), request.user))

    def create(self, request, *args, **kwargs):
        s = self.get_serializer(data=request.data)
        s.is_valid(raise_exception=True)
        self.perform_create(s)
        return Response(requisition_row(s.instance, request.user), status=201)

    @transaction.atomic
    def update(self, request, *args, **kwargs):
        r = self._open(request)
        s = self.get_serializer(r, data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        self.perform_update(s)
        return Response(requisition_row(self.get_queryset().get(pk=r.pk), request.user))

    def _open(self, request) -> Requisition:
        """The letter, locked so that two officers cannot answer it at once."""
        r = self.get_object()
        Requisition.objects.select_for_update().get(pk=r.pk)
        r = self.get_queryset().get(pk=r.pk)
        if not r.is_waiting():
            raise ValidationError({"detail": f"This letter is already answered: {r.get_status_display().lower()}."})
        return r

    def _answer(self, r, status, user, note="", booking=None):
        r.status, r.booking, r.reply_note = status, booking, note
        r.decided_by, r.decided_at, r.updated_by = user, timezone.now(), user
        r.save()

    @extend_schema(request=AllotIn, responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["post"])
    @transaction.atomic
    def allot(self, request, pk=None):
        if not can_edit_model(request.user, Booking):
            raise PermissionDenied("Allotting rooms needs full access to Bookings.")
        r = self._open(request)
        s = AllotIn(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        source = BookingSource.objects.filter(channel_type="govt", is_active=True).order_by("id").first()
        if source is None:
            raise ValidationError({"detail": "The booking source \"Corporate or govt\" is missing. Ask head office to "
                                             "add it under Masters."})
        b = create_booking({
            "property": d.get("property", r.property_id),
            "check_in": str(d.get("check_in", r.check_in)), "check_out": str(d.get("check_out", r.check_out)),
            "rooms": d.get("rooms") or [{"room_category": x.room_category_id, "quantity": x.quantity}
                                        for x in r.rooms.all()],
            "adults": r.adults, "guest_category": r.guest_category_id, "meal_plan": r.meal_plan_id,
            "source": source.id, "account": r.account_id, "pay_at_desk": r.pay_at_desk,
            "requisition_ref": r.letter_no, "purpose": r.purpose, "members": r.members,
            "guest": {"full_name": r.leader_name, "mobile": r.leader_mobile, "designation": r.leader_designation},
        }, request)
        self._answer(r, Requisition.Status.ALLOTTED, request.user, booking=b)
        return Response(booking_detail(b, request.user), status=201)

    def _note(self, request) -> str:
        note = str(request.data.get("note", "")).strip()[:250]
        if not note:
            raise ValidationError({"note": "Write the reason."})
        return note

    @extend_schema(request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["post"])
    @transaction.atomic
    def refuse(self, request, pk=None):
        r = self._open(request)
        self._answer(r, Requisition.Status.REFUSED, request.user, self._note(request))
        return Response(requisition_row(r, request.user))

    @extend_schema(request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["post"])
    @transaction.atomic
    def withdraw(self, request, pk=None):
        r = self._open(request)
        self._answer(r, Requisition.Status.WITHDRAWN, request.user, self._note(request))
        return Response(requisition_row(r, request.user))

    @extend_schema(responses={(200, "application/pdf"): OpenApiTypes.BINARY})
    @action(detail=True, methods=["get"])
    def regret(self, request, pk=None):
        r = self.get_object()
        if r.status != Requisition.Status.REFUSED:
            raise ValidationError({"detail": "Only a refused request has a regret letter."})
        return _file(regret_letter(r), f"Reply-{r.req_no}", "pdf")
