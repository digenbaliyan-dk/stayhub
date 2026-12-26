"""
Sign-in rules, set by the Super admin (Super admin, Settings, "Passwords and sign-in").

* Too many wrong passwords lock the login for LOCK_MINUTES. The Super admin can unlock it earlier.
* A password given by the Super admin, or one that is too old, must be changed before anything else works.
* The dashboard signs a user out after some minutes without use (the page does that itself).
"""

from __future__ import annotations

from datetime import timedelta

from django.contrib.auth.backends import ModelBackend
from django.contrib.auth.signals import user_login_failed
from django.core.exceptions import ValidationError
from django.db.models import F
from django.dispatch import receiver
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied
from rest_framework_simplejwt.authentication import JWTAuthentication

from .models import PasswordPolicy, User

LOCK_MINUTES = 15
SHORTEST = 8  # the policy can ask for more, never for less
# What a user who must change the password can still use.
OPEN_PATHS = ("/api/auth/me/", "/api/auth/change-password/")


def policy() -> PasswordPolicy:
    return PasswordPolicy.objects.filter(is_active=True).first() or PasswordPolicy()


def is_locked(user) -> bool:
    return bool(user.locked_until and user.locked_until > timezone.now())


def password_due(user, rules: PasswordPolicy | None = None) -> str:
    """Why this user has to choose a new password now: "first", "old" or ""."""
    if user.must_change_password:
        return "first"
    days = (rules or policy()).expiry_days
    return "old" if days and user.password_changed_at < timezone.now() - timedelta(days=days) else ""


def new_password(user, raw: str, by_admin: bool) -> None:
    """Set and save a password; the login is unlocked by it."""
    user.set_password(raw)
    user.must_change_password = by_admin
    user.failed_logins, user.locked_until = 0, None
    user.save(update_fields=["password", "password_changed_at", "must_change_password", "failed_logins", "locked_until"])


class PolicyLengthValidator:
    """The shortest password the Super admin allows."""

    def validate(self, password, user=None):
        need = max(SHORTEST, policy().min_length)
        if len(password) < need:
            raise ValidationError(f"The password needs at least {need} characters.", code="password_too_short")

    def get_help_text(self):
        return f"At least {max(SHORTEST, policy().min_length)} characters."


class LockingBackend(ModelBackend):
    """The normal username and password check, for the dashboard and Django admin, with the lock."""

    def user_can_authenticate(self, user):
        return super().user_can_authenticate(user) and not is_locked(user)

    def authenticate(self, request, username=None, password=None, **kwargs):
        user = super().authenticate(request, username=username, password=password, **kwargs)
        if user is not None and (user.failed_logins or user.locked_until):
            User.objects.filter(pk=user.pk).update(failed_logins=0, locked_until=None)
        return user


@receiver(user_login_failed)
def count_wrong_password(sender, credentials, **kwargs):
    from apps.system.activity import SIGN_IN, record

    user = User.objects.filter(username=credentials.get("username") or "", is_active=True).first()
    if user is None or is_locked(user):
        return
    User.objects.filter(pk=user.pk).update(failed_logins=F("failed_logins") + 1)
    tries = User.objects.values_list("failed_logins", flat=True).get(pk=user.pk)
    allowed = policy().lockout_tries
    if allowed and tries >= allowed:
        User.objects.filter(pk=user.pk).update(failed_logins=0,
                                               locked_until=timezone.now() + timedelta(minutes=LOCK_MINUTES))
        record(f"Login locked for {LOCK_MINUTES} minutes after {tries} wrong passwords", SIGN_IN, user=user)


class StayHubAuthentication(JWTAuthentication):
    def authenticate(self, request):
        found = super().authenticate(request)
        if found and request.path not in OPEN_PATHS and password_due(found[0]):
            raise PermissionDenied("Choose a new password first.")
        return found
