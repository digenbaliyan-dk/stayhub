"""Django admin screens for rooms and facilities."""

from django.contrib import admin

from apps.core.admin import StayHubAdmin, register_remaining

from .models import Room


@admin.register(Room)
class RoomAdmin(StayHubAdmin):
    list_display = ("room_no", "property", "category", "status", "is_active")
    list_filter = ("category", "status", "property__cluster")
    search_fields = ("room_no", "property__name")


register_remaining("rooms")
