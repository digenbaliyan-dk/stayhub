"""Django admin screens for the organisation hierarchy."""

from django.contrib import admin

from apps.core.admin import StayHubAdmin, register_remaining
from apps.rooms.models import PropertyRoomCategory

from .models import Cluster, OrgUnit, Property


@admin.register(OrgUnit)
class OrgUnitAdmin(StayHubAdmin):
    list_display = ("name", "code", "level", "parent", "path", "is_active")
    list_filter = ("level", "is_active")
    search_fields = ("name", "code", "path")
    readonly_fields = StayHubAdmin.readonly_fields + ("path",)


class PropertyRoomCategoryInline(admin.TabularInline):
    model = PropertyRoomCategory
    extra = 0
    fields = ("room_category", "count", "sell_online", "is_active")


@admin.register(Property)
class PropertyAdmin(StayHubAdmin):
    list_display = ("name", "cluster", "district", "phone", "open_for_booking", "is_active")
    list_filter = ("cluster", "open_for_booking", "is_active")
    search_fields = ("name", "short_name", "org_unit__code")
    inlines = [PropertyRoomCategoryInline]
    fieldsets = (
        (None, {"fields": ("org_unit", "name", "short_name", "cluster", "district")}),
        ("Contact", {"fields": ("address", "phone", "email", "latitude", "longitude", "photo", "description")}),
        ("Operations", {"fields": ("gstin", "check_in_time", "check_out_time", "open_for_booking",
                                   "seasonal_closure", "is_active")}),
        ("Audit", {"classes": ("collapse",), "fields": StayHubAdmin.readonly_fields}),
    )


@admin.register(Cluster)
class ClusterAdmin(StayHubAdmin):
    list_display = ("__str__", "manager", "govt_quota_pool", "group_by", "is_active")
    filter_horizontal = ("districts",)


register_remaining("org")
