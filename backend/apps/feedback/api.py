"""
Guest feedback API.

    GET  /api/feedback/                     reviews in the user's scope
                                            ?date_from ?date_to ?cluster ?property ?source ?show=need|low|replied ?search
    GET  /api/feedback/summary/             average, shares, trend, lowest and best guest houses (same filters)
    POST /api/feedback/                     type in a review from Google, a booking site or the comment book
    POST /api/feedback/<id>/reply/          {reply}
    POST /api/feedback/<id>/delivered/      the reply was sent to the guest or posted on the site
    POST /api/feedback/<id>/remove/         {note} take out a review typed in by mistake
    GET  /api/feedback/options/             guest houses, sources, what the user may do
    GET  /api/feedback/stays/               guests who left in the last days: asked, answered or still to ask
    POST /api/feedback/ask/                 {booking} the survey link and the message to send
    GET  /api/feedback/booking/<id>/        feedback of one stay, for the booking page
    GET, POST /api/feedback/google/         Google review link of each guest house

    GET, POST /api/survey/<token>/          the page the guest opens; no login, the token is the key

Nothing is sent by StayHub itself yet: staff press a button that opens WhatsApp with the message ready.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status, viewsets
from rest_framework.decorators import action, api_view, authentication_classes, permission_classes, throttle_classes
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle

from apps.bookings.models import Booking
from apps.core.permissions import ModulePermission
from apps.core.scoping import can_edit_model, can_view, scope_queryset
from apps.org.models import Property
from apps.reports.api import places
from apps.reports.scope import read_scope

from . import services as F
from .models import FeedbackRequest, Review, ReviewPage

SRC = Review.Source


def review_row(r: Review) -> dict:
    b = r.booking
    return {
        "id": r.id, "property": r.property_id, "property_name": r.property.name, "source": r.source,
        "source_name": r.get_source_display(), "guest_name": r.guest_name, "date": r.date, "rating": r.rating,
        "areas": [{"name": n, "rating": getattr(r, a)} for a, n in Review.AREAS.items() if getattr(r, a)],
        "comment": r.comment, "reply": r.reply, "replied_at": r.replied_at,
        "replied_by": r.replied_by.get_full_name() if r.replied_by_id else "", "delivered_at": r.delivered_at,
        "booking": b.id if b else None, "booking_no": b.booking_no if b else "",
        "whatsapp": F.whatsapp_number(b.guest) if b else "", "needs_reply": r.rating <= Review.LOW and not r.reply,
        "typed_in": r.source != SRC.SURVEY,
    }


class ReviewIn(serializers.ModelSerializer):
    """A review copied by hand. Our own survey is answered by the guest only."""

    source = serializers.ChoiceField(choices=[c for c in SRC.choices if c[0] != SRC.SURVEY])
    comment = serializers.CharField(required=False, allow_blank=True, max_length=4000)

    class Meta:
        model = Review
        fields = ["property", "source", "guest_name", "date", "rating", "comment"]

    def validate_property(self, p):
        if not scope_queryset(Property.objects.filter(pk=p.pk), self.context["request"].user).exists():
            raise serializers.ValidationError("That guest house is not in your part of the organisation.")
        return p

    def validate_date(self, d):
        if d > timezone.localdate():
            raise serializers.ValidationError("This day has not come yet.")
        return d


class SurveyIn(serializers.ModelSerializer):
    comment = serializers.CharField(required=False, allow_blank=True, max_length=2000)

    class Meta:
        model = Review
        fields = ["rating", *Review.AREAS, "comment"]


class FeedbackViewSet(viewsets.GenericViewSet):
    queryset = Review.objects.filter(is_removed=False).select_related("property", "booking__guest", "replied_by")
    serializer_class = ReviewIn
    permission_classes = [ModulePermission]
    filter_backends = []

    def get_queryset(self):
        return scope_queryset(super().get_queryset(), self.request.user)

    def _need_ask(self):
        if not F.may_ask(self.request.user):
            raise PermissionDenied("Your role does not ask guests for feedback.")

    def _period(self):
        """Reviews of the chosen days and guest houses."""
        s = read_scope(self.request.query_params, self.request.user, closed=True)
        return s, self.get_queryset().filter(date__range=(s.start, s.end), property__in=s.ids)

    def list(self, request):
        p = request.query_params
        _, qs = self._period()
        if p.get("source"):
            qs = qs.filter(source=p["source"])
        show = {"need": F.NEEDS_REPLY, "low": Q(rating__lte=Review.LOW), "replied": ~Q(reply="")}.get(p.get("show"))
        if show is not None:
            qs = qs.filter(show)
        if p.get("search", "").strip():
            s = p["search"].strip()
            qs = qs.filter(Q(guest_name__icontains=s) | Q(comment__icontains=s))
        return self.get_paginated_response([review_row(r) for r in self.paginate_queryset(qs)])

    @extend_schema(responses=OpenApiTypes.OBJECT)
    @action(detail=False, methods=["get"])
    def summary(self, request):
        s, qs = self._period()
        spread, sources = defaultdict(int), defaultdict(list)
        # Weeks for a short period, months for a long one.
        monthly = s.days > 120
        steps = defaultdict(list)
        for day, rating, source in qs.order_by().values_list("date", "rating", "source"):
            spread[rating] += 1
            sources[source].append(rating)
            steps[day.replace(day=1) if monthly else s.start + timedelta(days=(day - s.start).days // 7 * 7)].append(rating)
        average = lambda x: round(sum(x) / len(x), 1)  # noqa: E731
        ranked = [r for r in F.by_property(qs) if r["reviews"] >= F.MIN_REVIEWS] if len(s.props) > 1 else []
        low = min(6, (len(ranked) + 1) // 2)
        lowest, best = ranked[:low], ranked[low:][::-1][:6]  # a guest house is never in both lists
        asked = FeedbackRequest.objects.filter(booking__property__in=s.ids,
                                               asked_at__date__range=(s.start, s.end))
        return Response({
            **F.figures(qs), "scope": s.name, "period": s.period,
            "spread": [{"stars": n, "count": spread[n]} for n in (5, 4, 3, 2, 1)],
            "sources": sorted(({"key": k, "name": SRC(k).label, "reviews": len(v), "average": average(v)}
                               for k, v in sources.items()), key=lambda x: -x["reviews"]),
            "trend": [{"from": d, "average": average(v), "reviews": len(v)} for d, v in sorted(steps.items())],
            "trend_step": "month" if monthly else "week", "min_reviews": F.MIN_REVIEWS,
            "lowest": [{**r, "average": F.one(r["average"])} for r in lowest],
            "best": [{**r, "average": F.one(r["average"])} for r in best],
            "asked": asked.count(), "answered": asked.filter(booking__review__isnull=False).count()})

    @extend_schema(responses=OpenApiTypes.OBJECT)
    @action(detail=False, methods=["get"])
    def options(self, request):
        user = request.user
        return Response({**places(user), "sources": [{"key": k, "name": n} for k, n in SRC.choices],
                         "ask_days": F.ASK_DAYS, "web_address": F.setting("public_web_address", ""),
                         "actions": (["reply"] if can_edit_model(user, Review) else [])
                         + (["ask"] if F.may_ask(user) else [])})

    def create(self, request):
        s = self.get_serializer(data=request.data)
        s.is_valid(raise_exception=True)
        r = s.save(created_by=request.user, updated_by=request.user)
        return Response(review_row(r), status=status.HTTP_201_CREATED)

    @extend_schema(request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["post"])
    def reply(self, request, pk=None):
        r = self.get_object()
        text = str(request.data.get("reply") or "").strip()
        if len(text) < 5:
            raise ValidationError({"reply": "Write a short reply first."})
        if len(text) > 2000:
            raise ValidationError({"reply": "Keep the reply under 2,000 letters."})
        r.reply, r.replied_at, r.replied_by, r.updated_by = text, timezone.now(), request.user, request.user
        r.delivered_at = None  # a changed reply has to be sent again
        r.save()
        return Response(review_row(r))

    @extend_schema(request=None, responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["post"])
    def delivered(self, request, pk=None):
        r = self.get_object()
        if not r.reply:
            raise ValidationError({"detail": "Write the reply first."})
        r.delivered_at, r.updated_by = timezone.now(), request.user
        r.save()
        return Response(review_row(r))

    @extend_schema(request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["post"])
    def remove(self, request, pk=None):
        r = self.get_object()
        if r.source == SRC.SURVEY:
            raise ValidationError({"detail": "A guest's own answer cannot be taken out. Write a reply instead."})
        note = str(request.data.get("note") or "").strip()[:200]
        if not note:
            raise ValidationError({"note": "Say why, e.g. typed in twice."})
        r.is_removed, r.removed_note, r.updated_by = True, note, request.user
        r.save()
        return Response({"removed": r.id})

    # Asking guests. The front desk may do this without full rights on Feedback.

    @extend_schema(responses=OpenApiTypes.OBJECT)
    @action(detail=False, methods=["get"], permission_classes=[IsAuthenticated])
    def stays(self, request):
        self._need_ask()
        qs = F.recent_stays(request.user).select_related("guest", "property", "source", "feedback_request__asked_by",
                                                         "review")
        if request.query_params.get("property", "").isdigit():
            qs = qs.filter(property=request.query_params["property"])
        counts = {"to_ask": qs.filter(feedback_request=None, review=None).count(),
                  "asked": qs.filter(feedback_request__isnull=False, review=None).count(),
                  "answered": qs.filter(review__isnull=False).count()}
        which = {"asked": Q(feedback_request__isnull=False, review=None), "answered": Q(review__isnull=False)}
        qs = qs.filter(which.get(request.query_params.get("show"), Q(feedback_request=None, review=None)))
        page = self.paginate_queryset(qs.order_by("-check_out", "guest__full_name", "id"))
        r = self.get_paginated_response([stay_row(b) for b in page])
        r.data["counts"] = counts
        return r

    @extend_schema(request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT)
    @action(detail=False, methods=["post"], permission_classes=[IsAuthenticated])
    def ask(self, request):
        self._need_ask()
        b = self._stay(request.data.get("booking"))
        q = F.ask(b, request.user)
        return Response({"token": q.token, "message": F.message_for(b), "whatsapp": F.whatsapp_number(b.guest),
                         "web_address": F.setting("public_web_address", "")})

    def _stay(self, pk) -> Booking:
        if not str(pk).isdigit():
            raise ValidationError({"booking": "Choose a stay."})
        return get_object_or_404(scope_queryset(Booking.objects.select_related("guest", "property"),
                                                self.request.user), pk=pk)

    @extend_schema(responses=OpenApiTypes.OBJECT)
    @action(detail=False, methods=["get"], url_path=r"booking/(?P<booking>\d+)", permission_classes=[IsAuthenticated])
    def booking(self, request, booking=None):
        user = request.user
        if not (F.may_ask(user) or can_view(user, "FEEDBACK")):
            raise PermissionDenied("Your role does not see guest feedback.")
        b = self._stay(booking)
        r = Review.objects.filter(booking=b).select_related("property", "booking__guest", "replied_by").first()
        q = FeedbackRequest.objects.filter(booking=b).first()
        return Response({"review": review_row(r) if r else None, "asked_at": q.asked_at if q else None,
                         "can_ask": F.may_ask(user) and r is None and b.status == Booking.Status.CHECKED_OUT
                         and not F.is_over(b)})

    @extend_schema(request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT)
    @action(detail=False, methods=["get", "post"])
    def google(self, request):
        user = request.user
        props = scope_queryset(Property.objects.filter(is_active=True), user)
        if request.method == "POST":
            pk = request.data.get("property")
            p = get_object_or_404(props, pk=pk if str(pk).isdigit() else 0)
            url = str(request.data.get("google_url") or "").strip()
            if url:
                f = serializers.URLField(max_length=300)
                try:
                    url = F.check_google_url(f.run_validation(url))
                except serializers.ValidationError as e:
                    raise ValidationError(e.detail if isinstance(e.detail, dict) else {"detail": e.detail[0]}) from e
                ReviewPage.objects.update_or_create(property=p, defaults={"google_url": url, "updated_by": user},
                                                    create_defaults={"google_url": url, "created_by": user})
            else:
                ReviewPage.objects.filter(property=p).delete()
        links = dict(ReviewPage.objects.values_list("property", "google_url"))
        return Response([{"property": p.id, "name": p.name, "google_url": links.get(p.id, "")}
                         for p in props.order_by("name")])


def stay_row(b: Booking) -> dict:
    q = getattr(b, "feedback_request", None)
    r = getattr(b, "review", None)
    return {"id": b.id, "booking_no": b.booking_no, "guest_name": b.guest.full_name, "mobile": b.guest.mobile,
            "can_whatsapp": bool(F.whatsapp_number(b.guest)), "property_name": b.property.name,
            "source_name": b.source.name, "left_on": F.left_on(b), "asked_at": q.asked_at if q else None,
            "asked_by": q.asked_by.get_full_name() if q and q.asked_by_id else "", "rating": r.rating if r else None}


class SurveyThrottle(AnonRateThrottle):
    """Slows down anybody guessing links. A whole office may share one address, so not too low."""

    rate = "60/min"


@extend_schema(request=SurveyIn, responses=OpenApiTypes.OBJECT)
@api_view(["GET", "POST"])
@authentication_classes([])
@permission_classes([AllowAny])
@throttle_classes([SurveyThrottle])
def survey(request, token: str):
    """The guest's page. Shows only the guest house, first name and dates, never a number or the bill."""
    q = get_object_or_404(FeedbackRequest.objects.select_related("booking__property", "booking__guest"), token=token)
    b = q.booking
    done = Review.objects.filter(booking=b).exists()
    if request.method == "POST":
        if done:
            raise ValidationError({"detail": "You have already answered. Thank you."})
        if F.is_over(b):
            raise ValidationError({"detail": "This link is too old to answer."})
        s = SurveyIn(data=request.data)
        s.is_valid(raise_exception=True)
        try:
            with transaction.atomic():
                s.save(property=b.property, booking=b, source=SRC.SURVEY, guest_name=b.guest.full_name,
                       date=timezone.localdate())
        except IntegrityError as e:  # sent twice at the same moment
            raise ValidationError({"detail": "You have already answered. Thank you."}) from e
        done = True
    page = ReviewPage.objects.filter(property=b.property).first()
    return Response({
        "guest": b.guest.full_name.split(" ")[0], "place": b.property.name, "check_in": b.check_in,
        "check_out": b.check_out, "done": done, "over": F.is_over(b),
        "areas": [{"key": k, "name": n} for k, n in Review.AREAS.items()],
        # Shown to every guest after answering, whatever the rating: Google does not allow asking happy guests only.
        "google_url": page.google_url if page and done else ""})
