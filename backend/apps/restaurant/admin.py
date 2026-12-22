"""
Restaurant in Django admin. The menu and tables can be edited here by the same people as on the
dashboard; orders, kitchen tickets and bills are read-only, because their rules live in services.py.
"""

from django.contrib import admin
from django.db.models import Q

from apps.bookings.admin import ReadOnlyAdmin
from apps.core.admin import StayHubAdmin
from apps.core.scoping import is_super, scope_queryset
from apps.org.models import Property

from . import services as S
from .models import DiningTable, KitchenTicket, MenuCategory, MenuItem, Order, RestaurantBill, RestaurantPayment


@admin.register(MenuCategory)
class MenuCategoryAdmin(StayHubAdmin):
    list_display = ("code", "name", "display_order", "is_active")


@admin.register(MenuItem)
class MenuItemAdmin(StayHubAdmin):
    list_display = ("name", "category", "price", "is_veg", "property", "is_active")
    list_filter = ("category", "is_veg", "is_active")
    search_fields = ("name", "property__name")

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        if is_super(request.user):
            return qs
        return qs.filter(Q(property=None) | Q(property__in=scope_queryset(Property.objects.all(), request.user)))

    def has_change_permission(self, request, obj=None):
        if obj is not None and obj.property_id is None and not S.can_edit_standard_menu(request.user):
            return False
        return super().has_change_permission(request, obj)

    def get_form(self, request, obj=None, change=False, **kwargs):
        form = super().get_form(request, obj, change=change, **kwargs)
        # Only head office may leave "property" empty (= standard menu).
        if "property" in form.base_fields and not S.can_edit_standard_menu(request.user):
            form.base_fields["property"].required = True
        return form


@admin.register(DiningTable)
class DiningTableAdmin(StayHubAdmin):
    list_display = ("name", "property", "seats", "is_active")
    search_fields = ("name", "property__name")


@admin.register(Order)
class OrderAdmin(ReadOnlyAdmin):
    readonly_fields = ()
    list_display = ("order_no", "date", "property", "kind", "table", "room", "status", "settled_as")
    list_filter = ("status", "kind", "settled_as", "property__cluster")
    search_fields = ("order_no", "customer_name", "property__name")
    date_hierarchy = "date"


@admin.register(KitchenTicket)
class KitchenTicketAdmin(ReadOnlyAdmin):
    readonly_fields = ()
    list_display = ("date", "number", "property", "order", "status")
    list_filter = ("status", "property__cluster")


@admin.register(RestaurantBill)
class RestaurantBillAdmin(ReadOnlyAdmin):
    readonly_fields = ()
    list_display = ("number", "date", "property", "buyer_name", "taxable_amount", "total_amount", "status",
                    "credit_note_no")
    list_filter = ("status", "property__cluster")
    search_fields = ("number", "credit_note_no", "buyer_name", "buyer_gstin")
    date_hierarchy = "date"


@admin.register(RestaurantPayment)
class RestaurantPaymentAdmin(ReadOnlyAdmin):
    readonly_fields = ()
    list_display = ("business_date", "bill", "kind", "amount", "mode", "received_by")
    list_filter = ("kind", "mode")
    date_hierarchy = "business_date"
