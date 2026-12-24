"""
Users & rights in Django admin.

Only the Super admin can open the Users screen, so only the Super admin can
create users, reset passwords, give govt-rate eligibility or approval rights.
"""

from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin

from apps.core.admin import StayHubAdmin, register_remaining
from apps.core.scoping import is_super

from .models import Role, RolePermission, User, UserPermissionOverride


class OverrideInline(admin.TabularInline):
    model = UserPermissionOverride
    fk_name = "user"
    extra = 0
    fields = ("module", "access", "reason", "valid_to", "is_active")


@admin.register(User)
class UserAdmin(DjangoUserAdmin):
    list_display = ("username", "first_name", "last_name", "role", "org_unit", "mobile", "is_active")
    list_filter = ("role", "is_active", "govt_rate_eligible", "org_unit__level")
    search_fields = ("username", "first_name", "last_name", "email", "mobile", "employee_id")
    filter_horizontal = ("approval_rights",)
    inlines = [OverrideInline]
    fieldsets = (
        (None, {"fields": ("username", "password")}),
        ("Person", {"fields": ("first_name", "last_name", "email", "mobile", "employee_id", "department",
                               "language")}),
        ("Role and scope", {"fields": ("role", "org_unit")}),
        ("Rights given by the Super admin", {"fields": ("govt_rate_eligible", "approval_rights", "mfa_enabled")}),
        ("Status", {"fields": ("is_active", "is_staff", "is_superuser", "last_login", "date_joined")}),
    )
    add_fieldsets = (
        (None, {"classes": ("wide",), "fields": ("username", "password1", "password2", "first_name", "last_name",
                                                 "email", "mobile", "role", "org_unit", "is_staff")}),
    )

    def save_model(self, request, obj, form, change):
        if not change:  # a first password given by the Super admin
            obj.must_change_password = True
        super().save_model(request, obj, form, change)

    def _sa(self, request):
        return is_super(request.user)

    has_module_permission = has_view_permission = lambda self, request, obj=None: self._sa(request)
    has_add_permission = lambda self, request: self._sa(request)
    has_change_permission = lambda self, request, obj=None: self._sa(request)

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser


class RolePermissionInline(admin.TabularInline):
    model = RolePermission
    extra = 0
    fields = ("module", "access")


@admin.register(Role)
class RoleAdmin(StayHubAdmin):
    list_display = ("code", "name", "level", "is_active")
    list_filter = ("level",)
    inlines = [RolePermissionInline]


register_remaining("users")
