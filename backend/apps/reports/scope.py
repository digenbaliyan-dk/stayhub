"""Which days and which guest houses a report covers, checked against the user's part of the organisation."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import ValidationError

from apps.core.scoping import is_super, scope_queryset
from apps.org.models import Cluster, OrgUnit, Property

ONE = timedelta(days=1)
MAX_DAYS = 366


@dataclass
class Scope:
    start: date
    end: date  # the last day, included
    props: list[Property]
    unit: OrgUnit  # the org unit that holds these guest houses
    name: str

    @property
    def ids(self) -> list[int]:
        return [p.id for p in self.props]

    @property
    def days(self) -> int:
        return (self.end - self.start).days + 1

    @property
    def period(self) -> str:
        if self.start == self.end:
            return f"{self.start:%d %b %Y}"
        return f"{self.start:%d %b %Y} to {self.end:%d %b %Y}"

    @property
    def slug(self) -> str:
        """For file names, e.g. TRH-sukhatal_2026-12-01_2026-12-31."""
        return f"{self.unit.code}_{self.start}_{self.end}"

    def before(self) -> "Scope":
        """The same number of days just before, to compare with."""
        return Scope(self.start - ONE * self.days, self.start - ONE, self.props, self.unit, self.name)


class PeriodIn(serializers.Serializer):
    date_from = serializers.DateField(required=False)
    date_to = serializers.DateField(required=False)
    cluster = serializers.IntegerField(required=False, allow_null=True)
    property = serializers.IntegerField(required=False, allow_null=True)


def _one(qs, pk, field: str, what: str):
    obj = qs.filter(pk=pk).select_related("org_unit").first()
    if obj is None:
        raise ValidationError({field: f"That {what} is not in your part of the organisation."})
    return obj


def read_scope(data, user, closed: bool = False) -> Scope:
    """
    ``data``: date_from, date_to, cluster, property (all optional; the last 30 days by default).
    ``closed`` also takes guest houses that are switched off: their old bills still belong in the books.
    """
    s = PeriodIn(data={k: v for k, v in data.items() if v not in ("", None)})
    s.is_valid(raise_exception=True)
    d = s.validated_data
    end = d.get("date_to") or timezone.localdate()
    start = d.get("date_from") or end - ONE * 29
    if start > end:
        raise ValidationError({"date_from": "The first day is after the last day."})
    if (end - start).days >= MAX_DAYS:
        raise ValidationError({"date_from": "Choose a year or less."})
    props = scope_queryset(Property.objects.all(), user)
    if not closed:
        props = props.filter(is_active=True)
    if d.get("property"):
        unit = _one(props, d["property"], "property", "guest house").org_unit
        props = props.filter(pk=d["property"])
    elif d.get("cluster"):
        c = _one(scope_queryset(Cluster.objects.all(), user), d["cluster"], "cluster", "cluster")
        unit, props = c.org_unit, props.filter(cluster=c)
    else:
        unit = user.org_unit
        if unit is None and is_super(user):
            unit = OrgUnit.objects.order_by("level", "path").first()
        if unit is None:
            raise ValidationError({"detail": "Your login is not attached to an office yet. Ask the Super admin."})
    rows = list(props.select_related("cluster__org_unit", "org_unit", "district__state").order_by("name"))
    return Scope(start, end, rows, unit, unit.name)
