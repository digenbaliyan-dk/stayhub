"""
Bookings: reservations, the rooms in them, approvals and payments.

A booking belongs to one guest house, so the usual hierarchy rule applies:
a user sees the bookings of their own unit and every unit below it.

Life of a booking::

    PENDING (waiting for approval) -> CONFIRMED -> CHECKED_IN -> CHECKED_OUT
                  \\-> REJECTED        \\-> CANCELLED / NO_SHOW

A booking waits for approval when it asks for something the booker may not
give on their own: a govt or complimentary rate when the Super admin has not
made them govt-rate eligible, or a discount above their role's limit
(Approval limit master). Waiting bookings already hold their rooms.
"""

from __future__ import annotations

import builtins
import uuid

from datetime import date
from decimal import Decimal

from django.conf import settings
from django.core.files.storage import storages
from django.db import models
from django.db.models import Sum
from django.utils import timezone

from apps.core.models import ActiveModel, AuditModel, Level


def mobile_key(mobile: str) -> str:
    """The last 10 digits, so "+91 98765 43210" and "9876543210" are the same number. Empty if too short to tell."""
    digits = "".join(c for c in mobile or "" if c in "0123456789")
    return digits[-10:] if len(digits) >= 8 else ""


class Guest(AuditModel):
    """
    A guest profile, shared by every guest house. Found again by mobile number and name (a family may
    share one number). Notes, VIP and the block list count everywhere; stays are shown by the usual scope.
    """

    full_name = models.CharField(max_length=150)
    mobile = models.CharField(max_length=15, db_index=True)
    mobile_key = models.CharField(max_length=10, blank=True, default="", editable=False, db_index=True)
    email = models.EmailField(blank=True)
    id_proof_type = models.ForeignKey("geography.IdProofType", null=True, blank=True, on_delete=models.PROTECT)
    id_proof_no = models.CharField("ID proof number", max_length=40, blank=True)
    address = models.TextField(blank=True)
    city = models.CharField(max_length=80, blank=True)
    nationality = models.ForeignKey("geography.Nationality", null=True, blank=True, on_delete=models.PROTECT)
    designation = models.CharField(max_length=120, blank=True, help_text="For govt guests, e.g. Deputy Secretary")
    is_vip = models.BooleanField("VIP", default=False)
    staff_note = models.TextField(blank=True, help_text="For staff, e.g. prefers the ground floor.")
    # The block list: a new booking for a blocked guest waits for head office (see guests.py).
    is_blocked = models.BooleanField(default=False)
    block_reason = models.ForeignKey("guests.GuestBlockReason", null=True, blank=True, on_delete=models.PROTECT)
    block_note = models.CharField(max_length=200, blank=True)
    blocked_at = models.DateTimeField(null=True, blank=True)
    blocked_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")

    EDIT_LEVEL = Level.DESK
    MODULE = "GUESTS"

    class Meta:
        ordering = ["full_name"]

    def __str__(self):
        return f"{self.full_name} ({self.mobile})"

    def save(self, *args, **kwargs):
        self.mobile_key = mobile_key(self.mobile)
        fields = kwargs.get("update_fields")
        if fields is not None and "mobile" in fields:
            kwargs["update_fields"] = {*fields, "mobile_key"}
        super().save(*args, **kwargs)


class GuestLog(models.Model):
    """Who blocked, unblocked or marked a guest, and what they changed. Never edited."""

    class Action(models.TextChoices):
        BLOCK = "BLOCK", "Blocked"
        UNBLOCK = "UNBLOCK", "Taken off the block list"
        VIP = "VIP", "Marked as VIP"
        NOT_VIP = "NOT_VIP", "VIP mark removed"
        NOTE = "NOTE", "Note for staff changed"
        DETAILS = "DETAILS", "Details changed"
        PHOTO = "PHOTO", "ID photo"
        FORM_C = "FORM_C", "Form C"

    guest = models.ForeignKey(Guest, on_delete=models.CASCADE, related_name="log")
    action = models.CharField(max_length=8, choices=Action.choices)
    text = models.CharField(max_length=300, blank=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    at = models.DateTimeField(auto_now_add=True)

    MODULE = "GUESTS"

    class Meta:
        ordering = ["-at", "-id"]

    def __str__(self):
        return f"{self.get_action_display()}: {self.guest}"


def private_files():
    """Files that are never on a public address (settings.STORAGES["private"])."""
    return storages["private"]


def id_photo_path(photo, filename) -> str:
    return f"id-photos/{uuid.uuid4().hex}.jpg"


class GuestIdPhoto(models.Model):
    """A photo of the guest's ID proof. Optional. Seen only through the API, by those who may edit the guest."""

    guest = models.ForeignKey(Guest, on_delete=models.CASCADE, related_name="id_photos")
    image = models.FileField(storage=private_files, upload_to=id_photo_path)
    uploaded_at = models.DateTimeField(auto_now_add=True)
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")

    MODULE = "GUESTS"
    MOST = 4  # per guest: front and back of two proofs

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return f"ID photo of {self.guest}"


class Booking(AuditModel):
    class Status(models.TextChoices):
        PENDING = "PENDING", "Waiting for approval"
        CONFIRMED = "CONFIRMED", "Confirmed"
        CHECKED_IN = "CHECKED_IN", "Checked in"
        CHECKED_OUT = "CHECKED_OUT", "Checked out"
        CANCELLED = "CANCELLED", "Cancelled"
        REJECTED = "REJECTED", "Rejected"
        NO_SHOW = "NO_SHOW", "No-show"

    # Statuses that hold rooms (count against availability).
    HOLDING = (Status.PENDING, Status.CONFIRMED, Status.CHECKED_IN)
    # Statuses that earn revenue and count as occupancy.
    SOLD = (Status.CONFIRMED, Status.CHECKED_IN, Status.CHECKED_OUT)

    booking_no = models.CharField(max_length=20, unique=True, null=True, blank=True)
    property = models.ForeignKey("org.Property", on_delete=models.PROTECT, related_name="bookings")
    guest = models.ForeignKey(Guest, on_delete=models.PROTECT, related_name="bookings")
    guest_category = models.ForeignKey("guests.GuestCategory", on_delete=models.PROTECT)
    rate_type = models.CharField(max_length=10, choices=[("public", "Public rate"), ("govt", "Govt rate"),
                                                         ("free", "Complimentary")], default="public")
    source = models.ForeignKey("sales_channels.BookingSource", on_delete=models.PROTECT)
    account = models.ForeignKey("guests.Account", null=True, blank=True, on_delete=models.PROTECT,
                                help_text="Department or company to bill, if any.")
    pay_at_desk = models.BooleanField("Pay at the guest house", default=False,
                                      help_text="The bill is in the account's name but is paid at check-out, "
                                                "so it does not use the account's credit.")
    govt_grade = models.ForeignKey("guests.GovtGrade", null=True, blank=True, on_delete=models.PROTECT)
    requisition_ref = models.CharField("Requisition / letter no.", max_length=80, blank=True)
    ota_ref = models.CharField("OTA booking reference", max_length=60, blank=True)
    from_channel = models.BooleanField(default=False, help_text="Sent by the booking site itself, at the site's price.")
    commission_amount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True,
                                            help_text="What the booking site keeps, before GST on the commission.")
    purpose = models.CharField(max_length=200, blank=True)
    special_requests = models.TextField(blank=True)

    check_in = models.DateField()
    check_out = models.DateField()
    adults = models.PositiveSmallIntegerField(default=1)
    children = models.PositiveSmallIntegerField(default=0)
    meal_plan = models.ForeignKey("tariffs.MealPlan", null=True, blank=True, on_delete=models.PROTECT)

    discount_type = models.ForeignKey("tariffs.DiscountType", null=True, blank=True, on_delete=models.PROTECT)
    discount_percent = models.DecimalField(max_digits=5, decimal_places=2, default=0)

    room_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0, help_text="Before discount")
    discount_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    extra_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0, help_text="Extra adults")
    meal_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    tax_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    total_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)

    status = models.CharField(max_length=12, choices=Status.choices, default=Status.CONFIRMED, db_index=True)
    checked_in_at = models.DateTimeField(null=True, blank=True)
    checked_out_at = models.DateTimeField(null=True, blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)
    cancel_reason = models.ForeignKey("tariffs.CancellationReason", null=True, blank=True, on_delete=models.PROTECT)
    cancel_note = models.CharField(max_length=200, blank=True)
    refund_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    refund_status = models.CharField(max_length=10, blank=True, choices=[
        ("", "None"), ("PENDING", "Waiting for approval"), ("APPROVED", "Approved"), ("REJECTED", "Rejected")])

    EDIT_LEVEL = Level.DESK  # front desk staff take bookings
    SCOPE_PATH = "property__org_unit__path"
    MODULE = "BOOKINGS"

    class Meta:
        ordering = ["-check_in", "-id"]
        indexes = [models.Index(fields=["property", "check_in", "check_out"])]
        constraints = [models.UniqueConstraint(fields=["source", "ota_ref"], condition=models.Q(from_channel=True),
                                               name="one_booking_per_site_reference")]

    def __str__(self):
        return self.booking_no or f"Booking {self.pk}"

    @builtins.property  # plain @property would mean the 'property' field above
    def nights(self) -> int:
        return (self.check_out - self.check_in).days

    def _sums(self) -> dict:
        rows = self.payments.values("kind").annotate(total=Sum("amount"))
        return {r["kind"]: r["total"] or Decimal(0) for r in rows}

    @builtins.property  # plain @property would mean the 'property' field above
    def paid_amount(self) -> Decimal:
        """Money paid towards the bill (payments less refunds). A security deposit is not counted."""
        got = self._sums()
        return got.get("PAYMENT", Decimal(0)) - got.get("REFUND", Decimal(0))

    @builtins.property  # plain @property would mean the 'property' field above
    def deposit_held(self) -> Decimal:
        """Security deposit taken and not yet returned or adjusted."""
        got = self._sums()
        return got.get("DEPOSIT", Decimal(0)) - got.get("DEP_RET", Decimal(0))

    @builtins.property  # plain @property would mean the 'property' field above
    def bill_total(self) -> Decimal:
        """
        What the guest (or the billed account) owes in all.

        Once a tax invoice is issued, its total. Once the guest has checked in, the folio
        (room nights plus extra charges). Before that, the booking's quoted total.
        """
        inv = self.invoices.filter(doc_type="INV", status="ISSUED").first()
        if inv is not None:
            return inv.total_amount
        if self.status in (self.Status.CHECKED_IN, self.Status.CHECKED_OUT):
            got = self.charges.filter(is_void=False).aggregate(t=Sum("total"))["t"]
            if got is not None:
                return got
        if self.status in (self.Status.CANCELLED, self.Status.REJECTED):
            return Decimal(0)
        return self.total_amount

    @builtins.property  # plain @property would mean the 'property' field above
    def balance(self) -> Decimal:
        return self.bill_total - self.paid_amount

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        if not self.booking_no:
            self.booking_no = f"BK{self.check_in:%y}{self.pk:06d}"
            super().save(update_fields=["booking_no"])


class BookingRoom(models.Model):
    """One room (or one dorm bed) in a booking. ``room`` is chosen at check-in, or earlier."""

    booking = models.ForeignKey(Booking, on_delete=models.CASCADE, related_name="rooms")
    room_category = models.ForeignKey("rooms.RoomCategory", on_delete=models.PROTECT)
    room = models.ForeignKey("rooms.Room", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    rate = models.DecimalField(max_digits=10, decimal_places=2, help_text="Average rate per night, before discount")
    net_rate = models.DecimalField(max_digits=10, decimal_places=2, help_text="Average rate per night after discount")
    night_rates = models.JSONField(default=dict, blank=True, help_text="Booked price of each night, before discount. "
                                   "The bill uses these, so a later rate change does not alter a booking.")

    class Meta:
        ordering = ["room_category__display_order", "id"]

    def __str__(self):
        return f"{self.booking} {self.room_category.code} {self.room or ''}".strip()

    def rate_on(self, night) -> Decimal:
        return Decimal(self.night_rates.get(night.isoformat(), self.rate))


class GroupMember(models.Model):
    """One more person in a group or official booking. The leader is the booking's guest."""

    booking = models.ForeignKey(Booking, on_delete=models.CASCADE, related_name="members")
    name = models.CharField(max_length=150)
    designation = models.CharField(max_length=120, blank=True)

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return f"{self.name}, {self.designation}" if self.designation else self.name


class ApprovalRequest(models.Model):
    """Something in a booking that needs a higher authority: govt rate, discount, credit, blocked guest or refund."""

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        APPROVED = "APPROVED", "Approved"
        REJECTED = "REJECTED", "Rejected"
        WITHDRAWN = "WITHDRAWN", "Withdrawn"

    booking = models.ForeignKey(Booking, on_delete=models.CASCADE, related_name="approvals")
    approval_type = models.ForeignKey("users.ApprovalType", on_delete=models.PROTECT)
    amount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    percent = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    reason = models.CharField(max_length=250)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING, db_index=True)
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    requested_at = models.DateTimeField(auto_now_add=True)
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")
    decided_at = models.DateTimeField(null=True, blank=True)
    note = models.CharField(max_length=250, blank=True)

    EDIT_LEVEL = Level.PROPERTY  # who may decide is checked per request (rights, limits, scope)
    SCOPE_PATH = "booking__property__org_unit__path"
    MODULE = "APPROVALS"

    class Meta:
        ordering = ["-requested_at"]

    def __str__(self):
        return f"{self.approval_type} for {self.booking}"


class Payment(models.Model):
    """
    Money in or out for a booking. Every row gets a receipt (or refund voucher) number.

    PAYMENT    paid towards the bill (advance, part payment, settlement, department cheque)
    REFUND     paid back from the bill (cancellation or over-payment)
    DEPOSIT    refundable security deposit; held, not counted towards the bill
    DEP_RET    deposit given back, or moved onto the bill (then ``adjustment`` is set and a PAYMENT row
               of the same amount is made)
    """

    KINDS = [("PAYMENT", "Payment"), ("REFUND", "Refund"), ("DEPOSIT", "Security deposit"),
             ("DEP_RET", "Deposit returned")]
    MONEY_IN = ("PAYMENT", "DEPOSIT")

    booking = models.ForeignKey(Booking, on_delete=models.PROTECT, related_name="payments")
    kind = models.CharField(max_length=7, choices=KINDS, default="PAYMENT")
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    mode = models.ForeignKey("finance.PaymentMode", on_delete=models.PROTECT)
    reference = models.CharField(max_length=80, blank=True)
    receipt_no = models.CharField("Receipt / voucher no.", max_length=20, blank=True, db_index=True)
    business_date = models.DateField(default=timezone.localdate, db_index=True,
                                     help_text="The day this counts in the daily cash report.")
    bank_account = models.ForeignKey("finance.BankAccount", null=True, blank=True, on_delete=models.PROTECT,
                                     help_text="Where the money goes: a head office or a guest house account.")
    adjustment = models.BooleanField(default=False, help_text="Deposit moved onto the bill; no money changed hands.")
    note = models.CharField(max_length=200, blank=True)
    received_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    SCOPE_PATH = "booking__property__org_unit__path"
    MODULE = "BOOKINGS"

    class Meta:
        ordering = ["created_at", "id"]

    def __str__(self):
        return f"{self.get_kind_display()} {self.amount} for {self.booking}"

    @builtins.property
    def signed_amount(self) -> Decimal:
        return self.amount if self.kind in self.MONEY_IN else -self.amount


class GovtQuota(ActiveModel):
    """
    Rooms of one type at one guest house kept back for govt bookings. Set by the Super admin.

    Public, OTA and other non-govt bookings cannot take these rooms. A govt (or
    complimentary) booking uses the quota first, then any other free room. So that
    rooms do not stand empty, quota rooms nobody has claimed go on general sale
    ``release_days`` before the night (0 = never released). ``valid_from`` /
    ``valid_to`` limit the quota to a period, e.g. a session of the legislature.
    """

    property = models.ForeignKey("org.Property", on_delete=models.PROTECT, related_name="govt_quotas")
    room_category = models.ForeignKey("rooms.RoomCategory", on_delete=models.PROTECT)
    rooms = models.PositiveSmallIntegerField(help_text="Rooms (beds for a dormitory) kept for govt bookings.")
    release_days = models.PositiveSmallIntegerField(
        default=2, help_text="Unclaimed quota rooms go on general sale this many days before the night. 0 = never.")
    note = models.CharField(max_length=200, blank=True, help_text="Why, e.g. order number of the department.")

    EDIT_LEVEL = Level.STATE_HQ
    SUPER_ONLY = True
    SCOPE_PATH = "property__org_unit__path"
    MODULE = "BOOKINGS"

    class Meta:
        ordering = ["property__name", "room_category__display_order", "valid_from"]
        verbose_name = "govt room quota"

    def __str__(self):
        return f"{self.property.short_name}: {self.rooms} {self.room_category.short_name} for govt"

    def covers(self, night) -> bool:
        return (self.valid_from is None or self.valid_from <= night) and (self.valid_to is None or night <= self.valid_to)

    def clean(self):
        from django.core.exceptions import ValidationError

        if self.valid_from and self.valid_to and self.valid_to < self.valid_from:
            raise ValidationError({"valid_to": "The end date is before the start date."})
        if self.property_id and self.room_category_id:
            from apps.rooms.models import PropertyRoomCategory

            have = (PropertyRoomCategory.objects.filter(property_id=self.property_id, room_category_id=self.room_category_id)
                    .values_list("count", flat=True).first() or 0)
            if self.rooms > have:
                raise ValidationError({"rooms": f"This guest house has only {have} of this room type."})
            clash = GovtQuota.objects.filter(property_id=self.property_id, room_category_id=self.room_category_id,
                                             is_active=True).exclude(pk=self.pk)
            if self.is_active and any(_overlap(self, q) for q in clash):
                raise ValidationError({"valid_from": "Another quota for this room type covers some of these dates. "
                                                     "Change that one instead."})


def _overlap(a, b) -> bool:
    lo = max(a.valid_from or date.min, b.valid_from or date.min)
    hi = min(a.valid_to or date.max, b.valid_to or date.max)
    return lo <= hi


class FormC(AuditModel):
    """
    Particulars of one foreign guest of a booking, for the report to the FRRO within 24 hours. The
    Immigration and Foreigners Rules 2025 call it Form III; hotels still say Form C. Optional here: a
    missing form never stops a booking, check-in or check-out. StayHub does not send it: staff enter it
    on the FRRO website and note that here.
    """

    class Sex(models.TextChoices):
        MALE = "M", "Male"
        FEMALE = "F", "Female"
        OTHER = "O", "Other"

    booking = models.ForeignKey(Booking, on_delete=models.PROTECT, related_name="form_cs")
    full_name = models.CharField("Name as in the passport", max_length=150)
    sex = models.CharField(max_length=1, blank=True, choices=Sex.choices)
    date_of_birth = models.DateField(null=True, blank=True)
    nationality = models.CharField(max_length=80, blank=True)
    home_address = models.CharField("Address in home country", max_length=300, blank=True)
    phone_india = models.CharField("Phone in India", max_length=20, blank=True)
    email = models.EmailField(blank=True)

    passport_no = models.CharField("Passport number", max_length=30, blank=True)
    passport_place = models.CharField("Passport issued at", max_length=80, blank=True)
    passport_issued = models.DateField("Passport issued on", null=True, blank=True)
    passport_expires = models.DateField("Passport valid until", null=True, blank=True)
    visa_no = models.CharField("Visa or OCI number", max_length=30, blank=True)
    visa_type = models.CharField("Visa type", max_length=40, blank=True)
    visa_place = models.CharField("Visa issued at", max_length=80, blank=True)
    visa_issued = models.DateField("Visa issued on", null=True, blank=True)
    visa_expires = models.DateField("Visa valid until", null=True, blank=True)

    arrived_india = models.DateField("Date of arrival in India", null=True, blank=True)
    arrived_from = models.CharField(max_length=120, blank=True)
    previous_stay = models.CharField("Previous place of stay", max_length=150, blank=True)
    purpose = models.CharField("Purpose of visit", max_length=80, blank=True)
    next_destination = models.CharField(max_length=120, blank=True)
    remarks = models.CharField(max_length=300, blank=True)

    frro_ref = models.CharField("FRRO reference", max_length=60, blank=True)
    sent_at = models.DateTimeField("Entered on the FRRO website", null=True, blank=True)
    departure_sent_at = models.DateTimeField("Departure entered", null=True, blank=True)

    EDIT_LEVEL = Level.DESK
    SCOPE_PATH = "booking__property__org_unit__path"
    MODULE = "GUESTS"
    # What a returning guest need not be asked again.
    KEEP = ("full_name", "sex", "date_of_birth", "nationality", "home_address", "phone_india", "email", "passport_no",
            "passport_place", "passport_issued", "passport_expires", "visa_no", "visa_type", "visa_place",
            "visa_issued", "visa_expires")

    class Meta:
        ordering = ["id"]
        verbose_name = "Form C"
        verbose_name_plural = "Form C"

    def __str__(self):
        return f"Form C: {self.full_name}"
