"""
The activity log: every change to users, rights, settings, masters and guest houses.

It listens to Django's save signals, so a change made on any screen, in the API or in Django admin is
logged without the screen having to do anything. Changes StayHub makes by itself (seeding, migrations,
commands) have no signed-in user and are not logged. Bookings, bills, guests and room status keep a
history of their own.

A queryset ``.update()`` or ``bulk_create()`` sends no signal: call ``record()`` there.
"""

from __future__ import annotations

from contextvars import ContextVar

from django.contrib.auth.signals import user_logged_in
from django.db import models
from django.db.models.signals import m2m_changed, post_delete, post_save, pre_save
from django.dispatch import receiver

from apps.core.models import ActiveModel

from .models import ActivityLog

_request: ContextVar = ContextVar("stayhub_request", default=None)

# Logged although they are not masters.
ALSO = {"users.User", "tariffs.RateChange", "sales_channels.ChannelListing", "sales_channels.ChannelRule"}
SKIP = {"id", "created_at", "updated_at", "created_by", "updated_by", "path"}
# Changed by daily work or by StayHub itself.
SKIP_IN = {
    "rooms.Room": {"status"},
    "finance.InvoiceSeries": {"next_number"},
    "users.User": {"last_login", "date_joined", "is_superuser", "failed_logins", "locked_until", "password_changed_at",
                   "must_change_password"},
}
AREAS = {"USERS": "Users & rights", "RATES": "Rates", "CHANNELS": "Booking sites", "ACCOUNTS": "Tax & accounts",
         "PROPERTIES": "Guest houses", "SUPERADMIN": "Settings", "CORPORATE": "Corporate & govt",
         "RESTAURANT": "Restaurant", "HOUSEKEEPING": "Housekeeping", "BOOKINGS": "Bookings", "MASTERS": "Masters"}
SIGN_IN = "Sign-in"


class ActivityMiddleware:
    """Remembers the request. REST framework sets ``request.user`` on it once the token is checked."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        token = _request.set(request)
        try:
            return self.get_response(request)
        finally:
            _request.reset(token)


def current_user():
    user = getattr(_request.get(), "user", None)
    return user if user is not None and user.is_authenticated else None


def record(text: str, area: str, changes: list[dict] | None = None, user=None) -> None:
    """Write one line. Does nothing when no person is behind the change."""
    user = user or current_user()
    if user is None:
        return
    request = _request.get()
    name = user.get_full_name()
    ActivityLog.objects.create(
        user=user, who=f"{name} ({user.username})" if name else user.username, area=area, text=text[:300],
        changes=changes or [], ip=(request.META.get("REMOTE_ADDR") or None) if request is not None else None)


def _tracked(sender) -> bool:
    return issubclass(sender, ActiveModel) or sender._meta.label in ALSO


def _area(sender) -> str:
    return AREAS.get(getattr(sender, "MODULE", "MASTERS"), "Masters")


def _name(obj) -> str:
    kind = str(obj._meta.verbose_name)
    text = str(obj)
    if obj._meta.label == "users.User":
        text = f"{obj.get_full_name()} ({obj.username})".strip() if obj.get_full_name() else obj.username
    return f"{kind[:1].upper()}{kind[1:]} \"{text}\""


def _show(field, value) -> str:
    if value is None or value == "":
        return "empty"
    if isinstance(field, models.BooleanField):
        return "Yes" if value else "No"
    if field.is_relation:
        row = field.related_model._base_manager.filter(pk=value).first()
        return str(row) if row else str(value)
    if field.choices:
        return str(dict(field.flatchoices).get(value, value))
    if isinstance(field, models.DecimalField):
        return f"{value:f}".rstrip("0").rstrip(".") if "." in f"{value:f}" else f"{value:f}"
    return str(value)[:200]


@receiver(pre_save)
def remember(sender, instance, raw=False, update_fields=None, **kwargs):
    instance.__dict__.pop("_activity", None)
    if raw or not _tracked(sender) or current_user() is None:
        return
    skip = SKIP | SKIP_IN.get(sender._meta.label, set())
    fields = [f for f in sender._meta.concrete_fields
              if f.name not in skip and (update_fields is None or f.name in update_fields or f.attname in update_fields)]
    if not fields:
        return
    old = sender._base_manager.filter(pk=instance.pk).values(*(f.attname for f in fields)).first() if instance.pk else None
    instance._activity = (fields, old)


@receiver(post_save)
def saved(sender, instance, created=False, **kwargs):
    fields, old = instance.__dict__.pop("_activity", (None, None))
    if fields is None:
        return
    if created or old is None:
        return record(f"{_name(instance)} added", _area(sender))
    changes = []
    for f in fields:
        # to_python: the form may have left "18" where the database gives Decimal("18.00")
        before, after = old[f.attname], getattr(instance, f.attname)
        try:
            after = f.to_python(after) if not f.is_relation else after
        except Exception:  # noqa: BLE001 - a value that cannot be compared is logged as it is
            pass
        if isinstance(f, models.FileField):
            before, after = str(before or ""), str(after or "")
        if before == after:
            continue
        label = str(f.verbose_name)
        if f.name == "password":
            changes.append({"field": label, "old": "", "new": "changed"})
        else:
            changes.append({"field": label[:1].upper() + label[1:], "old": _show(f, before), "new": _show(f, after)})
    if not changes:
        return
    names = [c["field"][:1].lower() + c["field"][1:] if c["field"][1:2].islower() else c["field"] for c in changes]
    more = f" and {len(names) - 4} more" if len(names) > 4 else ""
    record(f"{_name(instance)} changed: {', '.join(names[:4])}{more}", _area(sender), changes)


@receiver(post_delete)
def deleted(sender, instance, **kwargs):
    if _tracked(sender):
        record(f"{_name(instance)} deleted", _area(sender))


@receiver(m2m_changed)
def links_changed(sender, instance, action, reverse, model, pk_set, **kwargs):
    if reverse or not isinstance(instance, models.Model) or not _tracked(type(instance)) or current_user() is None:
        return
    if action not in ("post_add", "post_remove", "pre_clear"):
        return
    field = next((f for f in instance._meta.many_to_many if f.remote_field.through is sender), None)
    if field is None:
        return
    rows = getattr(instance, field.name).all() if action == "pre_clear" else model._base_manager.filter(pk__in=pk_set)
    names = ", ".join(str(x) for x in rows[:20])
    if names:
        added = action == "post_add"
        record(f"{_name(instance)}: {field.verbose_name} {'given' if added else 'taken away'}: {names}", _area(type(instance)),
               [{"field": str(field.verbose_name), "old": "" if added else names, "new": names if added else ""}])


@receiver(user_logged_in)
def signed_in(sender, request, user, **kwargs):
    record("Signed in to Django admin", SIGN_IN, user=user)
