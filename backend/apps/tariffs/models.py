"""
6. Tariffs, meal plans and policies.

Head office owns the rate card. Clusters and guest houses change prices only through a
``RateChange``, which checks their limit (Approval limit master, type RATE).
"""

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from apps.core.models import ActiveModel, AuditModel, Level, MasterModel
from apps.org.models import Cluster, OrgUnit, Property


class Season(MasterModel):
    kind = models.CharField(max_length=10, choices=[("peak", "Peak"), ("normal", "Normal"), ("off", "Off")])
    start_date = models.DateField()
    end_date = models.DateField()
    clusters = models.ManyToManyField(Cluster, blank=True, help_text="Leave empty for all clusters.")

    EDIT_LEVEL = Level.HEAD_OFFICE
    MODULE = "RATES"


class MealPlan(MasterModel):
    """EP room only, CP with breakfast, MAP breakfast + dinner, AP all meals."""

    inclusions = models.CharField(max_length=120, blank=True)
    price_per_person = models.DecimalField(max_digits=8, decimal_places=2, default=0)
    offered = models.BooleanField(default=True)

    EDIT_LEVEL = Level.HEAD_OFFICE
    MODULE = "RATES"


class MealPlanOverride(ActiveModel):
    property = models.ForeignKey(Property, on_delete=models.CASCADE)
    room_category = models.ForeignKey("rooms.RoomCategory", on_delete=models.CASCADE)
    meal_plan = models.ForeignKey(MealPlan, on_delete=models.CASCADE)
    price_per_person = models.DecimalField(max_digits=8, decimal_places=2)
    offered = models.BooleanField(default=True)

    EDIT_LEVEL = Level.HEAD_OFFICE
    MODULE = "RATES"
    SCOPE_PATH = "property__org_unit__path"

    class Meta:
        unique_together = [("property", "room_category", "meal_plan")]

    def __str__(self):
        return f"{self.property.short_name} {self.room_category.code} {self.meal_plan.code}"


class Tariff(ActiveModel):
    """Rate card row: one price per property, room category, guest category and season."""

    property = models.ForeignKey(Property, on_delete=models.PROTECT, related_name="tariffs")
    room_category = models.ForeignKey("rooms.RoomCategory", on_delete=models.PROTECT)
    guest_category = models.ForeignKey("guests.GuestCategory", null=True, blank=True, on_delete=models.PROTECT)
    season = models.ForeignKey(Season, null=True, blank=True, on_delete=models.PROTECT)
    base_rate = models.DecimalField(max_digits=10, decimal_places=2, help_text="Per room (or bed) per night")
    extra_adult = models.DecimalField(max_digits=8, decimal_places=2, default=0)
    extra_child = models.DecimalField(max_digits=8, decimal_places=2, default=0)
    approved_by = models.ForeignKey("users.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    EDIT_LEVEL = Level.HEAD_OFFICE  # others use a RateChange, so their limit cannot be passed by
    MODULE = "RATES"
    SCOPE_PATH = "property__org_unit__path"

    class Meta:
        ordering = ["property__name", "room_category__display_order"]
        verbose_name = "tariff (rate card)"
        verbose_name_plural = "tariffs (rate card)"

    def __str__(self):
        who = self.guest_category.name if self.guest_category_id else "All guests"
        return f"{self.property.short_name} {self.room_category.code} ({who}): Rs {self.base_rate}"


class ExtraBedPolicy(ActiveModel):
    property = models.ForeignKey(Property, null=True, blank=True, on_delete=models.CASCADE,
                                 help_text="Leave empty for the state-wide default.")
    child_free_age = models.PositiveSmallIntegerField(default=5)
    child_charged_age = models.PositiveSmallIntegerField(default=12)
    extra_bed_price = models.DecimalField(max_digits=8, decimal_places=2, default=500)
    max_extra_beds = models.PositiveSmallIntegerField(default=1)

    EDIT_LEVEL = Level.HEAD_OFFICE
    MODULE = "RATES"

    class Meta:
        verbose_name = "extra bed and child policy"
        verbose_name_plural = "extra bed and child policies"

    def __str__(self):
        return f"Extra bed policy ({self.property or 'default'})"


class DiscountType(MasterModel):
    is_percent = models.BooleanField(default=True)
    value = models.DecimalField(max_digits=8, decimal_places=2, default=0)
    max_percent = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    needs_approval = models.BooleanField(default=False)

    EDIT_LEVEL = Level.HEAD_OFFICE
    MODULE = "RATES"


class CancellationPolicy(MasterModel):
    guest_category = models.ForeignKey("guests.GuestCategory", null=True, blank=True, on_delete=models.PROTECT)
    channel = models.ForeignKey("sales_channels.BookingSource", null=True, blank=True, on_delete=models.PROTECT)
    slabs = models.JSONField(default=list, help_text='e.g. [{"days_before": 7, "refund_percent": 100}]')
    no_show_charge_percent = models.DecimalField(max_digits=5, decimal_places=2, default=100)

    EDIT_LEVEL = Level.HEAD_OFFICE
    MODULE = "RATES"

    class Meta(MasterModel.Meta):
        verbose_name_plural = "cancellation and refund policies"

    def clean(self):
        for slab in self.slabs if isinstance(self.slabs, list) else [None]:
            days, percent = (slab.get("days_before"), slab.get("refund_percent")) if isinstance(slab, dict) else (None, None)
            if type(days) is not int or days < 0 or type(percent) not in (int, float) or not 0 <= percent <= 100:
                raise ValidationError({"slabs": "Each line needs the days before arrival and a refund from 0 to 100%."})


class CancellationReason(MasterModel):
    full_refund = models.BooleanField(default=False)

    EDIT_LEVEL = Level.HEAD_OFFICE
    MODULE = "RATES"


class GovtQuotaRule(ActiveModel):
    property = models.ForeignKey(Property, on_delete=models.CASCADE)
    room_category = models.ForeignKey("rooms.RoomCategory", on_delete=models.CASCADE)
    rooms_reserved = models.PositiveSmallIntegerField(default=1)
    release_days_before = models.PositiveSmallIntegerField(default=2)

    EDIT_LEVEL = Level.HEAD_OFFICE
    MODULE = "RATES"
    SCOPE_PATH = "property__org_unit__path"

    def __str__(self):
        return f"Govt quota {self.property.short_name} {self.room_category.code}"


class BookingRule(ActiveModel):
    property = models.ForeignKey(Property, null=True, blank=True, on_delete=models.CASCADE,
                                 help_text="Leave empty for the state-wide default.")
    min_nights = models.PositiveSmallIntegerField(default=1)
    max_nights = models.PositiveSmallIntegerField(default=7)
    advance_window_days = models.PositiveSmallIntegerField(default=180)
    hold_minutes = models.PositiveSmallIntegerField(default=15)
    advance_percent = models.DecimalField(max_digits=5, decimal_places=2, default=100)

    EDIT_LEVEL = Level.HEAD_OFFICE
    MODULE = "RATES"

    def __str__(self):
        return f"Booking rule ({self.property or 'default'})"


class RateChange(AuditModel):
    """
    A price change for some nights: "+20% at all Nainital guest houses, 24 Dec to 2 Jan".

    It covers every guest house in or under ``org_unit``. There are two layers:

    * Head office changes (``level`` 1 or 2) are worked out on the rate card.
    * Cluster and guest house changes are worked out on the head office price.

    In each layer the change applied last wins; changes in one layer never add up.
    A change above the user's limit waits (PENDING) until someone with the right approves it.
    """

    class Status(models.TextChoices):
        PENDING = "PENDING", "Waiting for approval"
        ACTIVE = "ACTIVE", "Applied"
        REJECTED = "REJECTED", "Rejected"
        STOPPED = "STOPPED", "Stopped"
        WITHDRAWN = "WITHDRAWN", "Withdrawn"

    org_unit = models.ForeignKey(OrgUnit, on_delete=models.PROTECT, related_name="+")
    room_category = models.ForeignKey("rooms.RoomCategory", null=True, blank=True, on_delete=models.PROTECT,
                                      help_text="Empty = every room type.")
    applies_to = models.CharField(max_length=6, choices=[("public", "Public rates"), ("govt", "Govt rates")],
                                  default="public")
    mode = models.CharField(max_length=3, choices=[("pct", "Percent"), ("set", "Fixed price")], default="pct")
    value = models.DecimalField(max_digits=10, decimal_places=2)
    start_date = models.DateField(help_text="First night")
    end_date = models.DateField(help_text="Last night")
    level = models.PositiveSmallIntegerField(help_text="Level of the user who made the change.")
    status = models.CharField(max_length=9, choices=Status.choices, default=Status.ACTIVE, db_index=True)
    reason = models.CharField(max_length=200, blank=True)
    limit_percent = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    applied_at = models.DateTimeField(null=True, blank=True)
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")
    decided_at = models.DateTimeField(null=True, blank=True)
    note = models.CharField(max_length=250, blank=True)

    EDIT_LEVEL = Level.PROPERTY
    MODULE = "RATES"
    SCOPE_PATH = "org_unit__path"

    class Meta:
        ordering = ["-id"]

    def __str__(self):
        what = self.room_category.short_name if self.room_category_id else "All room types"
        how = f"{float(self.value):+g}%" if self.mode == "pct" else f"set to Rs {self.value:,.0f}"
        return f"{what} {how}, {self.start_date:%d %b %Y} to {self.end_date:%d %b %Y}"


class RateLog(models.Model):
    """History of everything that changed a price. Written by the system, never edited."""

    at = models.DateTimeField(auto_now_add=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    org_unit = models.ForeignKey(OrgUnit, on_delete=models.CASCADE, related_name="+")
    text = models.CharField(max_length=300)

    SCOPE_PATH = "org_unit__path"
    MODULE = "RATES"

    class Meta:
        ordering = ["-id"]

    def __str__(self):
        return self.text
