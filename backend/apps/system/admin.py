"""Django admin screens for this category. Every model gets a sensible default screen; the log is read-only."""

from django.contrib import admin

from apps.core.admin import register_remaining
from apps.core.scoping import is_super

from .models import ActivityLog


@admin.register(ActivityLog)
class ActivityLogAdmin(admin.ModelAdmin):
    list_display = ("at", "who", "area", "text")
    list_filter = ("area",)
    search_fields = ("who", "text")

    def has_module_permission(self, request):
        return is_super(request.user)

    def has_view_permission(self, request, obj=None):
        return is_super(request.user)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


register_remaining("system_settings")
