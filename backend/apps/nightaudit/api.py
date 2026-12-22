"""
Night audit API.

    GET  /api/night-audit/overview/     which guest houses have closed their day
    GET  /api/night-audit/today/        ?property=  the day to close: checks, figures, cash expected
    POST /api/night-audit/no_show/      {property, bookings: [ids]}  guests who never came
    POST /api/night-audit/extend/       {property, bookings: [ids]}  guests who stayed on: add the night
    POST /api/night-audit/close/        {property, date, expected_cash, counted_cash, ...}  close the day
    GET  /api/night-audit/              closed days (?property= ?date_from= ?date_to=)
    GET  /api/night-audit/<id>/         one closed day
    GET  /api/night-audit/<id>/pdf/     the day-end report to print
    POST /api/night-audit/<id>/reopen/  {reason}  undo the last close (head office)

Rights are explained in ``services.py``. Every list is limited to the user's part of the organisation.
"""

from __future__ import annotations

from decimal import Decimal

from django.http import HttpResponse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import SAFE_METHODS, BasePermission
from rest_framework.response import Response

from apps.core.scoping import scope_queryset
from apps.org.models import Property

from . import dates as D
from . import services as S
from .models import DayClose
from .pdf import day_end_pdf

MONEY = {"max_digits": 12, "decimal_places": 2}


class NightAuditAccess(BasePermission):
    message = "Your role does not allow this in the night audit."

    def has_permission(self, request, view) -> bool:
        u = request.user
        if not (u and u.is_authenticated):
            return False
        return S.can_view(u) if request.method in SAFE_METHODS else S.can_close(u)


class PickIn(serializers.Serializer):
    property = serializers.IntegerField()
    bookings = serializers.ListField(child=serializers.IntegerField(), allow_empty=False)


class CloseIn(serializers.Serializer):
    property = serializers.IntegerField()
    date = serializers.DateField()
    expected_cash = serializers.DecimalField(**MONEY)
    counted_cash = serializers.DecimalField(**MONEY, min_value=Decimal("0"))
    opening_cash = serializers.DecimalField(**MONEY, min_value=Decimal("0"), required=False)
    notes_count = serializers.DictField(child=serializers.IntegerField(min_value=0), required=False)
    deposited = serializers.DecimalField(**MONEY, min_value=Decimal("0"), required=False)
    deposit_reference = serializers.CharField(max_length=80, required=False, allow_blank=True)
    difference_reason = serializers.CharField(max_length=200, required=False, allow_blank=True)
    note = serializers.CharField(max_length=500, required=False, allow_blank=True)
    keep = serializers.ListField(child=serializers.IntegerField(), required=False)

    def validate_notes_count(self, v):
        if set(v) - {str(n) for n in S.NOTES}:
            raise serializers.ValidationError("Unknown note.")
        return {k: n for k, n in v.items() if n}


def _person(u) -> str:
    return u.get_full_name() if u else ""


def close_row(c: DayClose) -> dict:
    f = c.figures
    return {"id": c.id, "number": c.number, "property": c.property_id, "property_name": c.property.short_name,
            "date": c.date, "status": c.status, "status_name": c.get_status_display(),
            "occupancy": f["rooms"]["occupancy"], "rooms_sold": f["rooms"]["sold"], "rooms_total": f["rooms"]["total"],
            "revenue": f["revenue_total"]["taxable"], "collected": f["money"]["totals"]["net"],
            "expected_cash": c.expected_cash, "counted_cash": c.counted_cash, "difference": c.difference,
            "closed_at": c.closed_at, "closed_by_name": _person(c.closed_by)}


def close_detail(c: DayClose, user) -> dict:
    last = S.last_close(c.property)
    return {**close_row(c), "opening_cash": c.opening_cash, "cash_net": c.cash_net, "deposited": c.deposited,
            "deposit_reference": c.deposit_reference, "closing_cash": c.closing_cash,
            "difference_reason": c.difference_reason, "notes_count": c.notes_count, "note": c.note,
            "reopened_by_name": _person(c.reopened_by), "reopened_at": c.reopened_at,
            "reopen_reason": c.reopen_reason, "figures": c.figures,
            "may_reopen": S.can_reopen(user) and last is not None and last.pk == c.pk}


class NightAuditViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    queryset = DayClose.objects.select_related("property", "closed_by", "reopened_by")
    permission_classes = [NightAuditAccess]

    def get_queryset(self):
        return scope_queryset(super().get_queryset(), self.request.user)

    def _properties(self):
        return scope_queryset(Property.objects.filter(is_active=True), self.request.user).order_by("name")

    def _property(self, pid) -> Property:
        props = self._properties()
        if pid in (None, ""):
            first = list(props[:2])
            if len(first) == 1:
                return first[0]
            raise ValidationError({"property": "Choose a guest house."})
        try:
            return props.get(pk=pid)
        except (Property.DoesNotExist, ValueError, TypeError):
            raise ValidationError({"property": "That guest house is not in your part of the organisation."})

    @extend_schema(responses=OpenApiTypes.OBJECT)
    @action(detail=False, methods=["get"])
    def overview(self, request):
        rows = S.overview(self._properties())
        return Response({"properties": rows, "count": {k: sum(r["state"] == k for r in rows)
                                                       for k in ("CLOSED", "TONIGHT", "LATE", "NEW")},
                         "may_close": S.can_close(request.user)})

    @extend_schema(responses=OpenApiTypes.OBJECT)
    @action(detail=False, methods=["get"])
    def today(self, request):
        prop = self._property(request.query_params.get("property"))
        at = D.now()
        day = S.next_day(prop, at)
        prev = S.last_close(prop)
        out = {"property": prop.id, "property_name": prop.name, "date": day, "business_date": D.business_date(prop, at),
               "may_close_now": D.may_close(day, at), "opens_at": D.setting("night_audit_from"),
               "started": day <= at.date(), "rights": {"close": S.can_close(request.user)},
               "last": close_row(prev) if prev else None, "notes": list(S.NOTES)}
        if not out["started"]:  # tonight's audit is done and tomorrow has not begun
            return Response({**out, "checks": None, "figures": None})
        S.prepare(prop, day)
        fig = S.figures(prop, day)
        opening = prev.closing_cash if prev else Decimal(0)
        return Response({**out, "checks": S.checks(prop, day, at), "figures": fig, "opening_cash": opening,
                         "opening_fixed": prev is not None, "cash_after": S.cash_after(prop, day)})

    def _pick(self, request):
        s = PickIn(data=request.data)
        s.is_valid(raise_exception=True)
        return self._property(s.validated_data["property"]), s.validated_data["bookings"]

    @extend_schema(request=PickIn, responses=OpenApiTypes.OBJECT)
    @action(detail=False, methods=["post"])
    def no_show(self, request):
        return Response({"done": S.mark_no_shows(*self._pick(request), request.user)})

    @extend_schema(request=PickIn, responses=OpenApiTypes.OBJECT)
    @action(detail=False, methods=["post"])
    def extend(self, request):
        return Response({"done": S.extend_stays(*self._pick(request), request.user)})

    @extend_schema(request=CloseIn, responses=OpenApiTypes.OBJECT)
    @action(detail=False, methods=["post"])
    def close(self, request):
        s = CloseIn(data=request.data)
        s.is_valid(raise_exception=True)
        c = S.close_day(self._property(s.validated_data["property"]), s.validated_data, request.user)
        return Response(close_detail(c, request.user), status=status.HTTP_201_CREATED)

    def list(self, request, *args, **kwargs):
        qs, p = self.get_queryset(), request.query_params
        if p.get("property"):
            qs = qs.filter(property=self._property(p["property"]))
        for key, f in (("date_from", "date__gte"), ("date_to", "date__lte")):
            if p.get(key):
                qs = qs.filter(**{f: serializers.DateField().run_validation(p[key])})
        return self.get_paginated_response([close_row(c) for c in self.paginate_queryset(qs)])

    def retrieve(self, request, *args, **kwargs):
        return Response(close_detail(self.get_object(), request.user))

    @extend_schema(responses={(200, "application/pdf"): OpenApiTypes.BINARY})
    @action(detail=True, methods=["get"])
    def pdf(self, request, pk=None):
        c = self.get_object()
        r = HttpResponse(day_end_pdf(c), content_type="application/pdf")
        r["Content-Disposition"] = f'inline; filename="Day-end-{S.B.series_code(c.property)}-{c.date}.pdf"'
        return r

    @extend_schema(request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["post"])
    def reopen(self, request, pk=None):
        c = S.reopen(self.get_object(), request.user, str(request.data.get("reason") or "").strip()[:200])
        return Response(close_detail(c, request.user))
