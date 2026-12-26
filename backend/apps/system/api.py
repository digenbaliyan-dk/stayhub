"""
Super admin API. Only the Super admin may use any of it.

    GET       /api/super-admin/overview/           figures, and what still needs setting up
    GET POST  /api/super-admin/clusters/           clusters with managers and guest houses; add one
    PUT       /api/super-admin/clusters/<id>/      rename, move guest houses and managers in
    POST      /api/super-admin/clusters/<id>/close/   switch off an empty cluster
    GET       /api/super-admin/houses/             every guest house: manager, rooms, open or closed
    GET PUT   /api/super-admin/rights/             which pages each role may open
    GET PUT   /api/super-admin/limits/             what each role may approve, and up to how much
    GET PUT   /api/super-admin/billing/            GST rates, organisation details, line under every bill
    GET PUT   /api/super-admin/settings/           passwords and sign-in, night audit times, guest messages
    GET       /api/super-admin/connections/        providers and gateways, and whether their key is on the server
    GET       /api/super-admin/activity/           ?q= &area= &user= &date_from= &date_to= &page=
    GET       /api/super-admin/activity/file/      the same as Excel

Users and the rights of one user are at /api/users/.
"""

from __future__ import annotations

import os
import re
from collections import defaultdict
from datetime import time
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.db.models import Count, Q
from django.http import HttpResponse
from django.utils import timezone
from django.utils.dateparse import parse_date
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.core.models import Level
from apps.core.permissions import IsSuperAdmin
from apps.finance.models import PaymentGateway, TaxRule
from apps.org.models import Cluster, OrgUnit, Property
from apps.users.models import (Access, ApprovalLimit, ApprovalType, Module, PasswordPolicy, Role, RolePermission, User)

from .models import ActivityLog, GeneralSetting, IntegrationSetting, OrganisationProfile

OBJ = {"responses": OpenApiTypes.OBJECT}
IO = {"request": OpenApiTypes.OBJECT, "responses": OpenApiTypes.OBJECT}
GSTIN = re.compile(r"\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]")
PAN = re.compile(r"[A-Z]{5}\d{4}[A-Z]")
LOG_PAGE, LOG_FILE_ROWS = 50, 20000

# Which figure limits a role's right to approve. The types not named here are simply allowed or not.
LIMIT_BY = {"DISCOUNT": "percent", "RATE": "percent", "REFUND": "amount"}
# The general settings a person may need to change. The others are fixed by how StayHub works.
SETTINGS = {
    "night_audit_from": ("time", "21:00"), "night_audit_cutoff": ("time", "06:00"),
    "guest_vip_spend": ("int", "40000"), "public_web_address": ("url", ""), "feedback_message": ("message", ""),
}
DEMO_USERS = ["superadmin", "state.reservations", "ho.admin", "accounts", "protocol", "reservation.centre",
              "clm.nainital", "clm.almora", "pm.sukhatal", "fd.sukhatal", "hk.sukhatal", "hk2.sukhatal",
              "hks.sukhatal", "rs.sukhatal"]


def full_name(u: User) -> str:
    return u.get_full_name() or u.username


def key_state(name: str) -> str:
    """"none": no key named; "missing": named, but not on the server; "found". The key itself is never sent."""
    return "none" if not name else "found" if os.environ.get(name) else "missing"


class ClusterIn(serializers.Serializer):
    name = serializers.CharField(max_length=200, min_length=3)
    group_by = serializers.ChoiceField(choices=["location", "manager"], default="location")
    parent = serializers.PrimaryKeyRelatedField(
        queryset=OrgUnit.objects.filter(level=Level.HEAD_OFFICE, is_active=True), required=False)
    properties = serializers.PrimaryKeyRelatedField(queryset=Property.objects.filter(is_active=True), many=True, default=list)
    managers = serializers.PrimaryKeyRelatedField(
        queryset=User.objects.filter(role__code="CLM", is_active=True), many=True, default=list)


class RightIn(serializers.Serializer):
    role = serializers.PrimaryKeyRelatedField(queryset=Role.objects.exclude(code="SA"))
    module = serializers.PrimaryKeyRelatedField(queryset=Module.objects.filter(is_active=True))
    access = serializers.ChoiceField(choices=Access.choices)


class LimitIn(serializers.Serializer):
    role = serializers.PrimaryKeyRelatedField(queryset=Role.objects.exclude(code="SA"))
    type = serializers.PrimaryKeyRelatedField(queryset=ApprovalType.objects.all())
    allowed = serializers.BooleanField()
    limit = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=0, allow_null=True, default=None)


class TaxIn(serializers.Serializer):
    id = serializers.PrimaryKeyRelatedField(queryset=TaxRule.objects.filter(is_active=True))
    percent = serializers.DecimalField(max_digits=3, decimal_places=1, min_value=0, max_value=40)
    up_to = serializers.DecimalField(max_digits=8, decimal_places=0, min_value=1, allow_null=True, default=None)


class ProfileIn(serializers.ModelSerializer):
    class Meta:
        model = OrganisationProfile
        fields = ["legal_name", "head_office_address", "gstin", "pan", "invoice_footer"]

    def validate_gstin(self, v):
        v = v.strip().upper()
        if v and not GSTIN.fullmatch(v):
            raise serializers.ValidationError("A GSTIN has 15 characters, e.g. 05AAACK1234A1Z5.")
        return v

    def validate_pan(self, v):
        v = v.strip().upper()
        if v and not PAN.fullmatch(v):
            raise serializers.ValidationError("A PAN has 10 characters, e.g. AAACK1234A.")
        return v


class PolicyIn(serializers.ModelSerializer):
    class Meta:
        model = PasswordPolicy
        fields = ["min_length", "expiry_days", "lockout_tries", "idle_timeout_minutes"]
        extra_kwargs = {"min_length": {"min_value": 8, "max_value": 64}, "expiry_days": {"max_value": 3650},
                        "lockout_tries": {"max_value": 50}, "idle_timeout_minutes": {"max_value": 1440}}

    def validate_lockout_tries(self, v):
        if v in (1, 2):
            raise serializers.ValidationError("Allow at least 3 tries, or 0 for no limit.")
        return v

    def validate_idle_timeout_minutes(self, v):
        if 0 < v < 5:
            raise serializers.ValidationError("At least 5 minutes, or 0 to stay signed in.")
        return v


def clean_setting(key: str, value) -> str:
    kind, _ = SETTINGS[key]
    text = str(value if value is not None else "").strip()
    if len(text) > 500:
        raise ValidationError({key: "At most 500 characters."})
    if kind == "time":
        try:
            t = time.fromisoformat(text)
        except ValueError:
            raise ValidationError({key: "Enter a time, e.g. 21:00."}) from None
        # The day starts to close in the evening and ends the next morning; anything else mixes up two days.
        if key == "night_audit_from" and t < time(12) or key == "night_audit_cutoff" and t >= time(12):
            raise ValidationError({key: "Choose a time after noon." if key == "night_audit_from" else "Choose a time before noon."})
        return f"{t:%H:%M}"
    if kind == "int":
        if not re.fullmatch(r"\d{1,9}", text):
            raise ValidationError({key: "Enter a whole number, 0 or more."})
        return str(int(text))
    if kind == "url":
        if text and not re.fullmatch(r"https?://[^\s/]+(/[^\s]*)?", text):
            raise ValidationError({key: "Start with https://, e.g. https://stayhub.example.gov.in"})
        return text.rstrip("/")
    if "{link}" not in text:
        raise ValidationError({key: "Keep {link} in the message: it becomes the address of the survey."})
    return text


def rupees(v) -> str:
    """Rs 7,500 or Rs 1,25,000"""
    s = str(int(v))
    head, tail = s[:-3], s[-3:]
    head = re.sub(r"(?<=\d)(?=(\d\d)+$)", ",", head)
    return f"Rs {head + ',' if head else ''}{tail}"


class SuperAdminViewSet(viewsets.ViewSet):
    permission_classes = [IsAuthenticated, IsSuperAdmin]
    module = None

    # -- overview ----------------------------------------------------------------------------------------
    @extend_schema(**OBJ)
    @action(detail=False)
    def overview(self, request):
        now = timezone.now()
        users = User.objects.filter(is_active=True)
        houses = Property.objects.filter(is_active=True)
        managed = set(users.filter(role__code="PM").values_list("org_unit", flat=True))
        run = set(users.filter(role__code="CLM").values_list("org_unit", flat=True))
        clusters = list(Cluster.objects.filter(is_active=True).values_list("org_unit", flat=True))
        org = OrganisationProfile.objects.filter(is_active=True).first()
        no_manager = houses.exclude(org_unit__in=managed).count()
        no_cluster_manager = sum(1 for c in clusters if c not in run)
        locked = users.filter(locked_until__gt=now)
        no_unit = users.filter(org_unit=None).exclude(role__code="SA").count()
        no_gstin = 0 if org and org.gstin else houses.filter(gstin="").count()
        demo = users.filter(username__in=DEMO_USERS).count()
        web = GeneralSetting.objects.filter(key="public_web_address", is_active=True).exclude(value="").exists()

        todo = []

        def add(when, text, tab, live=False):
            if when:
                todo.append({"text": text, "go": tab, "live": live})

        def many(n, one, more):
            return f"1 {one}" if n == 1 else f"{n} {more}"

        for u in locked:
            add(True, f"{full_name(u)} is locked out after too many wrong passwords.", "users")
        add(no_unit, f"{many(no_unit, 'user works', 'users work')} nowhere and sees no guest house.", "users")
        add(no_cluster_manager, f"{many(no_cluster_manager, 'cluster has', 'clusters have')} no cluster manager.", "clusters")
        add(no_manager, f"{many(no_manager, 'guest house has', 'guest houses have')} no property manager.", "houses")
        add(no_gstin, f"{many(no_gstin, 'guest house prints', 'guest houses print')} bills without a GSTIN. "
                      "Enter the organisation's GSTIN.", "billing")
        add(demo, f"{many(demo, 'demo login is', 'demo logins are')} active. Switch them off before real use, in Users & rights.",
            "users", True)
        add(not web, "No web address for guests is set, so survey links only work on the staff's network.", "settings", True)
        add(settings.DEBUG, "StayHub runs in trial mode (DJANGO_DEBUG=True). The server's .env file must say False.",
            "", True)
        add(settings.SECRET_KEY.startswith("dev-only"), "The server uses the trial secret key. Set DJANGO_SECRET_KEY.",
            "", True)
        return Response({
            "users": users.count(), "signed_in_today": users.filter(last_login__date=timezone.localdate()).count(),
            "clusters": len(clusters), "houses": houses.count(), "houses_open": houses.filter(open_for_booking=True).count(),
            "roles": [{"name": r.name, "level": r.level, "users": r.n} for r in Role.objects.filter(is_active=True)
                      .annotate(n=Count("users", filter=Q(users__is_active=True)))],
            "todo": todo, "activity": [log_row(x) for x in ActivityLog.objects.all()[:8]],
        })

    # -- clusters ------------------------------------------------------------------------------------------
    def _clusters(self) -> Response:
        rooms = {r["property"]: r["n"] for r in _room_counts()}
        houses, managers = defaultdict(list), defaultdict(list)
        for p in Property.objects.filter(is_active=True).order_by("short_name"):
            houses[p.cluster_id].append({"id": p.id, "name": p.short_name, "rooms": rooms.get(p.id, 0)})
        people = User.objects.filter(role__code="CLM", is_active=True).select_related("org_unit")
        for u in people:
            managers[u.org_unit_id].append({"id": u.id, "name": full_name(u), "mobile": u.mobile})
        rows = [{"id": c.id, "name": c.org_unit.name, "code": c.org_unit.code, "group_by": c.group_by,
                 "properties": houses[c.id], "rooms": sum(h["rooms"] for h in houses[c.id]),
                 "managers": managers[c.org_unit_id]}
                for c in Cluster.objects.filter(is_active=True).select_related("org_unit")]
        return Response({
            "clusters": rows,
            "people": [{"id": u.id, "name": full_name(u), "now": u.org_unit.name if u.org_unit_id else ""} for u in people],
            "parents": list(OrgUnit.objects.filter(level=Level.HEAD_OFFICE, is_active=True).values("id", "name"))})

    def _save_cluster(self, request, cluster: Cluster | None):
        s = ClusterIn(data=request.data)
        s.is_valid(raise_exception=True)
        d, me = s.validated_data, request.user
        name = d["name"].strip()
        if not name.lower().endswith("cluster"):
            name += " cluster"
        same = OrgUnit.objects.filter(level=Level.CLUSTER, name__iexact=name)
        if (same.exclude(pk=cluster.org_unit_id) if cluster else same).exists():
            raise ValidationError({"name": "There is already a cluster with this name."})
        if cluster is None:
            parents = list(OrgUnit.objects.filter(level=Level.HEAD_OFFICE, is_active=True)[:2])
            parent = d.get("parent") or (parents[0] if len(parents) == 1 else None)
            if parent is None:
                raise ValidationError({"parent": "Choose the head office."})
            base = "CL-" + (re.sub(r"[^a-z0-9]+", "-", name.lower().removesuffix(" cluster")).strip("-")[:20] or "new")
            code, n = base, 2
            while OrgUnit.objects.filter(code__iexact=code).exists():
                code, n = f"{base}-{n}", n + 1
            unit = OrgUnit.objects.create(code=code, name=name, level=Level.CLUSTER, parent=parent, created_by=me, updated_by=me)
            cluster = Cluster.objects.create(org_unit=unit, group_by=d["group_by"], created_by=me, updated_by=me)
        else:
            unit = cluster.org_unit
            if unit.name != name:
                unit.name, unit.updated_by = name, me
                unit.save()
            if cluster.group_by != d["group_by"]:
                cluster.group_by, cluster.updated_by = d["group_by"], me
                cluster.save()
        # Ticked guest houses and managers move here. Nothing is ever left without a cluster:
        # to take one out, tick it in the cluster where it belongs.
        for p in d["properties"]:
            if p.cluster_id != cluster.id:
                p.cluster, p.updated_by = cluster, me
                p.save()  # also moves its unit, and with it who can see it
        for u in d["managers"]:
            if u.org_unit_id != unit.id:
                Cluster.objects.filter(manager=u).update(manager=None)
                u.org_unit = unit
                u.save(update_fields=["org_unit"])
        first = User.objects.filter(role__code="CLM", is_active=True, org_unit=unit).first()
        Cluster.objects.filter(pk=cluster.pk).update(manager=first)
        return self._clusters()

    @extend_schema(**OBJ)
    @action(detail=False, methods=["get"])
    def clusters(self, request):
        return self._clusters()

    @extend_schema(**IO)
    @clusters.mapping.post
    @transaction.atomic
    def cluster_add(self, request):
        return self._save_cluster(request, None)

    def _cluster(self, pk) -> Cluster:
        c = Cluster.objects.filter(pk=pk, is_active=True).select_related("org_unit").first()
        if c is None:
            raise NotFound("No such cluster.")
        return c

    @extend_schema(**IO)
    @action(detail=False, methods=["put"], url_path=r"clusters/(?P<cluster_id>\d+)")
    @transaction.atomic
    def cluster_change(self, request, cluster_id=None):
        return self._save_cluster(request, self._cluster(cluster_id))

    @extend_schema(request=None, **OBJ)
    @action(detail=False, methods=["post"], url_path=r"clusters/(?P<cluster_id>\d+)/close")
    @transaction.atomic
    def cluster_close(self, request, cluster_id=None):
        c = self._cluster(cluster_id)
        unit = c.org_unit
        if Property.objects.filter(cluster=c, is_active=True).exists():
            raise ValidationError({"detail": "Move its guest houses to another cluster first."})
        if User.objects.filter(org_unit=unit, is_active=True).exists():
            raise ValidationError({"detail": "Somebody still works in this cluster. Move them first."})
        c.is_active, c.manager, c.updated_by = False, None, request.user
        c.save()
        unit.is_active, unit.updated_by = False, request.user
        unit.save()
        return self._clusters()

    # -- guest houses --------------------------------------------------------------------------------------
    @extend_schema(**OBJ)
    @action(detail=False)
    def houses(self, request):
        from apps.bookings.models import Booking

        managers = defaultdict(list)
        for u in User.objects.filter(role__code="PM", is_active=True):
            managers[u.org_unit_id].append(full_name(u))
        rooms = {r["property"]: r["n"] for r in _room_counts()}
        coming = {r["property"]: r["n"] for r in Booking.objects.filter(
            status__in=[Booking.Status.PENDING, Booking.Status.CONFIRMED], check_in__gte=timezone.localdate())
            .values("property").annotate(n=Count("id")).order_by()}
        return Response({"houses": [
            {"id": p.id, "name": p.name, "cluster": p.cluster.org_unit.name, "rooms": rooms.get(p.id, 0),
             "managers": managers[p.org_unit_id], "open": p.open_for_booking, "coming": coming.get(p.id, 0)}
            for p in Property.objects.filter(is_active=True).select_related("cluster__org_unit").order_by("name")]})

    # -- roles -------------------------------------------------------------------------------------------------
    @extend_schema(**OBJ)
    @action(detail=False, methods=["get"])
    def rights(self, request):
        return Response({
            "roles": list(Role.objects.filter(is_active=True).annotate(
                n=Count("users", filter=Q(users__is_active=True))).values("id", "code", "name", "level", "n")),
            "modules": list(Module.objects.filter(is_active=True).order_by("display_order").values("id", "code", "name")),
            "rights": [{"role": r, "module": m, "access": a}
                       for r, m, a in RolePermission.objects.values_list("role", "module", "access")]})

    @extend_schema(**IO)
    @rights.mapping.put
    @transaction.atomic
    def rights_save(self, request):
        s = RightIn(data=request.data.get("rights"), many=True)
        s.is_valid(raise_exception=True)
        for d in s.validated_data:
            row = RolePermission.objects.filter(role=d["role"], module=d["module"]).first() or \
                RolePermission(role=d["role"], module=d["module"], access=Access.NONE, created_by=request.user)
            if row.pk and row.access == d["access"]:
                continue
            row.access, row.updated_by = d["access"], request.user
            try:
                row.clean()
            except DjangoValidationError as e:
                raise ValidationError({"detail": e.messages}) from e
            row.save()
        return self.rights(request)

    @extend_schema(**OBJ)
    @action(detail=False, methods=["get"])
    def limits(self, request):
        types = ApprovalType.objects.filter(is_active=True).exclude(code="OOO")  # rooms out of order need no approval yet
        rows = {(x.role_id, x.approval_type_id): x for x in ApprovalLimit.objects.filter(is_active=True)}
        out = []
        for (role, typ), x in rows.items():
            out.append({"role": role, "type": typ, "limit": x.max_percent if x.max_percent is not None else x.max_amount})
        # The front desk decides nothing for others, but its limit is what it may give without asking.
        able = RolePermission.objects.filter(module__code__in=["APPROVALS", "BOOKINGS", "FRONTDESK", "RATES"],
                                             access=Access.FULL).values_list("role", flat=True)
        return Response({
            "types": [{"id": t.id, "code": t.code, "name": t.name, "by": LIMIT_BY.get(t.code, "")} for t in types],
            "roles": list(Role.objects.filter(is_active=True).exclude(code="SA").filter(
                Q(pk__in=able) | Q(pk__in={r for r, _ in rows})).values("id", "code", "name")), "limits": out})

    @extend_schema(**IO)
    @limits.mapping.put
    @transaction.atomic
    def limits_save(self, request):
        s = LimitIn(data=request.data.get("limits"), many=True)
        s.is_valid(raise_exception=True)
        for d in s.validated_data:
            by = LIMIT_BY.get(d["type"].code, "")
            limit = d["limit"] if by else None
            if by == "percent" and limit is not None and limit > 100:
                raise ValidationError({"detail": f"{d['role'].name}, {d['type'].name.lower()}: at most 100%."})
            row = ApprovalLimit.objects.filter(role=d["role"], approval_type=d["type"]).first()
            if row is None:
                if not d["allowed"]:
                    continue
                row = ApprovalLimit(role=d["role"], approval_type=d["type"], created_by=request.user)
            percent, amount = (limit if by == "percent" else None), (limit if by == "amount" else None)
            if row.pk and (row.is_active, row.max_percent, row.max_amount) == (d["allowed"], percent, amount):
                continue
            row.is_active, row.updated_by = d["allowed"], request.user
            if d["allowed"]:
                row.max_percent, row.max_amount = percent, amount
            row.save()
        return self.limits(request)

    # -- tax and bills -------------------------------------------------------------------------------------------
    @extend_schema(**OBJ)
    @action(detail=False, methods=["get"])
    def billing(self, request):
        rules = TaxRule.objects.filter(is_active=True).order_by("tariff_from", "name")
        kinds = {"room": 0, "food": 1, "other": 2}
        org = OrganisationProfile.objects.filter(is_active=True).first() or OrganisationProfile()
        return Response({
            "tax": [{"id": r.id, "type": r.charge_type, "name": r.name, "from": r.tariff_from, "up_to": r.tariff_to,
                     "percent": r.cgst_percent + r.sgst_percent}
                    for r in sorted(rules, key=lambda r: kinds.get(r.charge_type, 3))],
            "profile": ProfileIn(org).data,
            "own_gstin": Property.objects.filter(is_active=True).exclude(gstin="").count()})

    @extend_schema(**IO)
    @billing.mapping.put
    @transaction.atomic
    def billing_save(self, request):
        me = request.user
        if "tax" in request.data:
            s = TaxIn(data=request.data["tax"], many=True)
            s.is_valid(raise_exception=True)
            self._save_tax({d["id"].pk: d for d in s.validated_data}, me)
        if "profile" in request.data:
            org = OrganisationProfile.objects.filter(is_active=True).first()
            p = ProfileIn(org, data=request.data["profile"])
            p.is_valid(raise_exception=True)
            p.save(updated_by=me, **({} if org else {"created_by": me}))
        return self.billing(request)

    def _save_tax(self, new: dict, me) -> None:
        rooms = list(TaxRule.objects.filter(is_active=True, charge_type="room").order_by("tariff_from"))
        rules = rooms + list(TaxRule.objects.filter(is_active=True, pk__in=new).exclude(charge_type="room"))
        before = {r.pk: (r.name, r.tariff_from, r.tariff_to, r.cgst_percent, r.sgst_percent, r.igst_percent) for r in rules}
        for r in rules:
            if r.pk in new:
                total = new[r.pk]["percent"]
                r.cgst_percent = r.sgst_percent = total / 2
                r.igst_percent = total
        # The room slabs must follow each other without a gap, or a room would be billed without GST.
        start = Decimal(0)
        for i, r in enumerate(rooms):
            r.tariff_from = start
            if i == len(rooms) - 1:
                r.tariff_to = None
            else:
                top = (new.get(r.pk) or {}).get("up_to") or r.tariff_to
                if top is None or top <= start:
                    raise ValidationError({"detail": "Each room price limit must be higher than the one before."})
                r.tariff_to, start = top, top + Decimal("0.01")
            if len(rooms) > 1:
                r.name = f"Room up to {rupees(r.tariff_to)}" if i == 0 else \
                    f"Room above {rupees(r.tariff_from)}" + (f" up to {rupees(r.tariff_to)}" if r.tariff_to else "")
        for r in rules:
            now = (r.name, r.tariff_from, r.tariff_to, r.cgst_percent, r.sgst_percent, r.igst_percent)
            if now != before[r.pk]:
                r.updated_by = me
                r.save()

    # -- settings ------------------------------------------------------------------------------------------------
    @extend_schema(**OBJ)
    @action(detail=False, methods=["get"], url_path="settings")
    def rules(self, request):
        from apps.feedback.services import MESSAGE

        have = dict(GeneralSetting.objects.filter(key__in=SETTINGS, is_active=True).values_list("key", "value"))
        values = {k: have.get(k) or (MESSAGE if k == "feedback_message" else default) for k, (_, default) in SETTINGS.items()}
        policy = PasswordPolicy.objects.filter(is_active=True).first() or PasswordPolicy()
        return Response({"values": values, "policy": PolicyIn(policy).data})

    @extend_schema(**IO)
    @rules.mapping.put
    @transaction.atomic
    def rules_save(self, request):
        me = request.user
        values = request.data.get("values") or {}
        for key in SETTINGS:
            if key not in values:
                continue
            value = clean_setting(key, values[key])
            row = GeneralSetting.objects.filter(key=key).first() or GeneralSetting(key=key, created_by=me)
            if row.pk and row.value == value and row.is_active:
                continue
            row.value, row.is_active, row.updated_by = value, True, me
            row.save()
        if "policy" in request.data:
            row = PasswordPolicy.objects.filter(is_active=True).first()
            p = PolicyIn(row, data=request.data["policy"])
            p.is_valid(raise_exception=True)
            p.save(updated_by=me)
        return self.rules(request)

    # -- connections ---------------------------------------------------------------------------------------------
    @extend_schema(**OBJ)
    @action(detail=False)
    def connections(self, request):
        from apps.channels.providers import get_provider

        provider = get_provider()
        return Response({
            "channel_manager": provider.name if provider else "",
            "gateways": [{"id": g.id, "name": g.name, "provider": g.get_provider_display(), "mode": g.mode,
                          "houses": g.properties.count(), "key": g.key_reference, "key_state": key_state(g.key_reference),
                          "is_active": g.is_active} for g in PaymentGateway.objects.order_by("mode", "name")],
            "messages": [{"id": x.id, "kind": x.kind, "name": x.get_kind_display(), "provider": x.provider,
                          "sender": x.sender_id, "key": x.key_reference, "key_state": key_state(x.key_reference)}
                         for x in IntegrationSetting.objects.filter(kind__in=["sms", "whatsapp", "email"]).order_by("id")]})

    # -- activity --------------------------------------------------------------------------------------------------
    def _log(self, request):
        p = request.query_params
        qs = ActivityLog.objects.all()
        if p.get("q"):
            qs = qs.filter(Q(text__icontains=p["q"]) | Q(who__icontains=p["q"]))
        if p.get("area"):
            qs = qs.filter(area=p["area"])
        for key, look in (("date_from", "at__date__gte"), ("date_to", "at__date__lte")):
            try:
                day = parse_date(p.get(key) or "")
            except ValueError:
                day = None
            if day:
                qs = qs.filter(**{look: day})
        return qs

    @extend_schema(**OBJ)
    @action(detail=False)
    def activity(self, request):
        qs = self._log(request)
        n = qs.count()
        pages = max(1, -(-n // LOG_PAGE))
        page = request.query_params.get("page", "1")
        page = min(max(1, int(page)), pages) if page.isdigit() else 1
        return Response({"count": n, "page": page, "pages": pages,
                         "areas": list(ActivityLog.objects.order_by("area").values_list("area", flat=True).distinct()),
                         "rows": [log_row(x) for x in qs[(page - 1) * LOG_PAGE: page * LOG_PAGE]]})

    @extend_schema(responses={(200, "application/octet-stream"): OpenApiTypes.BINARY})
    @action(detail=False, url_path="activity/file")
    def activity_file(self, request):
        from apps.reports.table import Col, Table, workbook

        qs = self._log(request)
        rows = [[f"{timezone.localtime(x.at):%d-%m-%Y %H:%M:%S}", x.who, x.area, x.text,
                 "; ".join(f"{c['field']}: {c['old'] or '-'} -> {c['new'] or '-'}" for c in x.changes), x.ip or ""]
                for x in qs[:LOG_FILE_ROWS]]
        note = f"Only the newest {LOG_FILE_ROWS} lines. Choose fewer days for the rest." if qs.count() > LOG_FILE_ROWS else ""
        t = Table("Activity log", [Col("Time"), Col("Who"), Col("Area"), Col("What"), Col("Details"), Col("Computer")], rows, note)
        r = HttpResponse(workbook([("Activity log", t)], f"Made {timezone.localtime():%d %b %Y, %H:%M}"),
                         content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        r["Content-Disposition"] = f'attachment; filename="Activity-log_{timezone.localdate():%Y-%m-%d}.xlsx"'
        return r


def _room_counts():
    from apps.rooms.models import Room

    return Room.objects.filter(is_active=True).values("property").annotate(n=Count("id")).order_by()


def log_row(x: ActivityLog) -> dict:
    return {"id": x.id, "at": x.at, "who": x.who, "area": x.area, "text": x.text, "changes": x.changes}
