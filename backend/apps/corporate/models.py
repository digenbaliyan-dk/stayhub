"""
Requisitions: letters in which a department or company asks for rooms.

The letter is entered when it arrives. An officer then allots rooms (which makes a booking and an
allotment letter), or refuses it (which makes a regret letter). The accounts themselves are
``guests.Account``; official and group bookings are ordinary ``bookings.Booking`` rows with an account.
"""

from __future__ import annotations

from django.conf import settings
from django.db import models

from apps.bookings.models import Booking
from apps.core.models import AuditModel, Level


class Requisition(AuditModel):
    class Status(models.TextChoices):
        NEW = "NEW", "Waiting for allotment"
        ALLOTTED = "ALLOTTED", "Rooms allotted"
        REFUSED = "REFUSED", "Refused"
        WITHDRAWN = "WITHDRAWN", "Withdrawn by the department"

    req_no = models.CharField("Our number", max_length=20, unique=True, null=True, blank=True)
    account = models.ForeignKey("guests.Account", on_delete=models.PROTECT, related_name="requisitions")
    letter_no = models.CharField("Letter / order no.", max_length=80)
    letter_date = models.DateField()
    received_on = models.DateField()
    property = models.ForeignKey("org.Property", on_delete=models.PROTECT, related_name="requisitions",
                                 help_text="The guest house asked for. Rooms may be allotted at another one.")
    check_in = models.DateField()
    check_out = models.DateField()
    guest_category = models.ForeignKey("guests.GuestCategory", on_delete=models.PROTECT)
    meal_plan = models.ForeignKey("tariffs.MealPlan", null=True, blank=True, on_delete=models.PROTECT)
    adults = models.PositiveSmallIntegerField(default=1)
    purpose = models.CharField(max_length=200, blank=True)
    leader_name = models.CharField(max_length=150)
    leader_mobile = models.CharField(max_length=15)
    leader_designation = models.CharField(max_length=120, blank=True)
    members = models.JSONField(default=list, blank=True, help_text="[{name, designation}] of the others")
    pay_at_desk = models.BooleanField(default=False)
    note = models.CharField(max_length=250, blank=True)

    status = models.CharField(max_length=10, choices=Status.choices, default=Status.NEW, db_index=True)
    booking = models.OneToOneField(Booking, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="requisition")
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")
    decided_at = models.DateTimeField(null=True, blank=True)
    reply_note = models.CharField(max_length=250, blank=True)

    EDIT_LEVEL = Level.DESK
    SCOPE_PATH = "property__org_unit__path"
    MODULE = "CORPORATE"

    # The booking made for it fell through, so the letter needs an answer again.
    LOST = (Booking.Status.CANCELLED, Booking.Status.REJECTED)

    class Meta:
        ordering = ["-received_on", "-id"]

    def __str__(self):
        return self.req_no or f"Requisition {self.pk}"

    def is_waiting(self) -> bool:
        return self.status == self.Status.NEW or (
            self.status == self.Status.ALLOTTED and (self.booking is None or self.booking.status in self.LOST))

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        if not self.req_no:
            self.req_no = f"REQ{self.received_on:%y}{self.pk:05d}"
            super().save(update_fields=["req_no"])


class RequisitionRoom(models.Model):
    requisition = models.ForeignKey(Requisition, on_delete=models.CASCADE, related_name="rooms")
    room_category = models.ForeignKey("rooms.RoomCategory", on_delete=models.PROTECT)
    quantity = models.PositiveSmallIntegerField()

    class Meta:
        ordering = ["room_category__display_order"]
        unique_together = [("requisition", "room_category")]
