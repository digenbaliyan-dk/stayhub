"""
7. Taxes, payment modes and finance.

Tax rates live here, never in code, so a GST change is a settings change.
The payment gateway can be one central gateway or one per property (both are
supported). Ledger mapping feeds both the Tally export and the state accounts
system export.
"""

from django.db import models

from apps.core.models import ActiveModel, Level, MasterModel
from apps.org.models import FinancialYear, Property
from apps.system.models import check_key_name


class SacCode(MasterModel):
    """``code`` is the SAC/HSN, e.g. 9963 for accommodation and food."""

    MODULE = "ACCOUNTS"

    class Meta(MasterModel.Meta):
        verbose_name = "SAC or HSN code"
        verbose_name_plural = "SAC or HSN codes"


class TaxRule(MasterModel):
    charge_type = models.CharField(max_length=20, choices=[("room", "Room"), ("food", "Food"), ("other", "Other")])
    tariff_from = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    tariff_to = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    cgst_percent = models.DecimalField("CGST %", max_digits=5, decimal_places=2)
    sgst_percent = models.DecimalField("SGST %", max_digits=5, decimal_places=2)
    igst_percent = models.DecimalField("IGST %", max_digits=5, decimal_places=2)
    itc_allowed = models.BooleanField("ITC allowed", default=False)

    MODULE = "ACCOUNTS"

    class Meta(MasterModel.Meta):
        verbose_name = "tax rule (GST slab)"
        verbose_name_plural = "tax rules (GST slabs)"


class ChargeHead(MasterModel):
    sac = models.ForeignKey(SacCode, on_delete=models.PROTECT)
    tax_rule = models.ForeignKey(TaxRule, null=True, blank=True, on_delete=models.PROTECT)
    revenue_ledger = models.CharField(max_length=120, blank=True)

    EDIT_LEVEL = Level.HEAD_OFFICE
    MODULE = "ACCOUNTS"


class InvoiceSeries(ActiveModel):
    DOC_TYPES = [("INV", "Tax invoice"), ("RCP", "Receipt"), ("CRN", "Credit note"), ("RFV", "Refund voucher"),
                 ("RST", "Restaurant bill")]

    property = models.ForeignKey(Property, on_delete=models.PROTECT, related_name="invoice_series")
    financial_year = models.ForeignKey(FinancialYear, on_delete=models.PROTECT)
    document_type = models.CharField(max_length=3, choices=DOC_TYPES)
    prefix = models.CharField(max_length=20)
    next_number = models.PositiveIntegerField(default=1)

    EDIT_LEVEL = Level.HEAD_OFFICE
    MODULE = "ACCOUNTS"
    SCOPE_PATH = "property__org_unit__path"

    class Meta:
        unique_together = [("property", "financial_year", "document_type")]
        verbose_name_plural = "invoice series"

    def __str__(self):
        return f"{self.prefix} ({self.property.short_name}, {self.financial_year.code})"


class PaymentMode(MasterModel):
    needs_reference = models.BooleanField(default=False)
    settles_same_day = models.BooleanField(default=True)

    EDIT_LEVEL = Level.HEAD_OFFICE
    MODULE = "ACCOUNTS"


class RefundMode(MasterModel):
    max_cash_amount = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)

    EDIT_LEVEL = Level.HEAD_OFFICE
    MODULE = "ACCOUNTS"


class BankAccount(ActiveModel):
    property = models.ForeignKey(Property, null=True, blank=True, on_delete=models.PROTECT,
                                 help_text="Leave empty for a head office account.")
    bank_name = models.CharField(max_length=120)
    account_no_masked = models.CharField("Account no (masked)", max_length=30)
    ifsc = models.CharField("IFSC", max_length=11)
    payment_modes = models.ManyToManyField(PaymentMode, blank=True)

    EDIT_LEVEL = Level.HEAD_OFFICE
    MODULE = "ACCOUNTS"

    def __str__(self):
        return f"{self.bank_name} {self.account_no_masked}"


class PaymentGateway(MasterModel):
    MODES = [("central", "One central gateway"), ("property", "Per property")]

    provider = models.CharField(max_length=30, choices=[("razorpay", "Razorpay"), ("payu", "PayU"),
                                                        ("sbiepay", "SBI ePay"), ("other", "Other")])
    mode = models.CharField(max_length=10, choices=MODES, default="central")
    merchant_id = models.CharField(max_length=80, blank=True)
    key_reference = models.CharField(max_length=120, blank=True,
                                     help_text="Name of the secret in the vault. Never store the key itself here.")
    properties = models.ManyToManyField(Property, blank=True, help_text="For per-property mode.")
    settlement_account = models.ForeignKey(BankAccount, null=True, blank=True, on_delete=models.PROTECT)

    MODULE = "SUPERADMIN"

    def clean(self):
        check_key_name(self.key_reference)


class LedgerMapping(ActiveModel):
    """
    Which ledger an amount goes to. A row is for one charge head (income), one payment mode (cash,
    bank...) or one fixed purpose (GST, guests' advances, deposits...).
    """

    class Purpose(models.TextChoices):
        CGST = "CGST", "CGST collected"
        SGST = "SGST", "SGST collected"
        GUESTS = "GUESTS", "Guests (advances and unpaid bills)"
        DEPARTMENTS = "DEPARTMENTS", "Departments and companies (each has its own ledger)"
        DEPOSITS = "DEPOSITS", "Security deposits held"
        RESTAURANT = "RESTAURANT", "Restaurant bills"
        OTHER = "OTHER", "Income with no charge head"

    # Ledger and Tally group used until head office changes them.
    DEFAULTS = {
        "CGST": ("Output CGST", "Duties & Taxes"),
        "SGST": ("Output SGST", "Duties & Taxes"),
        "GUESTS": ("Guest Accounts", "Sundry Debtors"),
        "DEPARTMENTS": ("Name of the department", "Sundry Debtors"),
        "DEPOSITS": ("Guest Security Deposits", "Current Liabilities"),
        "RESTAURANT": ("Restaurant Income", "Sales Accounts"),
        "OTHER": ("Other Guest House Income", "Sales Accounts"),
    }
    # Tally's built-in groups a ledger here can belong to.
    GROUPS = ["Sales Accounts", "Direct Incomes", "Indirect Incomes", "Duties & Taxes", "Sundry Debtors",
              "Current Liabilities", "Current Assets", "Cash-in-Hand", "Bank Accounts"]

    purpose = models.CharField(max_length=12, choices=Purpose.choices, blank=True)
    charge_head = models.ForeignKey(ChargeHead, null=True, blank=True, on_delete=models.CASCADE)
    payment_mode = models.ForeignKey(PaymentMode, null=True, blank=True, on_delete=models.CASCADE)
    tally_ledger = models.CharField("Tally ledger name", max_length=120)
    tally_group = models.CharField("Tally group", max_length=60, blank=True,
                                   choices=[(g, g) for g in GROUPS])
    per_property = models.BooleanField("One ledger per guest house", default=False,
                                       help_text="Adds the guest house to the name, e.g. Cash Account - Sukhatal.")
    state_head_code = models.CharField("State accounts head code", max_length=40, blank=True)

    EDIT_LEVEL = Level.HEAD_OFFICE
    MODULE = "ACCOUNTS"

    class Meta:
        constraints = [models.UniqueConstraint(fields=["purpose"], condition=~models.Q(purpose=""),
                                               name="one_ledger_per_purpose")]

    def __str__(self):
        what = self.get_purpose_display() if self.purpose else self.charge_head or self.payment_mode
        return f"{what} -> {self.tally_ledger}"
