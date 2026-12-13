"""
6. Tariffs, meal plans and policies.

Head office sets rates; clusters change them only within approval limits.
"""

from django.db import models

from apps.core.models import ActiveModel, Level, MasterModel
from apps.org.models import Cluster, Property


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

    EDIT_LEVEL = Level.CLUSTER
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

    EDIT_LEVEL = Level.CLUSTER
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
