"""
Guests API: everyone who booked, from every source.

    GET   /api/guests/               guests who booked in the user's scope
                                     ?search= ?segment=repeat|vip|blocked|in_house ?sort=spend|stays|last|name
    GET   /api/guests/summary/       totals for the top of the screen, and the block reasons
    GET   /api/guests/<id>/          one guest: details, bookings, history, others with the same number
    PATCH /api/guests/<id>/          change contact details, ID proof or the note for staff
    POST  /api/guests/<id>/vip/      {vip: true | false}
    POST  /api/guests/<id>/block/    {reason, note}
    POST  /api/guests/<id>/unblock/  {note}
    POST  /api/guests/<id>/photos/   a photo of the ID proof (multipart field "file"); optional
    GET   /api/guests/<id>/photos/<photo>/     the picture; DELETE removes it

Stays, nights and spend count only the bookings the user may see. The profile itself (VIP, note, block
list) is one for the whole state. "Spend" is what the guest paid for: stays billed to a department or
company are left out. A guest who spent enough (guest_vip_spend) is a VIP without being marked.
"""

from __future__ import annotations

from collections import defaultdict
from decimal import Decimal
from io import BytesIO

from django.core.files.base import ContentFile
from django.db import transaction
from django.db.models import Count, F, Q
from django.http import FileResponse
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from PIL import Image, ImageOps, UnidentifiedImageError
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.generics import get_object_or_404
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response

from apps.bookings import guests as G
from apps.bookings.api import booking_row
from apps.bookings.guests import STAYED, figures, vip_filter, vip_spend
from apps.bookings.models import Booking, Guest, GuestIdPhoto, GuestLog
from apps.core.permissions import ModulePermission
from apps.core.scoping import can_edit_model, can_view, is_super, scope_queryset
from apps.geography.models import IdProofType, Nationality

from .models import GuestBlockReason

PHOTO_TYPES = ("JPEG", "PNG", "WEBP")
PHOTO_MB = 10
SORTS = {"spend": ("-spend", "-stays"), "stays": ("-stays", "-spend"), "last": (F("last").desc(nulls_last=True),),
         "name": ("guest__full_name",)}
DETAILS = {"full_name": "name", "mobile": "mobile", "email": "email", "city": "city", "address": "address",
           "designation": "designation", "nationality": "nationality", "id_proof_type": "ID proof",
           "id_proof_no": "ID proof"}


def shown_id(g: Guest) -> str:
    """Aadhaar and other masked proofs show only the last 4 characters here."""
    if g.id_proof_no and g.id_proof_type_id and g.id_proof_type.mask_rule:
        return f"XXXX {g.id_proof_no[-4:]}"
    return g.id_proof_no


def guest_row(g: Guest, f: dict | None, limit: Decimal) -> dict:
    f = f or {}
    spend = Decimal(f.get("spend") or 0).quantize(Decimal("0.01"))
    return {"id": g.id, "full_name": g.full_name, "mobile": g.mobile, "city": g.city, "designation": g.designation,
            "is_vip": g.is_vip, "vip_by_spend": bool(limit and spend >= limit), "is_blocked": g.is_blocked,
            "stays": f.get("stays", 0), "nights": f["nights"].days if f.get("nights") else 0, "spend": spend,
            "last_stay": f.get("last"), "in_house": bool(f.get("in_house"))}


def clean_photo(f) -> bytes:
    """
    The upload as a plain JPEG of readable size. Making it anew drops hidden data such as the place where the
    phone took it, and anything that is not a picture.
    """
    if f is None:
        raise ValidationError({"file": "Choose a photo."})
    if f.size > PHOTO_MB * 1024 * 1024:
        raise ValidationError({"file": f"The photo is larger than {PHOTO_MB} MB."})
    try:
        img = Image.open(f, formats=PHOTO_TYPES)
        if img.width * img.height > 60_000_000:
            raise ValidationError({"file": "The photo has too many pixels. Take it again at a smaller size."})
        img = ImageOps.exif_transpose(img)
        img.thumbnail((1800, 1800))
        out = BytesIO()
        img.convert("RGB").save(out, "JPEG", quality=82)
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, SyntaxError, ValueError):
        raise ValidationError({"file": "This file is not a photo StayHub can read. Use a JPG, PNG or WEBP."}) from None
    return out.getvalue()


class GuestSerializer(serializers.ModelSerializer):
    mobile = serializers.RegexField(r"^\+?[0-9 -]{8,15}$", error_messages={"invalid": "Enter a valid mobile number."})
    id_proof_type = serializers.PrimaryKeyRelatedField(queryset=IdProofType.objects.filter(is_active=True),
                                                       required=False, allow_null=True)
    nationality = serializers.PrimaryKeyRelatedField(queryset=Nationality.objects.filter(is_active=True),
                                                     required=False, allow_null=True)
    staff_note = serializers.CharField(required=False, allow_blank=True, max_length=1000)

    class Meta:
        model = Guest
        fields = [*DETAILS, "staff_note"]


class GuestViewSet(viewsets.GenericViewSet):
    queryset = Guest.objects.select_related("id_proof_type", "nationality", "block_reason", "blocked_by")
    serializer_class = GuestSerializer
    permission_classes = [ModulePermission]
    filter_backends = []

    def get_queryset(self):
        qs, user = super().get_queryset(), self.request.user
        if is_super(user):
            return qs
        return qs.filter(pk__in=scope_queryset(Booking.objects.all(), user).order_by().values("guest"))

    def list(self, request):
        p = request.query_params
        limit = vip_spend()
        qs = figures(request.user)
        if p.get("search", "").strip():
            s = p["search"].strip()
            q = Q(guest__full_name__icontains=s) | Q(guest__mobile__icontains=s) | Q(guest__city__icontains=s)
            digits = "".join(c for c in s if c.isdigit())
            if len(digits) >= 4 and not any(c.isalpha() for c in s):
                q |= Q(guest__mobile_key__contains=digits[-10:])
            qs = qs.filter(q)
        segment = {"repeat": Q(stays__gt=1), "vip": vip_filter(limit), "blocked": Q(guest__is_blocked=True),
                   "in_house": Q(in_house__gt=0)}.get(p.get("segment"))
        if segment is not None:
            qs = qs.filter(segment)
        page = self.paginate_queryset(qs.order_by(*SORTS.get(p.get("sort"), SORTS["spend"]), "guest"))
        ids = [r["guest"] for r in page]
        people = Guest.objects.in_bulk(ids)
        places = defaultdict(list)
        for gid, name in scope_queryset(Booking.objects.filter(guest__in=ids, status__in=STAYED), request.user) \
                .order_by("property__short_name").values_list("guest", "property__short_name").distinct():
            places[gid].append(name)
        return self.get_paginated_response([{**guest_row(people[r["guest"]], r, limit), "places": places[r["guest"]]}
                                            for r in page])

    @extend_schema(responses=OpenApiTypes.OBJECT)
    @action(detail=False, methods=["get"])
    def summary(self, request):
        limit = vip_spend()
        n = Count("guest")
        totals = figures(request.user).aggregate(
            guests=n, stayed=Count("guest", filter=Q(stays__gt=0)), repeat=Count("guest", filter=Q(stays__gt=1)),
            vip=Count("guest", filter=vip_filter(limit)), blocked=Count("guest", filter=Q(guest__is_blocked=True)))
        return Response({**totals, "vip_spend": limit})

    def _detail(self, g: Guest) -> dict:
        user = self.request.user
        edit = can_edit_model(user, Guest)
        blocked = G.block_of(g)
        visible = self.get_queryset()
        rows = scope_queryset(Booking.objects.filter(guest=g), user).select_related(
            "property", "guest", "guest_category", "source", "account").annotate(rooms_count=Count("rooms")) \
            .order_by("-check_in", "-id") if can_view(user, "BOOKINGS") else Booking.objects.none()
        f = figures(user).filter(guest=g).order_by("guest").first()
        return {
            **guest_row(g, f, vip_spend()),
            "email": g.email, "address": g.address, "nationality": g.nationality_id,
            "nationality_name": str(g.nationality or ""), "id_proof_type": g.id_proof_type_id,
            "id_proof_type_name": str(g.id_proof_type or ""), "id_proof_no": shown_id(g), "staff_note": g.staff_note,
            "block": {
                "reason": blocked.block_reason.name if blocked.block_reason_id else "", "note": blocked.block_note,
                "at": blocked.blocked_at, "by": blocked.blocked_by.get_full_name() if blocked.blocked_by_id else "",
                # Blocked through another profile with the same number: that one has to be unblocked.
                "other_name": "" if blocked.pk == g.pk else blocked.full_name,
            } if blocked else None,
            "bookings_count": rows.count(), "bookings": [booking_row(b) for b in rows[:50]],
            "same_number": [{"id": x.id, "full_name": x.full_name, "is_blocked": x.is_blocked}
                            for x in visible.filter(mobile_key=g.mobile_key).exclude(pk=g.pk)[:10]] if g.mobile_key else [],
            "log": [{"id": x.id, "action": x.get_action_display(), "text": x.text, "at": x.at,
                     "by": x.user.get_full_name() if x.user_id else ""} for x in g.log.select_related("user")[:30]],
            "id_proof_types": [{"id": t.id, "name": t.name} for t in IdProofType.objects.filter(is_active=True)],
            "nationalities": [{"id": t.id, "name": t.name} for t in Nationality.objects.filter(is_active=True)],
            "photos": [{"id": x.id, "at": x.uploaded_at, "by": x.uploaded_by.get_full_name() if x.uploaded_by_id else ""}
                       for x in g.id_photos.select_related("uploaded_by")] if edit else [],
            "photos_most": GuestIdPhoto.MOST,
            "block_reasons": [{"id": r.id, "name": r.name} for r in GuestBlockReason.objects.filter(is_active=True)],
            "actions": (["edit"] if edit else []) + (["vip"] if edit and G.may_block(user) else [])
            + (["block"] if G.may_block(user) and not g.is_blocked else [])
            + (["unblock"] if G.may_unblock(user, g) else [])
            + (["book"] if can_edit_model(user, Booking) else []),
        }

    def retrieve(self, request, pk=None):
        return Response(self._detail(self.get_object()))

    @transaction.atomic
    def partial_update(self, request, pk=None):
        g = self.get_object()
        s = GuestSerializer(g, data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        G.check_identity(g, d, request.user)
        changed = [k for k, v in d.items() if getattr(g, k) != v]
        if not changed:
            return Response(self._detail(g))
        for k in changed:
            setattr(g, k, d[k])
        g.updated_by = request.user
        g.save()
        if "staff_note" in changed:
            G.log(g, GuestLog.Action.NOTE, request.user)
        what = list(dict.fromkeys(DETAILS[k] for k in changed if k in DETAILS))
        if what:
            G.log(g, GuestLog.Action.DETAILS, request.user, ", ".join(what))
        return Response(self._detail(g))

    @extend_schema(request={"multipart/form-data": OpenApiTypes.OBJECT}, responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["post"], parser_classes=[MultiPartParser])
    @transaction.atomic
    def photos(self, request, pk=None):
        g = self._locked()
        if g.id_photos.count() >= GuestIdPhoto.MOST:
            raise ValidationError({"detail": f"There are already {GuestIdPhoto.MOST} photos. Remove one first."})
        photo = GuestIdPhoto(guest=g, uploaded_by=request.user)
        photo.image.save("id.jpg", ContentFile(clean_photo(request.FILES.get("file"))), save=True)
        G.log(g, GuestLog.Action.PHOTO, request.user, "added")
        return Response(self._detail(g), status=201)

    @extend_schema(responses=OpenApiTypes.BINARY)
    @action(detail=True, methods=["get", "delete"], url_path=r"photos/(?P<photo>\d+)", url_name="photo")
    @transaction.atomic
    def photo(self, request, pk=None, photo=None):
        g = self.get_object()
        if not can_edit_model(request.user, Guest):
            raise PermissionDenied("Only those who may change guest details see the ID photo.")
        p = get_object_or_404(g.id_photos, pk=photo)
        if request.method == "GET":
            try:
                r = FileResponse(p.image.open("rb"), content_type="image/jpeg")
            except FileNotFoundError:
                raise NotFound("The picture file is missing on the server.") from None
            r["Cache-Control"] = "private, no-store"
            r["X-Content-Type-Options"] = "nosniff"
            return r
        storage, name = p.image.storage, p.image.name
        p.delete()
        transaction.on_commit(lambda: storage.delete(name))
        G.log(g, GuestLog.Action.PHOTO, request.user, "removed")
        return Response(self._detail(g))

    def _locked(self) -> Guest:
        """The guest, held so that two people cannot block and unblock at once."""
        g = self.get_object()
        Guest.objects.select_for_update().get(pk=g.pk)
        g.refresh_from_db()
        return g

    @extend_schema(request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["post"])
    @transaction.atomic
    def vip(self, request, pk=None):
        if not G.may_block(request.user):
            raise PermissionDenied("The guest house manager or a higher office marks VIP guests.")
        g = self._locked()
        want = request.data.get("vip")
        if not isinstance(want, bool):
            raise ValidationError({"vip": "Send true or false."})
        if g.is_vip != want:
            g.is_vip, g.updated_by = want, request.user
            g.save()
            G.log(g, GuestLog.Action.VIP if want else GuestLog.Action.NOT_VIP, request.user)
        return Response(self._detail(g))

    @extend_schema(request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["post"])
    @transaction.atomic
    def block(self, request, pk=None):
        if not G.may_block(request.user):
            raise PermissionDenied("The guest house manager or a higher office blocks a guest.")
        g = self._locked()
        if g.is_blocked:
            raise ValidationError({"detail": "This guest is already on the block list."})
        reason = GuestBlockReason.objects.filter(pk=_int(request.data.get("reason")), is_active=True).first()
        if reason is None:
            raise ValidationError({"reason": "Choose why the guest is blocked."})
        note = str(request.data.get("note") or "").strip()[:200]
        if not note:
            raise ValidationError({"note": "Write what happened. Head office reads it before allowing a booking."})
        g.is_blocked, g.block_reason, g.block_note = True, reason, note
        g.blocked_at, g.blocked_by, g.updated_by = timezone.now(), request.user, request.user
        g.save()
        G.log(g, GuestLog.Action.BLOCK, request.user, G.block_text(g))
        return Response(self._detail(g))

    @extend_schema(request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["post"])
    @transaction.atomic
    def unblock(self, request, pk=None):
        g = self._locked()
        if not g.is_blocked:
            raise ValidationError({"detail": "This guest is not on the block list."})
        if not G.may_unblock(request.user, g):
            raise PermissionDenied("Only head office takes a guest off the block list.")
        note = str(request.data.get("note") or "").strip()[:200]
        if not note:
            raise ValidationError({"note": "Say why the guest may book again."})
        g.is_blocked, g.block_reason, g.block_note, g.blocked_at, g.blocked_by = False, None, "", None, None
        g.updated_by = request.user
        g.save()
        G.log(g, GuestLog.Action.UNBLOCK, request.user, note)
        return Response(self._detail(g))


def _int(v) -> int | None:
    try:
        return int(v)
    except (TypeError, ValueError):
        return None
