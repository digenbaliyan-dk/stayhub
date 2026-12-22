"""
Rates API.

    GET  /api/rates/options/            places, room types, seasons and what this user may do
    GET  /api/rates/calendar/           ?property=&start=&days=  price and free rooms night by night
    GET  /api/rates/card/               the rate card (?property= for one guest house)
    PUT  /api/rates/card/<property>/    change the rate card of one guest house (head office)
    POST /api/rates/seasons/            add a season; PATCH /api/rates/seasons/<id>/ (head office)
    GET  /api/rates/changes/            rate changes (?status= ?mine=1 for those I may decide)
    POST /api/rates/changes/preview/    old and new prices, nothing is saved
    POST /api/rates/changes/            make a change (above the user's limit it waits for approval)
    POST /api/rates/changes/<id>/decide/   {decision: approve | reject, note}
    POST /api/rates/changes/<id>/stop/     take a change back
    GET  /api/rates/meals/              standard meal prices and the guest houses with their own
    POST /api/rates/meals/              set meal prices for all, a cluster or one guest house (head office)
    POST /api/rates/meals/reset/        {property, room_category}  back to the standard price
    GET  /api/rates/sites/              extra percent on each booking site; PATCH to change (head office)
    GET  /api/rates/rules/              limits on what booking sites may sell; POST to add
    POST /api/rates/rules/<id>/remove/
    GET  /api/rates/history/            who changed what
"""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import SAFE_METHODS, BasePermission
from rest_framework.response import Response

from apps.bookings.services import free_by_night
from apps.channels.models import BookingSource, ChannelMarkup, ChannelRule
from apps.channels.services import touch
from apps.core.scoping import can_view, is_super, scope_queryset, user_level
from apps.org.models import OrgUnit, Property
from apps.rooms.models import PropertyRoomCategory, RoomCategory

from . import services as S
from .models import MealPlan, MealPlanOverride, RateChange, RateLog, Season, Tariff

OBJ = {"responses": OpenApiTypes.OBJECT}
IO = {"request": OpenApiTypes.OBJECT, "responses": OpenApiTypes.OBJECT}
MONEY = {"max_digits": 10, "decimal_places": 2, "min_value": Decimal(0)}


class RatesAccess(BasePermission):
    message = "Your role does not allow this in rates."

    def has_permission(self, request, view) -> bool:
        u = request.user
        if not (u and u.is_authenticated):
            return False
        if view.action in ("changes", "decide"):  # approvers may have no Rates access
            return can_view(u, "RATES") or can_view(u, "APPROVALS")
        return can_view(u, "RATES") if request.method in SAFE_METHODS else S.may_change(u)


def _head_office(user):
    if not S.is_head_office(user):
        raise PermissionDenied("Only head office may change this.")


def _name(u) -> str:
    return u.get_full_name() or u.username if u else ""


def _category():
    return serializers.PrimaryKeyRelatedField(queryset=RoomCategory.objects.filter(is_active=True), required=False,
                                              allow_null=True, default=None)


class ChangeIn(serializers.Serializer):
    unit = serializers.IntegerField()
    room_category = _category()
    applies_to = serializers.ChoiceField(choices=["public", "govt"], default="public")
    mode = serializers.ChoiceField(choices=["pct", "set"], default="pct")
    value = serializers.DecimalField(max_digits=9, decimal_places=2)
    start_date = serializers.DateField()
    end_date = serializers.DateField()
    reason = serializers.CharField(max_length=200, required=False, allow_blank=True, default="")


class CardRow(serializers.Serializer):
    room_category = serializers.PrimaryKeyRelatedField(queryset=RoomCategory.objects.all())
    season = serializers.PrimaryKeyRelatedField(queryset=Season.objects.all(), allow_null=True, default=None)
    public = serializers.DecimalField(**MONEY, allow_null=True)
    govt = serializers.DecimalField(**MONEY, allow_null=True)
    extra_adult = serializers.DecimalField(max_digits=8, decimal_places=2, min_value=Decimal(0), default=Decimal(0))


class SeasonIn(serializers.ModelSerializer):
    class Meta:
        model = Season
        fields = ["id", "name", "kind", "start_date", "end_date", "is_active"]

    def validate(self, attrs):
        start = attrs.get("start_date", getattr(self.instance, "start_date", None))
        end = attrs.get("end_date", getattr(self.instance, "end_date", None))
        if end < start:
            raise serializers.ValidationError({"end_date": "The last night is before the first night."})
        if attrs.get("is_active", getattr(self.instance, "is_active", True)):
            clash = Season.objects.filter(is_active=True, start_date__lte=end, end_date__gte=start)
            clash = clash.exclude(pk=self.instance.pk if self.instance else None).first()
            if clash:
                raise serializers.ValidationError({"start_date": f"These dates overlap {clash.name}."})
        return attrs


class MealIn(serializers.Serializer):
    plan = serializers.PrimaryKeyRelatedField(queryset=MealPlan.objects.filter(is_active=True))
    price = serializers.DecimalField(max_digits=8, decimal_places=2, min_value=Decimal(0))
    offered = serializers.BooleanField()


class RuleIn(serializers.Serializer):
    unit = serializers.IntegerField()
    channel = serializers.PrimaryKeyRelatedField(
        queryset=BookingSource.objects.filter(channel_type="ota", is_active=True), required=False, allow_null=True,
        default=None)
    room_category = _category()
    kind = serializers.ChoiceField(choices=["CLOSE", "MIN", "KEEP"])
    value = serializers.IntegerField(min_value=0, max_value=60, default=0)
    start_date = serializers.DateField()
    end_date = serializers.DateField()
    note = serializers.CharField(max_length=200, required=False, allow_blank=True, default="")

    def validate(self, a):
        if a["end_date"] < a["start_date"] or a["end_date"] < timezone.localdate():
            raise serializers.ValidationError({"end_date": "Check the dates."})
        if a["kind"] == "MIN" and a["value"] < 2:
            raise serializers.ValidationError({"value": "Enter 2 nights or more."})
        if a["kind"] == "KEEP" and a["value"] < 1:
            raise serializers.ValidationError({"value": "Enter how many rooms to keep."})
        return a


def _valid(cls, data, **kw):
    s = cls(data=data, **kw)
    s.is_valid(raise_exception=True)
    return s.validated_data


def change_row(c: RateChange, user) -> dict:
    ok, why = S.can_decide(user, c)
    return {"id": c.id, "text": str(c), "unit": c.org_unit_id, "unit_name": c.org_unit.name,
            "applies_to": c.applies_to, "mode": c.mode, "value": c.value, "start_date": c.start_date,
            "end_date": c.end_date, "head_office": c.level <= S.HO, "status": c.status,
            "status_name": c.get_status_display(), "over": c.end_date < timezone.localdate(),
            "reason": c.reason, "limit_percent": c.limit_percent, "created_by_name": _name(c.created_by),
            "created_at": c.created_at, "decided_by_name": _name(c.decided_by), "decided_at": c.decided_at,
            "note": c.note, "can_decide": ok, "why_not": why, "can_stop": S.can_stop(user, c)}


class RatesViewSet(viewsets.ViewSet):
    permission_classes = [RatesAccess]

    def _props(self):
        return scope_queryset(Property.objects.filter(is_active=True), self.request.user) \
            .select_related("org_unit", "cluster__org_unit").order_by("name")

    def _prop(self, pid) -> Property:
        p = self._props().filter(pk=pid).first() if str(pid or "").isdigit() else None
        if p is None:
            raise ValidationError({"property": "Choose a guest house in your part of the organisation."})
        return p

    @extend_schema(**OBJ)
    @action(detail=False)
    def options(self, request):
        u = request.user
        props = list(self._props())
        paths = {x for p in props for x in S.path_and_above(p.org_unit.path)}
        units = scope_queryset(OrgUnit.objects.filter(path__in=paths), u).order_by("level", "name")
        limit = S.own_limit(u) if S.may_change(u) else None
        # State HQ and head office cover the same guest houses here, so only the top one is offered.
        tops = [x for x in units if x.level <= 2][:1]
        return Response({
            "units": [{"id": x.id, "name": x.name, "level": x.level} for x in [*tops, *(x for x in units if x.level > 2)]],
            "properties": [{"id": p.id, "unit": p.org_unit_id, "name": p.short_name} for p in props],
            "room_categories": [{"id": c.id, "code": c.code, "name": c.short_name}
                                for c in RoomCategory.objects.filter(is_active=True).order_by("display_order", "id")],
            "sites": [{"id": c.id, "name": c.name}
                      for c in BookingSource.objects.filter(channel_type="ota", is_active=True)],
            "seasons": [_season(s) for s in Season.objects.order_by("start_date")],
            "rights": {"change": S.may_change(u), "head_office": S.is_head_office(u), "limit": limit},
        })

    @extend_schema(**OBJ)
    @action(detail=False)
    def calendar(self, request):
        p = request.query_params
        prop = self._prop(p.get("property"))
        start = serializers.DateField().run_validation(p["start"]) if p.get("start") else timezone.localdate()
        n = serializers.IntegerField(min_value=1, max_value=62).run_validation(p.get("days") or 14)
        end = start + timedelta(days=n)
        nights = S.days(start, end - timedelta(days=1))
        book, free = S.RateBook(prop, start, end), free_by_night(prop, start, end)
        public, govt = S._basis_category("public"), S._basis_category("govt")
        rows = []
        for prc in PropertyRoomCategory.objects.filter(property=prop, is_active=True, count__gt=0) \
                .select_related("room_category").order_by("room_category__display_order"):
            cat = prc.room_category
            cells = []
            for d in nights:
                r, g = book.night(cat.id, public, "public", d), book.night(cat.id, govt, "govt", d)
                left, kept = free[cat.id][d]
                cells.append({"date": d, "card": r and r.card, "head_office": r and r.head_office, "rate": r and r.rate,
                              "govt": g and g.rate, "free": max(0, left - kept), "kept": min(kept, max(0, left))})
            rows.append({"room_category": cat.id, "name": cat.short_name, "sold_per_bed": cat.sold_per_bed,
                         "total": prc.count, "nights": cells})
        seasons = Season.objects.filter(is_active=True, start_date__lt=end, end_date__gte=start)
        return Response({"property": prop.id, "property_name": prop.name, "start": start, "days": n, "rows": rows,
                         "seasons": [_season(s) for s in seasons],
                         "changes": [change_row(c, request.user) for c in book.changes]})

    # -- rate card ------------------------------------------------------------------------------
    @extend_schema(**OBJ)
    @action(detail=False, url_path="card")
    def card_list(self, request):
        props = [self._prop(request.query_params["property"])] if request.query_params.get("property") \
            else list(self._props())
        out = {p.id: {"property": p.id, "property_name": p.short_name, "cluster": p.cluster.org_unit.name,
                      "rows": []} for p in props}
        rows: dict[tuple, dict] = {}
        for prc in PropertyRoomCategory.objects.filter(property__in=out, is_active=True, count__gt=0) \
                .order_by("room_category__display_order"):
            row = rows[(prc.property_id, prc.room_category_id, None)] = _card_row(prc.room_category_id, None)
            out[prc.property_id]["rows"].append(row)
        for t in Tariff.objects.filter(property__in=out, is_active=True).select_related("guest_category"):
            basis = t.guest_category.tariff_basis if t.guest_category_id else "public"
            if t.guest_category_id and t.guest_category.code not in ("PUBLIC", "GOVT_DUTY"):
                continue  # a price for one special guest category stays in Masters
            if (t.property_id, t.room_category_id, None) not in rows:
                continue
            key = (t.property_id, t.room_category_id, t.season_id)
            if key not in rows:
                rows[key] = _card_row(t.room_category_id, t.season_id)
                out[t.property_id]["rows"].append(rows[key])
            rows[key][basis] = t.base_rate
            if basis == "public":
                rows[key]["extra_adult"] = t.extra_adult
        return Response({"properties": list(out.values()), "may_edit": S.is_head_office(request.user)})

    @extend_schema(request=CardRow(many=True), **OBJ)
    @action(detail=False, methods=["put"], url_path=r"card/(?P<property_id>\d+)")
    @transaction.atomic
    def card_save(self, request, property_id=None):
        _head_office(request.user)
        prop = self._prop(property_id)
        s = CardRow(data=request.data, many=True)
        s.is_valid(raise_exception=True)
        have = set(PropertyRoomCategory.objects.filter(property=prop, is_active=True).values_list("room_category", flat=True))
        cats = {b: S._basis_category(b) for b in ("public", "govt")}
        said = []
        for r in s.validated_data:
            cat, season = r["room_category"], r["season"]
            if cat.id not in have:
                raise ValidationError({"detail": f"{prop.short_name} has no {cat.short_name} rooms."})
            if season is None and not r["public"]:
                raise ValidationError({"detail": f"{cat.short_name} needs an all-year public rate."})
            for basis in ("public", "govt"):
                new = r[basis]
                rows = Tariff.objects.filter(property=prop, room_category=cat, season=season, guest_category=cats[basis])
                t = rows.filter(is_active=True).first() or rows.first()
                old = t.base_rate if t and t.is_active else None
                extra = r["extra_adult"] if basis == "public" else (t.extra_adult if t else Decimal(0))
                if new is None:
                    if old is None:
                        continue
                    t.is_active = False
                elif t is None:
                    t = Tariff(property=prop, room_category=cat, season=season, guest_category=cats[basis],
                               created_by=request.user)
                elif old == new and t.extra_adult == extra:
                    continue
                if new is not None:
                    t.base_rate, t.extra_adult, t.is_active = new, extra, True
                t.updated_by = request.user
                t.save()
                if old != new:
                    said.append(f"{cat.short_name}{f' in {season.name}' if season else ''} {basis} "
                                f"{f'Rs {old:,.0f}' if old is not None else 'none'} to "
                                f"{f'Rs {new:,.0f}' if new is not None else 'none'}")
        if said:
            # The history line has room for about 300 characters: split a long list.
            for i in range(0, len(said), 4):
                S.log(request.user, prop.org_unit, f"Rate card, {prop.short_name}: {'; '.join(said[i:i + 4])}")
        return Response({"saved": len(said)})

    @extend_schema(request=SeasonIn, responses=SeasonIn)
    @action(detail=False, methods=["post"])
    @transaction.atomic
    def seasons(self, request):
        _head_office(request.user)
        s = SeasonIn(data=request.data)
        s.is_valid(raise_exception=True)
        base = f"S{s.validated_data['start_date']:%y%m%d}"
        code, n = base, 1
        while Season.objects.filter(code=code).exists():
            n += 1
            code = f"{base}-{n}"
        obj = s.save(code=code, created_by=request.user, updated_by=request.user)
        self._season_changed(obj, "added")
        return Response(_season(obj), status=201)

    @extend_schema(request=SeasonIn, responses=SeasonIn)
    @action(detail=False, methods=["patch"], url_path=r"seasons/(?P<season_id>\d+)")
    @transaction.atomic
    def season_edit(self, request, season_id=None):
        _head_office(request.user)
        obj = Season.objects.filter(pk=season_id).first()
        if obj is None:
            raise ValidationError({"detail": "No such season."})
        s = SeasonIn(obj, data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        self._season_changed(s.save(updated_by=request.user), "changed" if obj.is_active else "switched off")
        return Response(_season(obj))

    def _season_changed(self, s, what):
        top = OrgUnit.objects.order_by("level").first()
        S.log(self.request.user, top, f"Season {s.name}, {s.start_date:%d %b %Y} to {s.end_date:%d %b %Y}: {what}")
        touch(Tariff.objects.filter(season=s, is_active=True).values_list("property", flat=True).distinct())

    # -- changes ----------------------------------------------------------------------------------
    @extend_schema(**OBJ)
    @action(detail=False, methods=["get"])
    def changes(self, request):
        qs = S.visible(RateChange.objects.select_related("org_unit", "room_category", "created_by", "decided_by"),
                       request.user)
        if request.query_params.get("status"):
            qs = qs.filter(status__in=request.query_params["status"].split(","))
        if request.query_params.get("current") == "1":
            qs = qs.filter(end_date__gte=timezone.localdate())
        rows = [change_row(c, request.user) for c in qs[:300]]
        if request.query_params.get("mine") == "1":
            rows = [r for r in rows if r["can_decide"]]
        return Response({"results": rows})

    def _change_in(self):
        d = _valid(ChangeIn, self.request.data)
        d["unit"] = S.unit_in_scope(self.request.user, d["unit"])
        return d

    @extend_schema(request=ChangeIn, **OBJ)
    @changes.mapping.post
    @transaction.atomic
    def change_add(self, request):
        return Response(change_row(S.make_change(request.user, self._change_in()), request.user), status=201)

    @extend_schema(request=ChangeIn, **OBJ)
    @action(detail=False, methods=["post"], url_path="changes/preview")
    def preview(self, request):
        return Response(S.preview(S.build_change(request.user, self._change_in())))

    def _change(self, pk) -> RateChange:
        # Locked, so two people cannot decide the same request.
        qs = S.visible(RateChange.objects.all(), self.request.user)
        c = RateChange.objects.select_for_update().filter(pk__in=qs.filter(pk=pk).values("pk")).first()
        if c is None:
            raise ValidationError({"detail": "No such rate change."})
        return c

    @extend_schema(**IO)
    @action(detail=False, methods=["post"], url_path=r"changes/(?P<change_id>\d+)/decide")
    @transaction.atomic
    def decide(self, request, change_id=None):
        decision = request.data.get("decision")
        if decision not in ("approve", "reject"):
            raise ValidationError({"decision": "Send approve or reject."})
        c = S.decide(request.user, self._change(change_id), decision == "approve",
                     str(request.data.get("note") or "").strip())
        return Response(change_row(c, request.user))

    @extend_schema(request=None, **OBJ)
    @action(detail=False, methods=["post"], url_path=r"changes/(?P<change_id>\d+)/stop")
    @transaction.atomic
    def stop(self, request, change_id=None):
        return Response(change_row(S.stop(request.user, self._change(change_id)), request.user))

    # -- meals --------------------------------------------------------------------------------------
    @extend_schema(**OBJ)
    @action(detail=False, methods=["get"])
    def meals(self, request):
        own: dict[tuple, dict] = {}
        for o in scope_queryset(MealPlanOverride.objects.filter(is_active=True), request.user) \
                .select_related("property", "room_category", "meal_plan") \
                .order_by("property__name", "room_category__display_order"):
            row = own.setdefault((o.property_id, o.room_category_id), {
                "property": o.property_id, "property_name": o.property.short_name, "room_category": o.room_category_id,
                "room_name": o.room_category.short_name, "prices": {}})
            row["prices"][o.meal_plan_id] = {"price": o.price_per_person, "offered": o.offered}
        return Response({
            "plans": [{"id": m.id, "code": m.code, "name": m.name, "inclusions": m.inclusions,
                       "price": m.price_per_person, "offered": m.offered}
                      for m in MealPlan.objects.filter(is_active=True).order_by("price_per_person", "id")],
            "own": list(own.values()), "may_edit": S.is_head_office(request.user)})

    @extend_schema(request=MealIn(many=True), **OBJ)
    @meals.mapping.post
    @transaction.atomic
    def meals_save(self, request):
        """{unit, room_category, prices: [{plan, price, offered}]}. All guest houses + all rooms = the standard."""
        u = request.user
        _head_office(u)
        unit = S.unit_in_scope(u, request.data.get("unit"))
        cat = _category().run_validation(request.data.get("room_category") or None)
        s = MealIn(data=request.data.get("prices"), many=True)
        s.is_valid(raise_exception=True)
        prices = [p for p in s.validated_data if p["plan"].code != "EP"]
        if not prices:
            raise ValidationError({"prices": "Give at least one price."})
        if unit.level <= 2 and cat is None:
            for p in prices:
                p["plan"].price_per_person, p["plan"].offered, p["plan"].updated_by = p["price"], p["offered"], u
                p["plan"].save()
        else:
            inv = PropertyRoomCategory.objects.filter(property__in=S.properties_of(unit), is_active=True, count__gt=0)
            if cat:
                inv = inv.filter(room_category=cat)
            if not inv.exists():
                raise ValidationError({"room_category": "No guest house here has this room type."})
            for prc in inv:
                for p in prices:
                    key = {"property_id": prc.property_id, "room_category_id": prc.room_category_id,
                           "meal_plan": p["plan"]}
                    if p["price"] == p["plan"].price_per_person and p["offered"] == p["plan"].offered:
                        MealPlanOverride.objects.filter(**key).delete()  # same as the standard
                    else:
                        MealPlanOverride.objects.update_or_create(**key, defaults={
                            "price_per_person": p["price"], "offered": p["offered"], "is_active": True, "updated_by": u})
        S.log(u, unit, f"Meal prices, {unit.name}, {cat.short_name if cat else 'all room types'}: " + ", ".join(
            f"{p['plan'].name} " + (f"Rs {p['price']:,.0f}" if p["offered"] else "off") for p in prices))
        touch(S.properties_of(unit).values_list("pk", flat=True))
        return self.meals(request)

    @extend_schema(**IO)
    @action(detail=False, methods=["post"], url_path="meals/reset")
    @transaction.atomic
    def meals_reset(self, request):
        _head_office(request.user)
        prop = self._prop(request.data.get("property"))
        cat = _category().run_validation(request.data.get("room_category"))
        MealPlanOverride.objects.filter(property=prop, room_category=cat).delete()
        S.log(request.user, prop.org_unit, f"Meal prices, {prop.short_name}, {cat.short_name if cat else ''}: "
                                           "back to standard")
        touch([prop.pk])
        return self.meals(request)

    # -- booking sites --------------------------------------------------------------------------------
    @extend_schema(**OBJ)
    @action(detail=False, methods=["get"])
    def sites(self, request):
        rows = []
        marks = {m.channel_id: m for m in ChannelMarkup.objects.all()}
        for c in BookingSource.objects.filter(channel_type__in=["ota", "web"], is_active=True).order_by("-channel_type",
                                                                                                       "name"):
            m = marks.get(c.id)
            rows.append({"id": c.id, "name": c.name, "colour": c.colour, "is_ota": c.channel_type == "ota",
                         "commission_percent": c.commission_percent, "markup_percent": m.markup_percent if m else 0,
                         "min_percent": m.min_percent if m else 0, "max_percent": m.max_percent if m else 0})
        return Response({"sites": rows, "may_edit": S.is_head_office(request.user)})

    @extend_schema(**IO)
    @sites.mapping.patch
    @transaction.atomic
    def sites_save(self, request):
        """{channel, markup_percent}"""
        _head_office(request.user)
        c = BookingSource.objects.filter(pk=request.data.get("channel"), channel_type="ota").first()
        if c is None:
            raise ValidationError({"channel": "Choose a booking site."})
        v = serializers.DecimalField(max_digits=5, decimal_places=2).run_validation(request.data.get("markup_percent"))
        m, _ = ChannelMarkup.objects.get_or_create(channel=c)
        if not m.min_percent <= v <= m.max_percent:
            raise ValidationError({"markup_percent": f"{c.name}: from {float(m.min_percent):g}% to {float(m.max_percent):g}%. "
                                                     "The Super admin sets these limits under Masters."})
        if v != m.markup_percent:
            S.log(request.user, OrgUnit.objects.order_by("level").first(),
                  f"{c.name}: price over StayHub's rate {float(m.markup_percent):g}% to {float(v):g}%")
            m.markup_percent, m.updated_by = v, request.user
            m.save()
            touch(c.listings.values_list("property", flat=True))
        return self.sites(request)

    # -- rules for booking sites -------------------------------------------------------------------------
    def _may_remove(self, r: ChannelRule) -> bool:
        u = self.request.user
        return is_super(u) or (S.may_change(u) and r.org_unit.level >= user_level(u) and
                               scope_queryset(OrgUnit.objects.filter(pk=r.org_unit_id), u).exists())

    @extend_schema(**OBJ)
    @action(detail=False, methods=["get"])
    def rules(self, request):
        qs = S.visible(ChannelRule.objects.filter(is_active=True, end_date__gte=timezone.localdate()), request.user) \
            .select_related("org_unit", "channel", "room_category", "created_by")
        return Response({"results": [
            {"id": r.id, "text": str(r), "kind": r.kind, "unit_name": r.org_unit.name, "note": r.note,
             "created_by_name": _name(r.created_by), "can_remove": self._may_remove(r)} for r in qs]})

    @extend_schema(request=RuleIn, **OBJ)
    @rules.mapping.post
    @transaction.atomic
    def rule_add(self, request):
        d = _valid(RuleIn, request.data)
        unit = S.unit_in_scope(request.user, d.pop("unit"))
        r = ChannelRule.objects.create(org_unit=unit, created_by=request.user, updated_by=request.user, **d)
        S.log(request.user, unit, f"{r}, {unit.name}")
        touch(S.properties_of(unit).values_list("pk", flat=True))
        return self.rules(request)

    @extend_schema(request=None, **OBJ)
    @action(detail=False, methods=["post"], url_path=r"rules/(?P<rule_id>\d+)/remove")
    @transaction.atomic
    def rule_remove(self, request, rule_id=None):
        r = S.visible(ChannelRule.objects.filter(pk=rule_id, is_active=True), request.user).first()
        if r is None or not self._may_remove(r):
            raise PermissionDenied("You cannot remove this rule.")
        r.is_active, r.updated_by = False, request.user
        r.save()
        S.log(request.user, r.org_unit, f"{r}, {r.org_unit.name}: removed")
        touch(S.properties_of(r.org_unit).values_list("pk", flat=True))
        return self.rules(request)

    @extend_schema(**OBJ)
    @action(detail=False)
    def history(self, request):
        qs = S.visible(RateLog.objects.select_related("user", "org_unit"), request.user)[:200]
        return Response({"results": [{"id": x.id, "at": x.at, "who": _name(x.user), "text": x.text} for x in qs]})


def _season(s: Season) -> dict:
    return {"id": s.id, "name": s.name, "kind": s.kind, "start_date": s.start_date, "end_date": s.end_date,
            "is_active": s.is_active}


def _card_row(cat_id, season_id) -> dict:
    return {"room_category": cat_id, "season": season_id, "public": None, "govt": None, "extra_adult": Decimal(0)}
