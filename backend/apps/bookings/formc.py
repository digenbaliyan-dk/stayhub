"""
Form C (Form III in the Immigration and Foreigners Rules 2025): particulars of foreign guests.

    GET    /api/form-c/?booking=<id>      forms of one booking
    GET    /api/form-c/blank/?booking=    what a new form starts with (known from the profile and earlier stays)
    POST   /api/form-c/                   {booking, full_name, ...}; PATCH and DELETE /api/form-c/<id>/
    POST   /api/form-c/<id>/sent/         {what: "arrival" | "departure" | "undo", frro_ref}
    GET    /api/form-c/<id>/pdf/          to print and have the guest sign

Optional: nothing else in StayHub waits for a form. The report to the FRRO itself is due within 24 hours of
arrival, and again of departure (rule 17). StayHub does not send it; staff enter it on the FRRO website and
mark it here. A form marked as sent is locked and is kept.
"""

from __future__ import annotations

from datetime import timedelta
from io import BytesIO
from xml.sax.saxutils import escape

from django.db import transaction
from django.http import HttpResponse
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from reportlab.lib import colors
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, Spacer
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.generics import get_object_or_404
from rest_framework.response import Response

from apps.billing.pdf import BODY, H1, SMALL, _doc, _grid
from apps.core.permissions import ModulePermission
from apps.core.scoping import can_edit_model, scope_queryset

from . import guests as G
from .models import Booking, FormC, Guest, GuestLog

DUE = timedelta(hours=24)
OPEN = (Booking.Status.CONFIRMED, Booking.Status.CHECKED_IN, Booking.Status.CHECKED_OUT)


def is_foreign(g: Guest) -> bool:
    """By nationality; when that is not filled in, by an ID proof that foreigners use (passport)."""
    if g.nationality_id:
        return g.nationality.code != "IN"
    return bool(g.id_proof_type_id and g.id_proof_type.is_for_foreigners)


def row(f: FormC) -> dict:
    b, now = f.booking, timezone.now()
    due = None
    if b.checked_in_at and not f.sent_at:
        due = b.checked_in_at + DUE
    elif b.checked_out_at and not f.departure_sent_at:
        due = b.checked_out_at + DUE
    return {**FormCSerializer(f).data, "sent_at": f.sent_at, "departure_sent_at": f.departure_sent_at,
            "frro_ref": f.frro_ref, "due": due, "late": bool(due and due < now)}


def summary(b: Booking, user) -> dict | None:
    """For the booking page. None when the user may not see passport details."""
    if not can_edit_model(user, FormC):
        return None
    return {"foreign": is_foreign(b.guest), "can_add": b.status in OPEN,
            "due": b.checked_in_at + DUE if b.checked_in_at else None,
            "forms": [row(f) for f in b.form_cs.select_related("booking")]}


class FormCSerializer(serializers.ModelSerializer):
    class Meta:
        model = FormC
        fields = ["id", "booking", *FormC.KEEP, "arrived_india", "arrived_from", "previous_stay", "purpose",
                  "next_destination", "remarks"]

    def validate(self, attrs):
        get = lambda k: attrs.get(k, getattr(self.instance, k, None))  # noqa: E731
        errors = {}
        today = timezone.localdate()
        for k in ("date_of_birth", "passport_issued", "visa_issued"):
            if get(k) and get(k) > today:
                errors[k] = "This date is in the future."
        for a, z in (("passport_issued", "passport_expires"), ("visa_issued", "visa_expires")):
            if get(a) and get(z) and get(z) < get(a):
                errors[z] = "The end date is before the issue date."
        if errors:
            raise serializers.ValidationError(errors)
        return attrs


class FormCViewSet(viewsets.GenericViewSet):
    queryset = FormC.objects.select_related("booking__property", "booking__guest")
    serializer_class = FormCSerializer
    permission_classes = [ModulePermission]
    filter_backends = []

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if not can_edit_model(request.user, FormC):  # passport numbers are not for look-only roles
            raise PermissionDenied("Only those who may change guest details see Form C.")

    def get_queryset(self):
        return scope_queryset(super().get_queryset(), self.request.user)

    def _booking(self, pk) -> Booking:
        if not str(pk or "").isdigit():
            raise ValidationError({"booking": "Give the booking."})
        return get_object_or_404(scope_queryset(Booking.objects.select_related("guest", "property"), self.request.user),
                                 pk=pk)

    def _unlocked(self) -> FormC:
        f = get_object_or_404(self.get_queryset().select_for_update(of=("self",)), pk=self.kwargs["pk"])
        if f.sent_at:
            raise ValidationError({"detail": "This form is marked as sent. Undo that first to change it."})
        return f

    def list(self, request):
        b = self._booking(request.query_params.get("booking"))
        return Response([row(f) for f in b.form_cs.select_related("booking")])

    @extend_schema(responses=OpenApiTypes.OBJECT)
    @action(detail=False, methods=["get"])
    def blank(self, request):
        b = self._booking(request.query_params.get("booking"))
        g = b.guest
        if b.form_cs.filter(full_name__iexact=g.full_name).exists():
            return Response({})  # the lead guest has one: this is for somebody travelling along
        last = FormC.objects.filter(booking__guest=g, full_name__iexact=g.full_name).order_by("-id").first()
        if last:
            return Response({k: getattr(last, k) for k in FormC.KEEP})
        passport = bool(g.id_proof_type_id and g.id_proof_type.is_for_foreigners)
        nation = g.nationality.name if g.nationality_id and g.nationality.code != "OTHER" else ""
        return Response({"full_name": g.full_name, "nationality": nation, "home_address": g.address[:300],
                         "phone_india": g.mobile, "email": g.email, "passport_no": g.id_proof_no[:30] if passport else ""})

    @transaction.atomic
    def create(self, request):
        b = self._booking(request.data.get("booking"))
        if b.status not in OPEN:
            raise ValidationError({"detail": f"This booking is {b.get_status_display().lower()}."})
        s = FormCSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        f = s.save(booking=b, created_by=request.user, updated_by=request.user)
        G.log(b.guest, GuestLog.Action.FORM_C, request.user, f"{f.full_name}, {b.booking_no}: added")
        return Response(row(f), status=201)

    @transaction.atomic
    def partial_update(self, request, pk=None):
        f = self._unlocked()
        s = FormCSerializer(f, data={k: v for k, v in request.data.items() if k != "booking"}, partial=True)
        s.is_valid(raise_exception=True)
        return Response(row(s.save(updated_by=request.user)))

    @transaction.atomic
    def destroy(self, request, pk=None):
        f = self._unlocked()
        G.log(f.booking.guest, GuestLog.Action.FORM_C, request.user,
              f"{f.full_name}, {f.booking.booking_no}: removed")
        f.delete()
        return Response({"deleted": True})

    @extend_schema(request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["post"])
    @transaction.atomic
    def sent(self, request, pk=None):
        f = get_object_or_404(self.get_queryset().select_for_update(of=("self",)), pk=pk)
        what, b = request.data.get("what"), f.booking
        if what == "arrival":
            if not b.checked_in_at:
                raise ValidationError({"detail": "The guest has not checked in yet."})
            f.sent_at = f.sent_at or timezone.now()
            f.frro_ref = str(request.data.get("frro_ref") or f.frro_ref).strip()[:60]
            text = "arrival entered on the FRRO website"
        elif what == "departure":
            if not f.sent_at or not b.checked_out_at:
                raise ValidationError({"detail": "First the arrival has to be entered and the guest checked out."})
            f.departure_sent_at = f.departure_sent_at or timezone.now()
            text = "departure entered on the FRRO website"
        elif what == "undo":
            f.sent_at = f.departure_sent_at = None
            text = "no longer marked as sent"
        else:
            raise ValidationError({"what": "Say arrival, departure or undo."})
        f.updated_by = request.user
        f.save()
        G.log(b.guest, GuestLog.Action.FORM_C, request.user, f"{f.full_name}, {b.booking_no}: {text}")
        return Response(row(f))

    @extend_schema(responses=OpenApiTypes.BINARY)
    @action(detail=True, methods=["get"])
    def pdf(self, request, pk=None):
        f = self.get_object()
        r = HttpResponse(form_pdf(f), content_type="application/pdf")
        r["Content-Disposition"] = f'inline; filename="form-c-{f.booking.booking_no}-{f.pk}.pdf"'.replace("/", "-")
        return r


def form_pdf(f: FormC) -> bytes:
    b, p = f.booking, f.booking.property
    buf = BytesIO()
    doc = _doc(buf, "Form C")

    def show(v) -> str:
        return f"{v:%d %b %Y}" if hasattr(v, "strftime") else escape(str(v or ""))

    def when(at, day) -> tuple[str, str]:
        at = timezone.localtime(at) if at else None
        return (f"{at:%d %b %Y}", f"{at:%H:%M}") if at else (f"{day:%d %b %Y} (planned)", "")

    def part(title: str, pairs: list) -> list:
        """Two label and value pairs in a row; a pair with an empty label fills the row's other half."""
        cells = [[Paragraph(escape(k), SMALL), Paragraph(show(v), BODY)] for k, v in pairs]
        if len(cells) % 2:
            cells.append(["", ""])
        w = doc.width
        return [Paragraph(f"<b>{title}</b>", BODY), Spacer(1, 1 * mm),
                _grid([cells[i] + cells[i + 1] for i in range(0, len(cells), 2)],
                      [w * 0.17, w * 0.33, w * 0.17, w * 0.33], header=False,
                      extra=[("BOX", (0, 0), (-1, -1), 0.5, colors.grey), ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]),
                Spacer(1, 3.5 * mm)]

    in_day, in_time = when(b.checked_in_at, b.check_in)
    out_day, out_time = when(b.checked_out_at, b.check_out)
    head = _grid([[[Paragraph("FORM C", H1), Paragraph("Particulars of a foreigner staying at the premises (Form III, "
                                                        "Immigration and Foreigners Rules, 2025)", BODY),
                    Spacer(1, 2 * mm), Paragraph(f"Booking {escape(b.booking_no or '')}", SMALL)],
                   Paragraph("Photograph", SMALL)]],
                 [doc.width - 32 * mm, 32 * mm], header=False,
                 extra=[("LINEBELOW", (0, 0), (-1, -1), 0, colors.white), ("BOX", (1, 0), (1, 0), 0.5, colors.grey),
                        ("BOTTOMPADDING", (1, 0), (1, 0), 32 * mm)])
    story = [head, Spacer(1, 4 * mm),
             *part("Place of stay", [("Name", p.name), ("Phone", p.phone), ("Address", p.address), ("Email", p.email)]),
             *part("Guest", [("Name as in passport", f.full_name), ("Nationality", f.nationality),
                             ("Sex", f.get_sex_display()), ("Date of birth", f.date_of_birth),
                             ("Address in home country", f.home_address), ("Phone in India", f.phone_india),
                             ("Email", f.email)]),
             *part("Passport and visa", [
                 ("Passport number", f.passport_no), ("Visa or OCI number", f.visa_no),
                 ("Passport issued at", f.passport_place), ("Visa type", f.visa_type),
                 ("Passport issued on", f.passport_issued), ("Visa issued at", f.visa_place),
                 ("Passport valid until", f.passport_expires), ("Visa issued on", f.visa_issued),
                 ("", ""), ("Visa valid until", f.visa_expires)]),
             *part("Arrival", [("Arrived from", f.arrived_from), ("Arrival in India", f.arrived_india),
                               ("Date of arrival here", in_day), ("Time", in_time),
                               ("Previous place of stay", f.previous_stay), ("Purpose of visit", f.purpose)]),
             *part("Departure", [("Date of departure", out_day), ("Time", out_time),
                                 ("Next destination", f.next_destination), ("Remarks", f.remarks)]),
             Spacer(1, 14 * mm),
             _grid([[Paragraph("Signature of the guest", SMALL), Paragraph("Signature of the guest house", SMALL)]],
                   [doc.width / 2] * 2, header=False, extra=[("LINEBELOW", (0, 0), (-1, -1), 0, colors.white)]),
             Spacer(1, 3 * mm),
             Paragraph((f"Entered on the FRRO website on {timezone.localtime(f.sent_at):%d %b %Y, %H:%M}. "
                        f"Reference: {escape(f.frro_ref or 'not noted')}.") if f.sent_at else
                       "Not yet entered on the FRRO website. A printed copy does not replace the online report.", SMALL)]
    doc.build(story)
    return buf.getvalue()
