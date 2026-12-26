"""Rules about guest feedback: whom to ask, the message with the survey link, and the figures."""

from __future__ import annotations

from datetime import timedelta
from urllib.parse import urlparse

from django.db.models import Avg, Count, Q, QuerySet
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.bookings.models import Booking, Guest
from apps.core.scoping import FULL, is_super, module_access, scope_queryset
from apps.system.models import GeneralSetting

from .models import FeedbackRequest, Review

ASK_DAYS = 7  # guests who left this many days ago or less are listed to be asked
ANSWER_DAYS = 60  # the survey link works this long after check-out
MIN_REVIEWS = 3  # fewer reviews say little about a guest house, so it is left out of best and lowest
MESSAGE = ("Namaste {guest}, thank you for staying at {place}. Please tell us how it was, it takes one minute: "
           "{link}")
GOOGLE_HOSTS = ("google.com", "google.co.in", "g.page", "goo.gl", "g.co")


def setting(key: str, default: str) -> str:
    value = GeneralSetting.objects.filter(key=key, is_active=True).values_list("value", flat=True).first()
    return (value or "").strip() or default


def may_ask(user) -> bool:
    """The front desk, and whoever has full rights on Feedback."""
    return is_super(user) or FULL in (module_access(user, "FRONTDESK"), module_access(user, "FEEDBACK"))


def left_on(b: Booking):
    return timezone.localtime(b.checked_out_at).date() if b.checked_out_at else b.check_out


def recent_stays(user) -> QuerySet[Booking]:
    """Stays that ended in the last days, every one: choosing only happy guests would break Google's rules."""
    since = timezone.localdate() - timedelta(days=ASK_DAYS)
    return (scope_queryset(Booking.objects.filter(status=Booking.Status.CHECKED_OUT), user)
            .filter(Q(checked_out_at__date__gte=since) | Q(checked_out_at=None, check_out__gte=since)))


def whatsapp_number(g: Guest) -> str:
    """Country code and number, digits only, as wa.me links need it. Empty when there is no usable number."""
    raw = (g.mobile or "").strip()
    digits = "".join(c for c in raw if c in "0123456789")
    if raw.startswith("+") or digits.startswith("00"):
        digits = digits.removeprefix("00")
        return digits if 8 <= len(digits) <= 15 else ""
    digits = digits.lstrip("0")
    if len(digits) == 10:
        return "91" + digits
    return digits if len(digits) == 12 and digits.startswith("91") else ""


def ask(b: Booking, user) -> FeedbackRequest:
    if b.status != Booking.Status.CHECKED_OUT:
        raise ValidationError({"detail": "Ask for feedback after the guest has checked out."})
    if Review.objects.filter(booking=b).exists():
        raise ValidationError({"detail": "This guest has already answered."})
    if is_over(b):
        raise ValidationError({"detail": f"The guest left more than {ANSWER_DAYS} days ago."})
    return FeedbackRequest.objects.get_or_create(booking=b, defaults={"asked_by": user})[0]


def is_over(b: Booking) -> bool:
    return timezone.localdate() > left_on(b) + timedelta(days=ANSWER_DAYS)


def message_for(b: Booking) -> str:
    """The text to send. ``{link}`` stays in it: the dashboard knows the web address guests can open."""
    text = setting("feedback_message", MESSAGE)
    if "{link}" not in text:
        text += " {link}"
    return text.replace("{guest}", b.guest.full_name).replace("{place}", b.property.name)


def check_google_url(url: str) -> str:
    """Guests are sent to this address, so only Google's own are taken."""
    u = urlparse(url)
    host = (u.hostname or "").lower()
    if u.scheme != "https" or not any(host == h or host.endswith("." + h) for h in GOOGLE_HOSTS):
        raise ValidationError({"detail": "Copy the link from Google (it starts with https://g.page, "
                                         "https://maps.app.goo.gl or https://www.google.com)."})
    return url


def counted() -> QuerySet[Review]:
    return Review.objects.filter(is_removed=False)


NEEDS_REPLY = Q(rating__lte=Review.LOW, reply="")


def one(v) -> float | None:
    return None if v is None else round(float(v), 1)


def figures(qs: QuerySet[Review]) -> dict:
    """Average, number of reviews and shares of any set of reviews."""
    t = qs.order_by().aggregate(
        average=Avg("rating"), reviews=Count("id"), happy=Count("id", filter=Q(rating__gte=Review.HAPPY)),
        need_reply=Count("id", filter=NEEDS_REPLY), **{a: Avg(a) for a in Review.AREAS})
    return {"average": one(t["average"]), "reviews": t["reviews"], "happy": t["happy"], "need_reply": t["need_reply"],
            "areas": [{"key": a, "name": n, "average": one(t[a])} for a, n in Review.AREAS.items()]}


def by_property(qs: QuerySet[Review]) -> list[dict]:
    rows = (qs.order_by().values("property", "property__short_name")
            .annotate(average=Avg("rating"), reviews=Count("id")))
    return sorted(({"id": r["property"], "name": r["property__short_name"], "average": float(r["average"]),
                    "reviews": r["reviews"]} for r in rows), key=lambda r: (r["average"], -r["reviews"], r["name"]))
