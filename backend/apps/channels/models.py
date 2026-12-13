"""9. Booking channels (OTA and govt), and notifications."""

from django.db import models

from apps.core.models import ActiveModel, Level, MasterModel
from apps.org.models import Property


class BookingSource(MasterModel):
    TYPES = [("ota", "OTA"), ("web", "Own website"), ("walkin", "Walk-in or phone"), ("govt", "Corporate or govt")]

    channel_type = models.CharField(max_length=10, choices=TYPES)
    commission_percent = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    collects_payment = models.BooleanField(default=False)
    colour = models.CharField(max_length=9, default="#1565f5")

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

    def __str__(self):
        return f"{self.channel.code} {self.property.short_name} {self.room_category.code}"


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
