"""
Front desk billing: the guest folio, GST tax invoices and online payment orders.

The folio is the running bill of a stay. At check-in StayHub posts one room charge per
night (plus extra adults and meals from the booking); the desk adds food, laundry, taxi
and other charges as they happen. Each charge carries its own GST, worked out from the
Charge head and Tax rule masters, so a GST change is a master change, not a code change.

At check-out the folio becomes a numbered tax invoice, billed to the guest or to the
department / company account on the booking. An issued invoice is never edited: Accounts
cancels it with a credit note and the desk issues a new one.

Payments, deposits and refunds are ``bookings.Payment`` rows (each with a receipt or
voucher number). Online payments start as a ``GatewayOrder``.
"""

from __future__ import annotations

from decimal import Decimal

from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.core.models import Level


class FolioCharge(models.Model):
    class Source(models.TextChoices):
        STAY = "STAY", "Room night (posted by StayHub)"
        DESK = "DESK", "Added at the desk"
        RESTAURANT = "REST", "Restaurant order"

    booking = models.ForeignKey("bookings.Booking", on_delete=models.PROTECT, related_name="charges")
    date = models.DateField()
    charge_head = models.ForeignKey("finance.ChargeHead", on_delete=models.PROTECT)
    description = models.CharField(max_length=200)
    sac = models.CharField("SAC", max_length=10, blank=True)
    quantity = models.DecimalField(max_digits=8, decimal_places=2, default=1)
    rate = models.DecimalField(max_digits=10, decimal_places=2)
    amount = models.DecimalField(max_digits=12, decimal_places=2, help_text="Taxable value (quantity x rate)")
    cgst_percent = models.DecimalField("CGST %", max_digits=5, decimal_places=2, default=0)
    sgst_percent = models.DecimalField("SGST %", max_digits=5, decimal_places=2, default=0)
    cgst_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    sgst_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    total = models.DecimalField(max_digits=12, decimal_places=2)
    source = models.CharField(max_length=4, choices=Source.choices, default=Source.DESK)
    invoice = models.ForeignKey("Invoice", null=True, blank=True, on_delete=models.SET_NULL, related_name="charges")
    is_void = models.BooleanField(default=False)
    void_reason = models.CharField(max_length=200, blank=True)
    voided_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                  related_name="+")
    voided_at = models.DateTimeField(null=True, blank=True)
    posted_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                  related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    EDIT_LEVEL = Level.DESK
    SCOPE_PATH = "booking__property__org_unit__path"
    MODULE = "FRONTDESK"

    class Meta:
        ordering = ["date", "id"]
        verbose_name = "folio charge"

    def __str__(self):
        return f"{self.booking} {self.description} {self.total}"

    @property
    def tax_amount(self) -> Decimal:
        return self.cgst_amount + self.sgst_amount


class Invoice(models.Model):
    """A GST tax invoice (INV) or the credit note (CRN) that cancels one."""

    class Status(models.TextChoices):
        ISSUED = "ISSUED", "Issued"
        CANCELLED = "CANCELLED", "Cancelled"

    DOC_TYPES = [("INV", "Tax invoice"), ("CRN", "Credit note")]

    property = models.ForeignKey("org.Property", on_delete=models.PROTECT, related_name="invoices")
    booking = models.ForeignKey("bookings.Booking", on_delete=models.PROTECT, related_name="invoices")
    doc_type = models.CharField(max_length=3, choices=DOC_TYPES, default="INV")
    number = models.CharField(max_length=20, help_text="At most 16 characters, unique in the financial year (GST rule 46).")
    financial_year = models.ForeignKey("org.FinancialYear", on_delete=models.PROTECT)
    date = models.DateField(help_text="The calendar date printed on it.")
    business_date = models.DateField(default=timezone.localdate, db_index=True,
                                     help_text="The day this counts in the cash report and night audit.")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.ISSUED, db_index=True)
    cancels = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="credit_notes",
                                help_text="For a credit note: the invoice it cancels.")
    cancel_reason = models.CharField(max_length=200, blank=True)

    # Who bills whom, frozen at issue so a later master change does not alter an issued invoice.
    seller_name = models.CharField(max_length=200)
    seller_address = models.TextField(blank=True)
    seller_gstin = models.CharField("Seller GSTIN", max_length=15, blank=True)
    place_of_supply = models.CharField(max_length=80, blank=True)
    place_of_supply_code = models.CharField(max_length=2, blank=True)
    bill_to = models.CharField(max_length=7, choices=[("guest", "Guest"), ("account", "Department / company")],
                               default="guest")
    account = models.ForeignKey("guests.Account", null=True, blank=True, on_delete=models.PROTECT,
                                related_name="invoices")
    buyer_name = models.CharField(max_length=200)
    buyer_address = models.TextField(blank=True)
    buyer_gstin = models.CharField("Buyer GSTIN", max_length=15, blank=True)
    guest_name = models.CharField(max_length=150, blank=True)
    stay = models.CharField(max_length=120, blank=True, help_text="e.g. Rooms 101, 102 · 21 Dec to 23 Dec 2026")
    due_date = models.DateField(null=True, blank=True, help_text="For a department or company: when payment is due.")

    taxable_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    cgst_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    sgst_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    total_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)

    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    EDIT_LEVEL = Level.DESK
    SCOPE_PATH = "property__org_unit__path"
    MODULE = "FRONTDESK"

    class Meta:
        ordering = ["-date", "-id"]
        constraints = [models.UniqueConstraint(fields=["financial_year", "number"], name="invoice_number_once_per_fy")]

    def __str__(self):
        return self.number


class InvoiceLine(models.Model):
    invoice = models.ForeignKey(Invoice, on_delete=models.CASCADE, related_name="lines")
    charge_head = models.ForeignKey("finance.ChargeHead", null=True, blank=True, on_delete=models.PROTECT,
                                    related_name="+", help_text="Decides the income ledger in the accounts.")
    date = models.DateField(null=True, blank=True)
    description = models.CharField(max_length=200)
    sac = models.CharField("SAC", max_length=10, blank=True)
    quantity = models.DecimalField(max_digits=8, decimal_places=2)
    rate = models.DecimalField(max_digits=10, decimal_places=2)
    taxable_amount = models.DecimalField(max_digits=12, decimal_places=2)
    cgst_percent = models.DecimalField(max_digits=5, decimal_places=2)
    cgst_amount = models.DecimalField(max_digits=12, decimal_places=2)
    sgst_percent = models.DecimalField(max_digits=5, decimal_places=2)
    sgst_amount = models.DecimalField(max_digits=12, decimal_places=2)
    total = models.DecimalField(max_digits=12, decimal_places=2)

    class Meta:
        ordering = ["date", "id"]


class GatewayOrder(models.Model):
    """
    An online payment started through a payment gateway.

    Placeholder until a gateway (Razorpay, SBI ePay...) is connected: the order is made and the
    gateway is chosen (the guest house's own, else the central one), but the guest is not yet sent
    to a payment page. The desk marks it paid when the money shows in the gateway's dashboard; later
    the gateway's callback will do this.
    """

    class Status(models.TextChoices):
        CREATED = "CREATED", "Waiting for payment"
        PAID = "PAID", "Paid"
        FAILED = "FAILED", "Failed or abandoned"

    booking = models.ForeignKey("bookings.Booking", on_delete=models.PROTECT, related_name="gateway_orders")
    gateway = models.ForeignKey("finance.PaymentGateway", on_delete=models.PROTECT)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    kind = models.CharField(max_length=7, choices=[("PAYMENT", "Payment"), ("DEPOSIT", "Security deposit")],
                            default="PAYMENT")
    order_ref = models.CharField(max_length=40, unique=True, null=True, blank=True)
    gateway_txn = models.CharField("Gateway transaction id", max_length=80, blank=True)
    status = models.CharField(max_length=7, choices=Status.choices, default=Status.CREATED, db_index=True)
    payment = models.OneToOneField("bookings.Payment", null=True, blank=True, on_delete=models.PROTECT,
                                   related_name="gateway_order")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    SCOPE_PATH = "booking__property__org_unit__path"
    MODULE = "FRONTDESK"

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.order_ref or f"Order {self.pk}"
