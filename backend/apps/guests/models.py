"""
5. Guest categories, govt entitlement and accounts.

This is what makes StayHub a government system rather than a hotel system:
who pays which rate, and who may approve it.
"""

from django.db import models

from apps.core.models import ActiveModel, Level, MasterModel


class GuestCategory(MasterModel):
    needs_id = models.BooleanField(default=True)
    needs_requisition = models.BooleanField(default=False)
    tariff_basis = models.CharField(
        max_length=10, choices=[("public", "Public rate"), ("govt", "Govt rate"), ("free", "Complimentary")],
        default="public",
    )

    MODULE = "CORPORATE"

    class Meta(MasterModel.Meta):
        verbose_name_plural = "guest categories"


class ProtocolLevel(MasterModel):
    handling_notes = models.TextField(blank=True)
    notify_roles = models.ManyToManyField("users.Role", blank=True)

    MODULE = "CORPORATE"


class GovtGrade(MasterModel):
    """Grade / pay level and what it entitles. Granted to users or accounts by the Super admin."""

    designation_examples = models.CharField(max_length=200, blank=True)
    allowed_room_categories = models.ManyToManyField("rooms.RoomCategory", blank=True)
    rate_type = models.CharField(max_length=10, choices=[("govt", "Govt rate"), ("free", "Complimentary")],
                                 default="govt")
    max_nights = models.PositiveSmallIntegerField(default=3)
    max_rooms = models.PositiveSmallIntegerField(default=1)
    approver_role = models.ForeignKey("users.Role", null=True, blank=True, on_delete=models.SET_NULL)
    advance_needed = models.BooleanField(default=False)

    MODULE = "CORPORATE"

    class Meta(MasterModel.Meta):
        verbose_name = "govt grade and entitlement"


class AccountType(MasterModel):
    MODULE = "CORPORATE"


class Account(MasterModel):
    """A govt department, company or travel agent that can be billed."""

    type = models.ForeignKey(AccountType, on_delete=models.PROTECT)
    parent_department = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT)
    gstin = models.CharField("GSTIN", max_length=15, blank=True)
    pan = models.CharField("PAN", max_length=10, blank=True)
    billing_address = models.TextField(blank=True)
    contact_phone = models.CharField(max_length=20, blank=True)
    contact_email = models.EmailField(blank=True)
    credit_limit = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    payment_terms_days = models.PositiveSmallIntegerField(default=30)
    discount_percent = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    govt_grade = models.ForeignKey(GovtGrade, null=True, blank=True, on_delete=models.SET_NULL,
                                   help_text="Entitlement granted to this account by the Super admin.")
    tally_ledger = models.CharField("Tally ledger name", max_length=120, blank=True,
                                    help_text="If its ledger in Tally has another name. Empty = the name above.")

    EDIT_LEVEL = Level.HEAD_OFFICE
    MODULE = "CORPORATE"
    # The Super admin alone decides who gets govt rates (0 = above every level).
    FIELD_EDIT_LEVELS = {"govt_grade": 0}

    class Meta(MasterModel.Meta):
        verbose_name = "department or company account"


class AccountContact(ActiveModel):
    account = models.ForeignKey(Account, on_delete=models.CASCADE, related_name="contacts")
    name = models.CharField(max_length=120)
    designation = models.CharField(max_length=120, blank=True)
    mobile = models.CharField(max_length=15, blank=True)
    email = models.EmailField(blank=True)
    can_authorise_bookings = models.BooleanField(default=False)

    EDIT_LEVEL = Level.HEAD_OFFICE
    MODULE = "CORPORATE"

    class Meta:
        verbose_name = "account contact and authoriser"

    def __str__(self):
        return f"{self.name} ({self.account})"


class GuestBlockReason(MasterModel):
    unblock_role = models.ForeignKey("users.Role", null=True, blank=True, on_delete=models.SET_NULL)

    EDIT_LEVEL = Level.HEAD_OFFICE
    MODULE = "GUESTS"
