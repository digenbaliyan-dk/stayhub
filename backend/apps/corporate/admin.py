"""Requisitions in Django admin: read-only, for looking things up. They are answered on the dashboard."""

from django.contrib import admin

from apps.bookings.admin import ReadOnlyAdmin

from .models import Requisition


@admin.register(Requisition)
class RequisitionAdmin(ReadOnlyAdmin):
    readonly_fields = ()
    list_display = ("req_no", "account", "letter_no", "received_on", "property", "check_in", "status")
    list_filter = ("status", "account__type")
    search_fields = ("req_no", "letter_no", "account__name", "leader_name")
    date_hierarchy = "received_on"
