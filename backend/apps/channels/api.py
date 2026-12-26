"""
Booking sites (OTA channels) API. Head office changes things here; a cluster manager may look.

    GET   /api/channels/overview/          the sites: guest houses mapped, last update, bookings, commission
    POST  /api/channels/site/              {channel, selling}  pause or resume a site everywhere
    GET   /api/channels/houses/            each guest house: rooms mapped per site, waiting updates
    GET   /api/channels/mapping/           ?property=&channel=  hotel code and room codes; PUT to save
    POST  /api/channels/sync/              {all}  send waiting updates now (a few seconds' worth per call)
    GET   /api/channels/messages/          log (?status= ?incoming=1 ?property= ?channel=)
    POST  /api/channels/messages/<id>/retry/     try a failed booking message again
    POST  /api/channels/messages/<id>/handled/   somebody has dealt with it
    GET   /api/channels/test/              test mode: what can be booked where
    POST  /api/channels/test/              {mapping, check_in, nights}  act as a guest on a booking site
    POST  /api/channels/test/follow_up/    {booking, kind: CANCEL | MODIFY}
"""

from __future__ import annotations

from collections import defaultdict
from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import Count, DecimalField, ExpressionWrapper, F, Max, Q, Sum
from django.db.models.functions import Coalesce
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import SAFE_METHODS, BasePermission
from rest_framework.response import Response

from apps.bookings.models import Booking
from apps.core.scoping import FULL, can_view, is_super, module_access, scope_queryset, user_level
from apps.org.models import Property
from apps.rooms.models import PropertyRoomCategory
from apps.tariffs.models import MealPlan

from . import services as S
from .models import (BookingSource, ChannelListing, ChannelMapping, ChannelMarkup, ChannelMessage, ChannelSent,
                     ChannelSync)
from .providers import get_provider

OBJ = {"responses": OpenApiTypes.OBJECT}
IO = {"request": OpenApiTypes.OBJECT, "responses": OpenApiTypes.OBJECT}
MS = ChannelMessage.Status


def may_edit(user) -> bool:
    return is_super(user) or (user_level(user) <= 2 and module_access(user, "CHANNELS") == FULL)


class ChannelAccess(BasePermission):
    message = "Your role does not allow this for booking sites."

    def has_permission(self, request, view) -> bool:
        u = request.user
        if not (u and u.is_authenticated):
            return False
        if view.action == "sync":  # whoever changes rates may push them out
            return can_view(u, "CHANNELS") or module_access(u, "RATES") == FULL
        return can_view(u, "CHANNELS") if request.method in SAFE_METHODS else may_edit(u)


class MapRow(serializers.Serializer):
    room_category = serializers.IntegerField()
    meal_plan = serializers.IntegerField()
    ota_room_id = serializers.CharField(max_length=60, allow_blank=True)
    ota_rate_id = serializers.CharField(max_length=60, allow_blank=True)
    sync_on = serializers.BooleanField(default=True)


class MappingIn(serializers.Serializer):
    property = serializers.IntegerField()
    channel = serializers.IntegerField()
    hotel_code = serializers.CharField(max_length=60)
    is_on = serializers.BooleanField(default=True)
    rows = MapRow(many=True)


class TestIn(serializers.Serializer):
    mapping = serializers.IntegerField()
    check_in = serializers.DateField()
    nights = serializers.IntegerField(min_value=1, max_value=7)


def message_row(m: ChannelMessage) -> dict:
    return {"id": m.id, "at": m.at, "incoming": m.incoming, "kind": m.kind, "kind_name": m.get_kind_display(),
            "channel_name": m.channel.name if m.channel_id else str(m.payload.get("channel") or "?"),
            "colour": m.channel.colour if m.channel_id else "#5d6b80",
            "property_name": m.property.short_name if m.property_id else "", "ref": m.ref, "status": m.status,
            "status_name": m.get_status_display(), "text": m.text, "booking": m.booking_id,
            "booking_no": m.booking.booking_no if m.booking_id else "",
            "guest_name": m.booking.guest.full_name if m.booking_id
            else str((m.payload.get("guest") or {}).get("name") or "") if m.incoming else "",
            "updates": m.payload.get("updates", []) if not m.incoming else [],
            "handled_by_name": m.handled_by.get_full_name() if m.handled_by_id else ""}


class ChannelsViewSet(viewsets.ViewSet):
    permission_classes = [ChannelAccess]

    def _props(self):
        return scope_queryset(Property.objects.filter(is_active=True), self.request.user).order_by("name")

    def _pair(self, pid, cid):
        p = self._props().filter(pk=pid).first() if str(pid or "").isdigit() else None
        c = BookingSource.objects.filter(pk=cid, channel_type="ota").first() if str(cid or "").isdigit() else None
        if p is None or c is None:
            raise ValidationError({"detail": "Choose a guest house and a booking site."})
        return p, c

    @extend_schema(**OBJ)
    @action(detail=False)
    def overview(self, request):
        props = self._props()
        n = props.count()
        since = timezone.localdate() - timedelta(days=29)
        # A booking keeps its own commission; one made before that was recorded uses the site's percent.
        value = F("room_amount") - F("discount_amount") + F("extra_amount") + F("meal_amount")
        money = DecimalField(max_digits=16, decimal_places=4)
        sold = {r["source"]: r for r in Booking.objects.filter(
            property__in=props, source__channel_type="ota", created_at__date__gte=since, status__in=Booking.SOLD)
            .values("source").annotate(
                n=Count("id"), v=Sum(ExpressionWrapper(value, output_field=money)),
                c=Sum(Coalesce(F("commission_amount"),
                               ExpressionWrapper(value * F("source__commission_percent") / Decimal(100), output_field=money),
                               output_field=money)))}
        maps = {r["channel"]: r for r in ChannelMapping.objects.filter(property__in=props, is_active=True)
                .values("channel").annotate(rooms=Count("id"), houses=Count("property", distinct=True),
                                            last=Max("sent__sent_at"))}
        marks = dict(ChannelMarkup.objects.values_list("channel", "markup_percent"))
        bad = {r["channel"]: r["n"] for r in ChannelMessage.objects.filter(
            property__in=props, status__in=[MS.FAILED, MS.ATTENTION]).values("channel").annotate(n=Count("id"))
            .order_by()}
        provider = get_provider()
        sites = []
        for c in BookingSource.objects.filter(channel_type="ota", is_active=True):
            m, s = maps.get(c.id, {}), sold.get(c.id, {})
            sites.append({"id": c.id, "name": c.name, "colour": c.colour, "selling": c.selling,
                          "commission_percent": c.commission_percent, "markup_percent": marks.get(c.id, 0),
                          "houses": m.get("houses", 0), "rooms": m.get("rooms", 0), "last_sent": m.get("last"),
                          "problems": bad.get(c.id, 0), "bookings": s.get("n", 0), "value": round(s.get("v") or 0),
                          "commission": round(s.get("c") or 0)})
        problems = self._messages().filter(status__in=[MS.FAILED, MS.ATTENTION]).count()
        return Response({"provider": provider and {"code": provider.code, "name": provider.name}, "sites": sites,
                         "properties": n, "problems": problems, "may_edit": may_edit(request.user),
                         "waiting": ChannelSync.objects.filter(property__in=props, queued_at__isnull=False).count()})

    @extend_schema(**IO)
    @action(detail=False, methods=["post"])
    @transaction.atomic
    def site(self, request):
        c = BookingSource.objects.filter(pk=request.data.get("channel"), channel_type="ota").first()
        if c is None:
            raise ValidationError({"channel": "Choose a booking site."})
        c.selling = serializers.BooleanField().run_validation(request.data.get("selling"))
        c.updated_by = request.user
        c.save(update_fields=["selling", "updated_by", "updated_at"])
        S.touch(c.listings.values_list("property", flat=True))
        return self.overview(request)

    @extend_schema(**OBJ)
    @action(detail=False)
    def houses(self, request):
        props = self._props().select_related("cluster__org_unit", "channel_sync")
        per: dict[int, dict] = defaultdict(dict)
        on = {(x.property_id, x.channel_id): x.is_on for x in ChannelListing.objects.filter(property__in=props)}
        for r in ChannelMapping.objects.filter(property__in=props, is_active=True).values("property", "channel") \
                .annotate(n=Count("room_category", distinct=True)):
            per[r["property"]][r["channel"]] = {"rooms": r["n"], "is_on": on.get((r["property"], r["channel"]), False)}
        total = {r["property"]: r["n"] for r in PropertyRoomCategory.objects.filter(
            property__in=props, is_active=True, count__gt=0).values("property").annotate(n=Count("id")).order_by()}
        out = []
        for p in props:
            s = getattr(p, "channel_sync", None)
            out.append({"id": p.id, "name": p.short_name, "cluster": p.cluster.org_unit.name,
                        "room_types": total.get(p.id, 0), "sites": per[p.id], "waiting": bool(s and s.queued_at),
                        "last_ok": s.last_ok if s else None, "error": s.error if s else ""})
        return Response({"houses": out})

    @extend_schema(**OBJ)
    @action(detail=False, methods=["get"])
    def mapping(self, request):
        prop, c = self._pair(request.query_params.get("property"), request.query_params.get("channel"))
        return Response(self._mapping(prop, c))

    def _mapping(self, prop, c) -> dict:
        listing = ChannelListing.objects.filter(property=prop, channel=c).first()
        have = {(m.room_category_id, m.meal_plan_id): m for m in ChannelMapping.objects.filter(
            property=prop, channel=c, is_active=True)}
        plans = MealPlan.objects.filter(is_active=True).order_by("price_per_person", "id")
        rows = []
        for prc in PropertyRoomCategory.objects.filter(property=prop, is_active=True, count__gt=0) \
                .select_related("room_category").order_by("room_category__display_order"):
            for p in plans:
                m = have.get((prc.room_category_id, p.id))
                if m is None and not p.offered:
                    continue
                rows.append({"room_category": prc.room_category_id, "room_name": prc.room_category.short_name,
                             "count": prc.count, "meal_plan": p.id, "meal_name": p.name,
                             "ota_room_id": m.ota_room_id if m else "", "ota_rate_id": m.ota_rate_id if m else "",
                             "sync_on": m.sync_on if m else True})
        return {"property": prop.id, "channel": c.id, "hotel_code": listing.hotel_code if listing else "",
                "is_on": listing.is_on if listing else True, "rows": rows, "may_edit": may_edit(self.request.user)}

    @extend_schema(request=MappingIn, **OBJ)
    @mapping.mapping.put
    @transaction.atomic
    def mapping_save(self, request):
        s = MappingIn(data=request.data)
        s.is_valid(raise_exception=True)
        d, u = s.validated_data, request.user
        prop, c = self._pair(d["property"], d["channel"])
        other = ChannelListing.objects.filter(channel=c, hotel_code=d["hotel_code"]).exclude(property=prop).first()
        if other:
            raise ValidationError({"hotel_code": f"{other.property.short_name} already has this code on {c.name}."})
        ChannelListing.objects.update_or_create(channel=c, property=prop, defaults={
            "hotel_code": d["hotel_code"], "is_on": d["is_on"], "updated_by": u})
        inv = set(PropertyRoomCategory.objects.filter(property=prop, is_active=True).values_list("room_category", flat=True))
        plans = set(MealPlan.objects.filter(is_active=True).values_list("pk", flat=True))
        want, codes = {}, set()
        for r in d["rows"]:
            room, rate = r["ota_room_id"].strip(), r["ota_rate_id"].strip()
            if not room and not rate:
                continue
            if not (room and rate):
                raise ValidationError({"detail": "Each room needs both codes, the room code and the rate code."})
            if r["room_category"] not in inv or r["meal_plan"] not in plans:
                raise ValidationError({"detail": "This guest house does not have that room type or meal plan."})
            if (room, rate) in codes:
                raise ValidationError({"detail": f"The codes {room} / {rate} are used twice."})
            codes.add((room, rate))
            want[(r["room_category"], r["meal_plan"])] = (room, rate, r["sync_on"])
        have = {(m.room_category_id, m.meal_plan_id): m for m in ChannelMapping.objects.filter(
            property=prop, channel=c, is_active=True)}
        # A changed code is a different room for the site: the old row closes, a new row starts from nothing.
        for key, m in have.items():
            if key not in want or want[key][:2] != (m.ota_room_id, m.ota_rate_id):
                m.is_active, m.updated_by = False, u
                m.save()
        for key, (room, rate, on) in want.items():
            m = have.get(key)
            if m is not None and m.is_active:
                if m.sync_on != on:
                    m.sync_on, m.updated_by = on, u
                    m.save()
                continue
            # The same codes used before (now for another room, or switched off): nothing is left to close there.
            ChannelSent.objects.filter(mapping__channel=c, mapping__property=prop, mapping__is_active=False,
                                       mapping__ota_room_id=room, mapping__ota_rate_id=rate).delete()
            ChannelMapping.objects.create(channel=c, property=prop, room_category_id=key[0], meal_plan_id=key[1],
                                          ota_room_id=room, ota_rate_id=rate, sync_on=on, created_by=u, updated_by=u)
        S.touch([prop.pk])
        return Response(self._mapping(prop, c))

    @extend_schema(**IO)
    @action(detail=False, methods=["post"])
    def sync(self, request):
        if get_provider() is None:
            raise ValidationError({"detail": "No channel manager is connected yet."})
        props = list(self._props().values_list("pk", flat=True))
        if request.data.get("all"):
            S.touch(props)
        return Response(S.process_queue(4, props))

    # -- log ------------------------------------------------------------------------------------------
    def _messages(self):
        u = self.request.user
        qs = ChannelMessage.objects.select_related("channel", "property", "booking__guest", "handled_by")
        # A message with an unknown hotel code has no guest house: head office sees it.
        return qs if user_level(u) <= 2 else scope_queryset(qs, u)

    @extend_schema(**OBJ)
    @action(detail=False)
    def messages(self, request):
        p = request.query_params
        qs = self._messages()
        if p.get("status"):
            qs = qs.filter(status__in=p["status"].split(","))
        if p.get("incoming") in ("0", "1"):
            qs = qs.filter(incoming=p["incoming"] == "1")
        for k in ("property", "channel"):
            if (p.get(k) or "").isdigit():
                qs = qs.filter(**{k: p[k]})
        return Response({"results": [message_row(m) for m in qs[:100]]})

    def _message(self, pk) -> ChannelMessage:
        m = self._messages().filter(pk=pk).first()
        if m is None:
            raise ValidationError({"detail": "No such message."})
        return m

    @extend_schema(request=None, **OBJ)
    @action(detail=False, methods=["post"], url_path=r"messages/(?P<message_id>\d+)/retry")
    @transaction.atomic
    def retry(self, request, message_id=None):
        return Response(message_row(S.retry(self._message(message_id), request.user)))

    @extend_schema(request=None, **OBJ)
    @action(detail=False, methods=["post"], url_path=r"messages/(?P<message_id>\d+)/handled")
    def handled(self, request, message_id=None):
        m = self._message(message_id)
        if m.status not in (MS.FAILED, MS.ATTENTION):
            raise ValidationError({"detail": "Nothing to do for this message."})
        m.status, m.handled_by = MS.HANDLED, request.user
        m.save(update_fields=["status", "handled_by"])
        return Response(message_row(m))

    # -- test mode ---------------------------------------------------------------------------------------
    @extend_schema(**OBJ)
    @action(detail=False, methods=["get"])
    def test(self, request):
        """?property=: the rooms a guest can pick on each site, and the test bookings made so far."""
        prop = self._props().filter(pk=request.query_params.get("property")).first() \
            if (request.query_params.get("property") or "").isdigit() else None
        rooms = [{"id": m.id, "channel": m.channel_id, "name": f"{m.room_category.name}, {m.meal_plan.name.lower()}"}
                 for m in ChannelMapping.objects.filter(property=prop, is_active=True).select_related(
                     "room_category", "meal_plan").order_by("room_category__display_order", "meal_plan__price_per_person")] \
            if prop else []
        made = Booking.objects.filter(property__in=self._props(), from_channel=True, ota_ref__startswith="TEST-") \
            .select_related("property", "source").order_by("-id")[:10]
        return Response({"rooms": rooms, "bookings": [
            {"id": b.id, "booking_no": b.booking_no, "channel_name": b.source.name, "property_name": b.property.short_name,
             "check_in": b.check_in, "check_out": b.check_out, "status": b.status, "status_name": b.get_status_display(),
             "total_amount": b.total_amount} for b in made]})

    @extend_schema(request=TestIn, **OBJ)
    @test.mapping.post
    def test_make(self, request):
        s = TestIn(data=request.data)
        s.is_valid(raise_exception=True)
        m = ChannelMapping.objects.filter(pk=s.validated_data["mapping"], is_active=True, property__in=self._props()) \
            .select_related("channel", "property", "room_category").first()
        if m is None:
            raise ValidationError({"mapping": "Choose a room."})
        S.sync_property(m.property_id)
        return Response(message_row(S.test_booking(m, s.validated_data["check_in"], s.validated_data["nights"],
                                                   request.user)), status=201)

    @extend_schema(**IO)
    @action(detail=False, methods=["post"], url_path="test/follow_up")
    def follow_up(self, request):
        b = Booking.objects.filter(pk=request.data.get("booking"), property__in=self._props(), from_channel=True).first()
        kind = request.data.get("kind")
        if b is None or kind not in ("CANCEL", "MODIFY"):
            raise ValidationError({"detail": "Choose a test booking and what the guest does."})
        return Response(message_row(S.test_follow_up(b, kind, request.user)))
