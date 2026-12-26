"""9. Booking channels (OTA and govt), and notifications."""

from django.db import models

from apps.core.models import ActiveModel, AuditModel, Level, MasterModel
from apps.org.models import OrgUnit, Property


class BookingSource(MasterModel):
    TYPES = [("ota", "OTA"), ("web", "Own website"), ("walkin", "Walk-in or phone"), ("govt", "Corporate or govt")]

    channel_type = models.CharField(max_length=10, choices=TYPES)
    commission_percent = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    collects_payment = models.BooleanField(default=False)
    colour = models.CharField(max_length=9, default="#1565f5")
    selling = models.BooleanField(default=True, help_text="Booking sites only: off = paused at every guest house.")

    EDIT_LEVEL = Level.HEAD_OFFICE
    MODULE = "CHANNELS"

    class Meta(MasterModel.Meta):
        verbose_name = "booking source (channel)"


class ChannelMarkup(ActiveModel):
    channel = models.OneToOneField(BookingSource, on_delete=models.CASCADE)
    markup_percent = models.DecimalField(max_digits=5, decimal_places=2, default=10)
    min_percent = models.DecimalField(max_digits=5, decimal_places=2, default=-15)
    max_percent = models.DecimalField(max_digits=5, decimal_places=2, default=15)

    EDIT_LEVEL = Level.HEAD_OFFICE
    MODULE = "CHANNELS"

    def __str__(self):
        return f"{self.channel}: {self.markup_percent}%"


class ChannelMapping(ActiveModel):
    channel = models.ForeignKey(BookingSource, on_delete=models.CASCADE)
    property = models.ForeignKey(Property, on_delete=models.CASCADE)
    room_category = models.ForeignKey("rooms.RoomCategory", on_delete=models.CASCADE)
    meal_plan = models.ForeignKey("tariffs.MealPlan", on_delete=models.CASCADE)
    ota_room_id = models.CharField(max_length=60)
    ota_rate_id = models.CharField(max_length=60)
    sync_on = models.BooleanField(default=True)

    EDIT_LEVEL = Level.HEAD_OFFICE
    MODULE = "CHANNELS"
    SCOPE_PATH = "property__org_unit__path"

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["channel", "property", "room_category", "meal_plan"],
                                    condition=models.Q(is_active=True), name="one_mapping_per_room_and_plan"),
            models.UniqueConstraint(fields=["channel", "property", "ota_room_id", "ota_rate_id"],
                                    condition=models.Q(is_active=True), name="one_room_per_site_code"),
        ]

    def __str__(self):
        return f"{self.channel.code} {self.property.short_name} {self.room_category.code}"


class ChannelListing(AuditModel):
    """One guest house on one booking site, with the hotel code the site gave it."""

    channel = models.ForeignKey(BookingSource, on_delete=models.CASCADE, related_name="listings")
    property = models.ForeignKey(Property, on_delete=models.CASCADE, related_name="listings")
    hotel_code = models.CharField(max_length=60)
    is_on = models.BooleanField(default=True, help_text="Off = this guest house is closed on this site.")

    EDIT_LEVEL = Level.HEAD_OFFICE
    MODULE = "CHANNELS"
    SCOPE_PATH = "property__org_unit__path"

    class Meta:
        unique_together = [("channel", "property"), ("channel", "hotel_code")]

    def __str__(self):
        return f"{self.property.short_name} on {self.channel.name}"


class ChannelRule(AuditModel):
    """A limit on what the booking sites may sell on some nights. The front desk is not affected."""

    KINDS = [("CLOSE", "Stop selling"), ("MIN", "Minimum nights"), ("KEEP", "Keep rooms back")]

    org_unit = models.ForeignKey(OrgUnit, on_delete=models.CASCADE, related_name="+")
    channel = models.ForeignKey(BookingSource, null=True, blank=True, on_delete=models.CASCADE,
                                help_text="Empty = every booking site.")
    room_category = models.ForeignKey("rooms.RoomCategory", null=True, blank=True, on_delete=models.CASCADE,
                                      help_text="Empty = every room type.")
    kind = models.CharField(max_length=5, choices=KINDS)
    value = models.PositiveSmallIntegerField(default=0, help_text="Nights (MIN) or rooms (KEEP).")
    start_date = models.DateField()
    end_date = models.DateField()
    note = models.CharField(max_length=200, blank=True)
    is_active = models.BooleanField(default=True)

    EDIT_LEVEL = Level.PROPERTY
    MODULE = "RATES"
    SCOPE_PATH = "org_unit__path"

    class Meta:
        ordering = ["start_date", "id"]

    def __str__(self):
        what = {"CLOSE": "Stop selling", "MIN": f"Minimum {self.value} nights",
                "KEEP": f"Keep {self.value} rooms back"}[self.kind]
        room = self.room_category.short_name if self.room_category_id else "all room types"
        site = self.channel.name if self.channel_id else "all booking sites"
        return f"{what}: {room} on {site}, {self.start_date:%d %b %Y} to {self.end_date:%d %b %Y}"


class ChannelSent(models.Model):
    """
    What a booking site was last told about one room and meal plan, so only differences are sent.
    ``ranges`` holds [first night, last night, rooms, price, minimum nights, closed].
    """

    mapping = models.OneToOneField(ChannelMapping, on_delete=models.CASCADE, related_name="sent")
    ranges = models.JSONField(default=list)
    sent_at = models.DateTimeField(null=True, blank=True)

    SCOPE_PATH = "mapping__property__org_unit__path"
    MODULE = "CHANNELS"


class ChannelSync(models.Model):
    """Per guest house: is something waiting to be sent to the booking sites?"""

    property = models.OneToOneField(Property, on_delete=models.CASCADE, related_name="channel_sync")
    queued_at = models.DateTimeField(null=True, blank=True, db_index=True)
    running_since = models.DateTimeField(null=True, blank=True)
    last_ok = models.DateTimeField(null=True, blank=True)
    error = models.CharField(max_length=300, blank=True)

    SCOPE_PATH = "property__org_unit__path"
    MODULE = "CHANNELS"


class ChannelMessage(models.Model):
    """Log of what was sent to and received from the booking sites."""

    class Status(models.TextChoices):
        OK = "OK", "Done"
        ATTENTION = "ATTENTION", "Needs attention"
        FAILED = "FAILED", "Failed"
        HANDLED = "HANDLED", "Handled"

    KINDS = [("UPDATE", "Rooms and prices"), ("NEW", "New booking"), ("MODIFY", "Changed booking"),
             ("CANCEL", "Cancelled booking")]

    at = models.DateTimeField(auto_now_add=True, db_index=True)
    incoming = models.BooleanField()
    kind = models.CharField(max_length=6, choices=KINDS)
    channel = models.ForeignKey(BookingSource, null=True, on_delete=models.CASCADE, related_name="messages")
    property = models.ForeignKey(Property, null=True, on_delete=models.CASCADE, related_name="+")
    booking = models.ForeignKey("bookings.Booking", null=True, on_delete=models.SET_NULL,
                                related_name="channel_messages")
    ref = models.CharField("Site's booking reference", max_length=60, blank=True)
    status = models.CharField(max_length=9, choices=Status.choices, default=Status.OK, db_index=True)
    text = models.CharField(max_length=500, blank=True)
    payload = models.JSONField(default=dict)
    handled_by = models.ForeignKey("users.User", null=True, on_delete=models.SET_NULL, related_name="+")

    MODULE = "CHANNELS"
    SCOPE_PATH = "property__org_unit__path"

    class Meta:
        ordering = ["-id"]


class NotificationEvent(MasterModel):
    recipient_roles = models.ManyToManyField("users.Role", blank=True)

    MODULE = "SUPERADMIN"


class NotificationTemplate(ActiveModel):
    event = models.ForeignKey(NotificationEvent, on_delete=models.CASCADE, related_name="templates")
    channel = models.CharField(max_length=10, choices=[("sms", "SMS"), ("whatsapp", "WhatsApp"), ("email", "Email")])
    language = models.CharField(max_length=10, default="en")
    subject = models.CharField(max_length=200, blank=True)
    body = models.TextField(help_text="Use placeholders such as {guest_name} and {booking_no}.")
    dlt_template_id = models.CharField("DLT template id", max_length=40, blank=True)
    whatsapp_template_name = models.CharField(max_length=80, blank=True)

    MODULE = "SUPERADMIN"

    def __str__(self):
        return f"{self.event.code} / {self.channel} / {self.language}"
