"""
3. Users, roles and approvals.

Only the Super admin creates users. Each user has one role (which fixes their
level and what each module allows) and one org unit (which fixes which part
of the state's guest houses they see). The Super admin also decides who gets
govt rates and who may approve which requests.
"""

from django.contrib.auth.models import AbstractUser, UserManager
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone

from apps.core.models import ActiveModel, Level, MasterModel


class Access(models.TextChoices):
    FULL = "FULL", "Full"
    VIEW = "VIEW", "View only"
    NONE = "NONE", "No access"


def check_right(module_code: str, access: str) -> None:
    """Users and settings stay with the Super admin: with these rights somebody could raise their own."""
    if module_code == "SUPERADMIN" and access != Access.NONE:
        raise ValidationError("Only the Super admin role may open Super admin.")
    if module_code == "USERS" and access == Access.FULL:
        raise ValidationError("Only the Super admin role may change users and rights.")


class Module(MasterModel):
    """A screen group of the application. Seeded by developers."""

    icon = models.CharField(max_length=40, blank=True, help_text="Icon name used by the dashboard menu.")
    route = models.CharField(max_length=80, blank=True, help_text="Dashboard path, e.g. /bookings")
    display_order = models.PositiveSmallIntegerField(default=0)

    MODULE = "USERS"

    class Meta(MasterModel.Meta):
        ordering = ["display_order", "name"]


class Role(MasterModel):
    level = models.PositiveSmallIntegerField(choices=Level.choices)
    description = models.TextField(blank=True)

    MODULE = "USERS"

    class Meta(MasterModel.Meta):
        ordering = ["level", "name"]

    def __str__(self):
        return f"{self.name} (L{self.level})"


class RolePermission(ActiveModel):
    role = models.ForeignKey(Role, on_delete=models.CASCADE, related_name="permissions")
    module = models.ForeignKey(Module, on_delete=models.CASCADE, related_name="+")
    access = models.CharField(max_length=4, choices=Access.choices, default=Access.NONE)

    MODULE = "USERS"

    class Meta:
        unique_together = [("role", "module")]
        ordering = ["role__level", "module__display_order"]

    def clean(self):
        if self.role_id and self.module_id and self.role.code != "SA":
            check_right(self.module.code, self.access)

    def __str__(self):
        return f"{self.role.name}, {self.module.name}: {self.get_access_display()}"


class ApprovalType(MasterModel):
    """refund, discount, rate change, credit over limit, blocked guest, govt allotment, room out of order"""

    MODULE = "USERS"


class StayHubUserManager(UserManager):
    def create_superuser(self, username, email=None, password=None, **extra):
        user = super().create_superuser(username, email, password, **extra)
        sa = Role.objects.filter(code="SA").first()
        if sa:
            user.role = sa
            user.save(update_fields=["role"])
        return user


class User(AbstractUser):
    """A StayHub login. Created only by the Super admin."""

    mobile = models.CharField(max_length=15, blank=True)
    employee_id = models.CharField(max_length=30, blank=True)
    role = models.ForeignKey(Role, null=True, blank=True, on_delete=models.PROTECT, related_name="users")
    org_unit = models.ForeignKey(
        "org.OrgUnit", null=True, blank=True, on_delete=models.PROTECT, related_name="users",
        help_text="The part of the organisation this user works in. They see this unit and everything below it.",
    )
    department = models.ForeignKey("org.Department", null=True, blank=True, on_delete=models.SET_NULL)
    language = models.CharField(max_length=10, default="en")
    mfa_enabled = models.BooleanField("MFA on", default=False)
    govt_rate_eligible = models.BooleanField(
        default=False, help_text="Set by the Super admin: this user may book at govt rates."
    )
    approval_rights = models.ManyToManyField(
        ApprovalType, blank=True, related_name="approvers",
        help_text="Set by the Super admin: request types this user may approve.",
    )

    # Sign-in security, see security.py. Kept by StayHub, not typed by anyone.
    password_changed_at = models.DateTimeField(default=timezone.now, editable=False)
    must_change_password = models.BooleanField(default=False, editable=False)
    failed_logins = models.PositiveSmallIntegerField(default=0, editable=False)
    locked_until = models.DateTimeField(null=True, blank=True, editable=False)

    objects = StayHubUserManager()

    EDIT_LEVEL = Level.STATE_HQ
    MODULE = "USERS"
    SCOPE_PATH = "org_unit__path"

    class Meta:
        ordering = ["first_name", "username"]

    def set_password(self, raw_password):
        super().set_password(raw_password)
        self.password_changed_at = timezone.now()

    @property
    def role_code(self):
        return self.role.code if self.role_id else None

    @property
    def level(self) -> int:
        if self.is_superuser:
            return Level.STATE_HQ
        return self.role.level if self.role_id else Level.DESK

    def clean(self):
        super().clean()
        if self.role_id and self.org_unit_id:
            expected = min(self.role.level, Level.PROPERTY)  # desk staff sit on a property unit
            if self.org_unit.level != expected:
                raise ValidationError(
                    {"org_unit": f"A {self.role.name} must be attached to a level {expected} unit."}
                )


class UserPermissionOverride(ActiveModel):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="permission_overrides")
    module = models.ForeignKey(Module, on_delete=models.CASCADE, related_name="+")
    access = models.CharField(max_length=4, choices=Access.choices)
    reason = models.CharField(max_length=200)

    MODULE = "USERS"

    def clean(self):
        if self.module_id:
            check_right(self.module.code, self.access)

    def __str__(self):
        return f"{self.user}, {self.module.name}: {self.get_access_display()}"


class ApprovalLimit(ActiveModel):
    approval_type = models.ForeignKey(ApprovalType, on_delete=models.CASCADE, related_name="limits")
    role = models.ForeignKey(Role, on_delete=models.CASCADE, related_name="approval_limits")
    max_amount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    max_percent = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    needs_second_approver = models.BooleanField(default=False)

    MODULE = "USERS"

    class Meta:
        unique_together = [("approval_type", "role")]

    def __str__(self):
        return f"{self.role.name}, {self.approval_type}"


class PasswordPolicy(ActiveModel):
    """One active row: password and session rules."""

    min_length = models.PositiveSmallIntegerField(default=8)
    expiry_days = models.PositiveSmallIntegerField(default=90)  # 0 = never
    lockout_tries = models.PositiveSmallIntegerField(default=5)  # 0 = no limit
    idle_timeout_minutes = models.PositiveSmallIntegerField(default=30)  # 0 = stay signed in
    otp_validity_minutes = models.PositiveSmallIntegerField(default=5)

    MODULE = "USERS"
    ONE_ROW = True  # changed, never added to

    class Meta:
        verbose_name = "password and session policy"
        verbose_name_plural = "password and session policy"

    def __str__(self):
        return "Password and session policy"
