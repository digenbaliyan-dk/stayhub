"""
Housekeeping in Django admin: read-only, for looking things up.

Tasks, tickets, linen and lost property are recorded on the dashboard, where room status
changes and the access rules are applied.
"""

from django.contrib import admin

from apps.bookings.admin import ReadOnlyAdmin

from .models import HousekeepingTask, LinenLog, LostFoundItem, MaintenanceTicket, RoomStatusLog


@admin.register(HousekeepingTask)
class HousekeepingTaskAdmin(ReadOnlyAdmin):
    readonly_fields = ()
    list_display = ("date", "property", "room", "task_type", "status", "assigned_to", "rush")
    list_filter = ("status", "task_type", "property__cluster")
    search_fields = ("room__room_no", "property__name")
    date_hierarchy = "date"


@admin.register(MaintenanceTicket)
class MaintenanceTicketAdmin(ReadOnlyAdmin):
    readonly_fields = ()
    list_display = ("ticket_no", "property", "room", "reason", "priority", "blocks_room", "status", "created_at")
    list_filter = ("status", "priority", "blocks_room", "reason", "property__cluster")
    search_fields = ("ticket_no", "description", "property__name", "room__room_no")


@admin.register(LinenLog)
class LinenLogAdmin(ReadOnlyAdmin):
    readonly_fields = ()
    list_display = ("date", "property", "item", "kind", "quantity", "room")
    list_filter = ("kind", "item", "property__cluster")
    date_hierarchy = "date"


@admin.register(LostFoundItem)
class LostFoundItemAdmin(ReadOnlyAdmin):
    readonly_fields = ()
    list_display = ("ref_no", "found_on", "property", "room", "category", "description", "status")
    list_filter = ("status", "category", "property__cluster")
    search_fields = ("ref_no", "description", "returned_to")


@admin.register(RoomStatusLog)
class RoomStatusLogAdmin(ReadOnlyAdmin):
    readonly_fields = ()
    list_display = ("at", "room", "from_status", "to_status", "reason", "by")
    list_filter = ("to_status",)
    search_fields = ("room__room_no", "room__property__name", "reason")
