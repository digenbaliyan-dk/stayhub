"""
Restaurant: menu, tables, orders, kitchen tickets (KOT) and bills.

Life of an order::

    OPEN --(items go to the kitchen, one KOT per round)--> closed in one of three ways:
        PAID  a numbered GST bill (RST/SUKHAT/00001) paid on the spot: table and takeaway guests
        ROOM  one Food charge on the folio of a guest in house; it is on their invoice at check-out
        PLAN  covered by the meal plan the guest already pays for: recorded, nothing more to pay
    or CANCELLED before it is billed.

The menu has a standard part (``MenuItem.property`` empty, kept by head office) that every guest
house offers, and items a guest house adds for itself. ``MenuItemHere`` holds what one guest house
changes on an item: its own price, not offered, or sold out today.

Names, prices and GST are copied onto the order and the bill, so later menu changes never alter them.
"""

from __future__ import annotations

import builtins
from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q

from apps.core.models import ActiveModel, AuditModel, Level, MasterModel

SCOPE = "property__org_unit__path"


def _user(**kw):
    return models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                             related_name="+", **kw)


# Menu and tables -------------------------------------------------------------------------------

class MenuCategory(MasterModel):
    """Breakfast, Main course, Beverages..."""

    display_order = models.PositiveSmallIntegerField(default=0)

    EDIT_LEVEL = Level.HEAD_OFFICE
    MODULE = "RESTAURANT"

    class Meta:
        ordering = ["display_order", "name"]
        verbose_name_plural = "menu categories"


class MenuItem(ActiveModel):
    property = models.ForeignKey("org.Property", null=True, blank=True, on_delete=models.PROTECT,
                                 related_name="menu_items",
                                 help_text="Empty = standard menu, offered by every guest house.")
    category = models.ForeignKey(MenuCategory, on_delete=models.PROTECT, related_name="items")
    name = models.CharField(max_length=120)
    name_hi = models.CharField("Name (Hindi)", max_length=120, blank=True)
    price = models.DecimalField(max_digits=8, decimal_places=2, help_text="Before GST",
                                validators=[MinValueValidator(Decimal("0.01"))])
    is_veg = models.BooleanField("Vegetarian", default=True)
    display_order = models.PositiveSmallIntegerField(default=0)

    EDIT_LEVEL = Level.PROPERTY  # standard items: head office only, see services.can_edit_item
    MODULE = "RESTAURANT"

    class Meta:
        ordering = ["category__display_order", "display_order", "name"]
        constraints = [
            models.UniqueConstraint(fields=["name"], condition=Q(property=None), name="standard_menu_name_once"),
            models.UniqueConstraint(fields=["property", "name"], name="property_menu_name_once"),
        ]

    def __str__(self):
        return self.name


class MenuItemHere(AuditModel):
    """What one guest house changes on a menu item."""

    property = models.ForeignKey("org.Property", on_delete=models.CASCADE, related_name="+")
    item = models.ForeignKey(MenuItem, on_delete=models.CASCADE, related_name="here")
    price = models.DecimalField(max_digits=8, decimal_places=2, null=True, blank=True,
                                validators=[MinValueValidator(Decimal("0.01"))],
                                help_text="Empty = the item's own price")
    offered = models.BooleanField(default=True)
    sold_out_on = models.DateField(null=True, blank=True, help_text="Sold out on this day; back the next day.")

    SCOPE_PATH = SCOPE
    MODULE = "RESTAURANT"

    class Meta:
        constraints = [models.UniqueConstraint(fields=["property", "item"], name="one_menu_change_per_property")]
        verbose_name = "guest house menu change"

    def __str__(self):
        return f"{self.item} at {self.property.short_name}"


class DiningTable(ActiveModel):
    property = models.ForeignKey("org.Property", on_delete=models.PROTECT, related_name="dining_tables")
    name = models.CharField("Table number or name", max_length=20)
    seats = models.PositiveSmallIntegerField(default=4)
    display_order = models.PositiveSmallIntegerField(default=0)

    EDIT_LEVEL = Level.PROPERTY
    SCOPE_PATH = SCOPE
    MODULE = "RESTAURANT"

    class Meta:
        ordering = ["display_order", "id"]
        constraints = [models.UniqueConstraint(fields=["property", "name"], name="table_name_once_per_property")]

    def __str__(self):
        return f"{self.property.short_name} table {self.name}"


# Orders and the kitchen ------------------------------------------------------------------------

class Order(AuditModel):
    class Kind(models.TextChoices):
        TABLE = "TABLE", "Table"
        ROOM = "ROOM", "Room service"
        TAKEAWAY = "TAKEAWAY", "Takeaway"

    class Status(models.TextChoices):
        OPEN = "OPEN", "Open"
        CLOSED = "CLOSED", "Closed"
        CANCELLED = "CANCELLED", "Cancelled"

    class Settled(models.TextChoices):
        PAID = "PAID", "Bill paid"
        ROOM = "ROOM", "On the room bill"
        PLAN = "PLAN", "Covered by meal plan"

    order_no = models.CharField(max_length=20, unique=True, null=True, blank=True)
    property = models.ForeignKey("org.Property", on_delete=models.PROTECT, related_name="food_orders")
    date = models.DateField(db_index=True)
    kind = models.CharField(max_length=8, choices=Kind.choices)
    table = models.ForeignKey(DiningTable, null=True, blank=True, on_delete=models.PROTECT, related_name="orders")
    booking = models.ForeignKey("bookings.Booking", null=True, blank=True, on_delete=models.PROTECT,
                                related_name="food_orders", help_text="The guest in house, if any.")
    room = models.ForeignKey("rooms.Room", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    customer_name = models.CharField(max_length=120, blank=True)
    note = models.CharField(max_length=200, blank=True)
    status = models.CharField(max_length=9, choices=Status.choices, default=Status.OPEN, db_index=True)
    settled_as = models.CharField(max_length=4, choices=Settled.choices, blank=True)
    folio_charge = models.OneToOneField("billing.FolioCharge", null=True, blank=True, on_delete=models.PROTECT,
                                        related_name="food_order")
    closed_at = models.DateTimeField(null=True, blank=True)
    closed_by = _user()
    cancel_reason = models.CharField(max_length=200, blank=True)

    EDIT_LEVEL = Level.DESK
    SCOPE_PATH = SCOPE
    MODULE = "RESTAURANT"

    class Meta:
        ordering = ["-date", "-id"]
        constraints = [models.UniqueConstraint(fields=["table"], condition=Q(status="OPEN"),
                                               name="one_open_order_per_table")]

    def __str__(self):
        return self.order_no or f"Order {self.pk}"

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        if not self.order_no:
            self.order_no = f"FO{self.date:%y}{self.pk:06d}"
            super().save(update_fields=["order_no"])

    @builtins.property  # plain @property would mean the 'property' field above
    def place(self) -> str:
        if self.kind == self.Kind.TABLE:
            return f"Table {self.table.name}" if self.table_id else "Table"
        if self.kind == self.Kind.ROOM:
            return f"Room {self.room.room_no}" if self.room_id else "Room service"
        return "Takeaway"


class KitchenTicket(models.Model):
    """KOT: one round of items sent to the kitchen. Numbered from 1 each day at each guest house."""

    class Status(models.TextChoices):
        NEW = "NEW", "New"
        COOKING = "COOKING", "Cooking"
        READY = "READY", "Ready"
        SERVED = "SERVED", "Served"
        CANCELLED = "CANCELLED", "Cancelled"

    ACTIVE = (Status.NEW, Status.COOKING, Status.READY)

    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="kots")
    property = models.ForeignKey("org.Property", on_delete=models.PROTECT, related_name="+")
    date = models.DateField()
    number = models.PositiveIntegerField()
    status = models.CharField(max_length=9, choices=Status.choices, default=Status.NEW, db_index=True)
    sent_by = _user()
    created_at = models.DateTimeField(auto_now_add=True)
    ready_at = models.DateTimeField(null=True, blank=True)
    served_at = models.DateTimeField(null=True, blank=True)

    SCOPE_PATH = SCOPE
    MODULE = "RESTAURANT"

    class Meta:
        ordering = ["date", "number"]
        constraints = [models.UniqueConstraint(fields=["property", "date", "number"], name="kot_number_once_per_day")]
        verbose_name = "kitchen ticket (KOT)"
        verbose_name_plural = "kitchen tickets (KOT)"

    def __str__(self):
        return f"KOT {self.number} of {self.date:%d %b}"


class OrderItem(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="items")
    kot = models.ForeignKey(KitchenTicket, on_delete=models.CASCADE, related_name="items")
    item = models.ForeignKey(MenuItem, on_delete=models.PROTECT, related_name="+")
    name = models.CharField(max_length=120)
    price = models.DecimalField(max_digits=8, decimal_places=2)
    quantity = models.PositiveSmallIntegerField()
    note = models.CharField(max_length=120, blank=True, help_text="For the kitchen, e.g. less spicy")
    is_void = models.BooleanField(default=False)
    void_reason = models.CharField(max_length=200, blank=True)
    voided_by = _user()

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return f"{self.quantity} x {self.name}"

    @property
    def amount(self) -> Decimal:
        return self.price * self.quantity


# Bills -----------------------------------------------------------------------------------------

class RestaurantBill(models.Model):
    """
    The GST bill of a guest who pays at the restaurant. Never edited once made: a wrong bill is
    cancelled, which gives it a credit note number and records the money paid back.
    """

    class Status(models.TextChoices):
        ISSUED = "ISSUED", "Paid"
        CANCELLED = "CANCELLED", "Cancelled"

    order = models.OneToOneField(Order, on_delete=models.PROTECT, related_name="bill")
    property = models.ForeignKey("org.Property", on_delete=models.PROTECT, related_name="restaurant_bills")
    number = models.CharField(max_length=20)
    financial_year = models.ForeignKey("org.FinancialYear", on_delete=models.PROTECT, related_name="+")
    date = models.DateField(db_index=True)
    status = models.CharField(max_length=9, choices=Status.choices, default=Status.ISSUED, db_index=True)

    seller_name = models.CharField(max_length=200)
    seller_address = models.TextField(blank=True)
    seller_gstin = models.CharField("Seller GSTIN", max_length=15, blank=True)
    buyer_name = models.CharField(max_length=150, blank=True)
    buyer_gstin = models.CharField("Buyer GSTIN", max_length=15, blank=True)

    sac = models.CharField("SAC", max_length=10, blank=True)
    taxable_amount = models.DecimalField(max_digits=12, decimal_places=2)
    cgst_percent = models.DecimalField("CGST %", max_digits=5, decimal_places=2)
    sgst_percent = models.DecimalField("SGST %", max_digits=5, decimal_places=2)
    cgst_amount = models.DecimalField(max_digits=12, decimal_places=2)
    sgst_amount = models.DecimalField(max_digits=12, decimal_places=2)
    total_amount = models.DecimalField(max_digits=12, decimal_places=2)

    credit_note_no = models.CharField(max_length=20, blank=True)
    credit_note_date = models.DateField(null=True, blank=True)
    cancel_reason = models.CharField(max_length=200, blank=True)
    cancelled_by = _user()
    created_by = _user()
    created_at = models.DateTimeField(auto_now_add=True)

    SCOPE_PATH = SCOPE
    MODULE = "RESTAURANT"

    class Meta:
        ordering = ["-date", "-id"]
        constraints = [models.UniqueConstraint(fields=["financial_year", "number"],
                                               name="restaurant_bill_number_once_per_fy")]

    def __str__(self):
        return self.number


class RestaurantPayment(models.Model):
    """Money taken for a restaurant bill, or paid back when it is cancelled. In the daily cash report."""

    KINDS = [("PAYMENT", "Restaurant bill"), ("REFUND", "Restaurant refund")]

    bill = models.ForeignKey(RestaurantBill, on_delete=models.PROTECT, related_name="payments")
    kind = models.CharField(max_length=7, choices=KINDS, default="PAYMENT")
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    mode = models.ForeignKey("finance.PaymentMode", on_delete=models.PROTECT, related_name="+")
    reference = models.CharField(max_length=80, blank=True)
    business_date = models.DateField(db_index=True)
    bank_account = models.ForeignKey("finance.BankAccount", null=True, blank=True, on_delete=models.PROTECT,
                                     related_name="+")
    received_by = _user()
    created_at = models.DateTimeField(auto_now_add=True)

    SCOPE_PATH = "bill__property__org_unit__path"
    MODULE = "RESTAURANT"

    class Meta:
        ordering = ["created_at", "id"]

    def __str__(self):
        return f"{self.get_kind_display()} {self.amount} for {self.bill}"

    @property
    def signed_amount(self) -> Decimal:
        return self.amount if self.kind == "PAYMENT" else -self.amount
