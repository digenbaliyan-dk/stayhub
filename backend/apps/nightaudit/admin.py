"""Closed days in Django admin: read-only. Days are closed and reopened on the dashboard."""

from django.contrib import admin

from apps.bookings.admin import ReadOnlyAdmin

from .models import DayClose


@admin.register(DayClose)
class DayCloseAdmin(ReadOnlyAdmin):
    readonly_fields = ()
    list_display = ("property", "date", "status", "expected_cash", "counted_cash", "difference", "closed_by", "closed_at")
    list_filter = ("status", "property__cluster")
    search_fields = ("property__name",)
    date_hierarchy = "date"
