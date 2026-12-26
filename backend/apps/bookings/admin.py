"""
Bookings in Django admin: for looking things up only.

Bookings are made and changed on the dashboard (or the API), where availability,
prices and approvals are checked. Admin therefore shows them read-only, still
limited to the user's part of the organisation.
"""

from django.contrib import admin

from apps.core.admin import StayHubAdmin
from apps.core.scoping import is_super, scope_queryset

from .models import ApprovalRequest, Booking, BookingRoom, GovtQuota, Guest, Payment


class ReadOnlyAdmin(StayHubAdmin):
    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False


class BookingRoomInline(admin.TabularInline):
    model = BookingRoom
    extra = 0
    can_delete = False
    readonly_fields = ("room_category", "room", "rate", "net_rate")

    def has_add_permission(self, request, obj=None):
        return False


class PaymentInline(admin.TabularInline):
    model = Payment
    extra = 0
    can_delete = False
    readonly_fields = ("receipt_no", "kind", "amount", "mode", "reference", "business_date", "received_by", "created_at")

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(Booking)
class BookingAdmin(ReadOnlyAdmin):
    list_display = ("booking_no", "property", "guest", "check_in", "check_out", "status", "rate_type", "total_amount")
    list_filter = ("status", "rate_type", "source", "property__cluster")
    search_fields = ("booking_no", "guest__full_name", "guest__mobile", "ota_ref", "requisition_ref")
    date_hierarchy = "check_in"
    inlines = [BookingRoomInline, PaymentInline]


@admin.register(ApprovalRequest)
class ApprovalRequestAdmin(ReadOnlyAdmin):
    list_display = ("booking", "approval_type", "status", "requested_by", "decided_by", "requested_at")
    list_filter = ("status", "approval_type")
    readonly_fields = ()


@admin.register(Guest)
class GuestAdmin(ReadOnlyAdmin):
    """Look up only: the Guests screen checks who may block, and keeps a record. Shows guests who booked in scope."""

    list_display = ("full_name", "mobile", "city", "is_vip", "is_blocked")
    search_fields = ("full_name", "mobile", "email")
    list_filter = ("is_vip", "is_blocked")

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        if is_super(request.user):
            return qs
        return qs.filter(pk__in=scope_queryset(Booking.objects.all(), request.user).values("guest"))


@admin.register(GovtQuota)
class GovtQuotaAdmin(StayHubAdmin):
    """Only the Super admin may add or change (GovtQuota.SUPER_ONLY); others with bookings access may look."""

    list_display = ("property", "room_category", "rooms", "release_days", "valid_from", "valid_to", "is_active")
    list_filter = ("is_active", "room_category", "property__cluster")
    search_fields = ("property__name", "note")
