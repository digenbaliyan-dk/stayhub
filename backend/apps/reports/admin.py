"""Files made for Tally and the state system, read-only: they are made on the Accounts screen."""

from django.contrib import admin

from apps.bookings.admin import ReadOnlyAdmin

from .models import AccountingExport


@admin.register(AccountingExport)
class AccountingExportAdmin(ReadOnlyAdmin):
    readonly_fields = ()
    list_display = ("file_name", "system", "org_unit", "date_from", "date_to", "vouchers", "total", "created_by",
                    "created_at")
    list_filter = ("system",)
