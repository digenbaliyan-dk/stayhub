"""
Billing in Django admin: read-only, for looking things up.

Charges, payments and invoices are made on the dashboard, where GST, numbering and
the access rules are applied. An issued invoice is never edited.
"""

from django.contrib import admin

from apps.bookings.admin import ReadOnlyAdmin

from .models import FolioCharge, GatewayOrder, Invoice, InvoiceLine


class InvoiceLineInline(admin.TabularInline):
    model = InvoiceLine
    extra = 0
    can_delete = False
    readonly_fields = ("date", "description", "sac", "quantity", "rate", "taxable_amount", "cgst_percent",
                       "cgst_amount", "sgst_percent", "sgst_amount", "total")

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(Invoice)
class InvoiceAdmin(ReadOnlyAdmin):
    readonly_fields = ()
    list_display = ("number", "doc_type", "date", "property", "buyer_name", "total_amount", "status")
    list_filter = ("doc_type", "status", "bill_to", "property__cluster")
    search_fields = ("number", "buyer_name", "guest_name", "booking__booking_no", "buyer_gstin")
    date_hierarchy = "date"
    inlines = [InvoiceLineInline]


@admin.register(FolioCharge)
class FolioChargeAdmin(ReadOnlyAdmin):
    readonly_fields = ()
    list_display = ("booking", "date", "charge_head", "description", "amount", "total", "is_void")
    list_filter = ("charge_head", "source", "is_void")
    search_fields = ("booking__booking_no", "description")


@admin.register(GatewayOrder)
class GatewayOrderAdmin(ReadOnlyAdmin):
    readonly_fields = ()
    list_display = ("order_ref", "booking", "gateway", "amount", "status", "created_at")
    list_filter = ("status", "gateway")
