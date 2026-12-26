"""Django admin screens for this category. Every model gets a sensible default screen."""

from django.contrib import admin

from apps.bookings.admin import ReadOnlyAdmin
from apps.core.admin import register_remaining

from .models import ChannelListing, ChannelMessage, ChannelRule, ChannelSent, ChannelSync


class LogAdmin(ReadOnlyAdmin):
    """Made and changed on the dashboard, where the rules are checked; read-only here."""

    readonly_fields = ()
    list_display = ("__str__",)


for model in (ChannelListing, ChannelMessage, ChannelRule, ChannelSent, ChannelSync):
    admin.site.register(model, LogAdmin)
register_remaining("sales_channels")
