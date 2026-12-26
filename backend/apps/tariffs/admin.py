"""Django admin screens for this category. Every model gets a sensible default screen."""

from django.contrib import admin

from apps.bookings.admin import ReadOnlyAdmin
from apps.core.admin import register_remaining

from .models import RateChange, RateLog


class RateHistoryAdmin(ReadOnlyAdmin):
    """Rate changes are made on the dashboard, where limits are checked; read-only here."""

    readonly_fields = ()
    list_display = ("__str__", "org_unit")


admin.site.register([RateChange, RateLog], RateHistoryAdmin)
register_remaining("tariffs")
