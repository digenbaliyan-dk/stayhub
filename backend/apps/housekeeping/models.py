"""
Housekeeping: room status, cleaning tasks, inspection, maintenance tickets, linen and lost & found.

Room status (``rooms.Room.status``, codes from the Room status master)::

    guest checks out --> VD vacant dirty --(attendant marks clean)--> VC vacant clean
        --(supervisor inspects: pass)--> VI inspected, ready
        --(fail)--> back to VD and the task goes back to the attendant
    check-in --> OCC occupied
    maintenance ticket that blocks the room --> OOO out of order (not sold, no check-in)
    ticket resolved --> VD (a "clean after repair" task is made)

Check-in may use a VI or VC room, never VD, OOO or BLK.

Every row belongs to one guest house, so the usual rule applies: a user sees their own
unit and every unit below it.
"""

from __future__ import annotations

from datetime import timedelta

from django.conf import settings
from django.db import models

from apps.core.models import AuditModel

SCOPE = "property__org_unit__path"


class HousekeepingTask(AuditModel):
    """One job in one room on one day: a checkout clean, a stayover clean, a deep clean..."""

    class Status(models.TextChoices):
        PENDING = "PENDING", "To do"
        IN_PROGRESS = "IN_PROGRESS", "Cleaning"
        DONE = "DONE", "Cleaned, to inspect"
        PASSED = "PASSED", "Inspected"
        FAILED = "FAILED", "Failed inspection, redo"
        SKIPPED = "SKIPPED", "Not needed"

    OPEN = (Status.PENDING, Status.IN_PROGRESS, Status.FAILED)

    property = models.ForeignKey("org.Property", on_delete=models.PROTECT, related_name="hk_tasks")
    room = models.ForeignKey("rooms.Room", on_delete=models.PROTECT, related_name="hk_tasks")
    task_type = models.ForeignKey("rooms.HousekeepingTaskType", on_delete=models.PROTECT)
    date = models.DateField(db_index=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING, db_index=True)
    rush = models.BooleanField(default=False, help_text="A guest is waiting for this room.")
    assigned_to = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="hk_tasks")
    booking = models.ForeignKey("bookings.Booking", null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
                                help_text="The stay that made the room dirty, if any.")
    auto = models.BooleanField(default=False, help_text="Made by StayHub (check-out or the daily list).")
    note = models.CharField(max_length=250, blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    done_at = models.DateTimeField(null=True, blank=True)
    done_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                related_name="+")
    inspected_at = models.DateTimeField(null=True, blank=True)
    inspected_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                     related_name="+")
    inspection_note = models.CharField(max_length=250, blank=True)

    SCOPE_PATH = SCOPE
    MODULE = "HOUSEKEEPING"

    class Meta:
        ordering = ["date", "-rush", "room__room_no"]
        constraints = [models.UniqueConstraint(fields=["room", "task_type", "date"], name="one_task_per_room_type_day")]

    def __str__(self):
        return f"{self.task_type} {self.room} {self.date:%d %b}"


class MaintenanceTicket(AuditModel):
    """
    A fault or a guest complaint. With ``blocks_room`` the room is out of order and off sale
    for the nights from ``block_from`` up to (not including) ``block_to``, and for every
    night after that until the ticket is resolved.
    """

    class Status(models.TextChoices):
        OPEN = "OPEN", "Open"
        IN_PROGRESS = "IN_PROGRESS", "Being fixed"
        RESOLVED = "RESOLVED", "Fixed"
        CANCELLED = "CANCELLED", "Cancelled"

    OPEN_STATES = (Status.OPEN, Status.IN_PROGRESS)

    class Priority(models.TextChoices):
        LOW = "LOW", "Low"
        NORMAL = "NORMAL", "Normal"
        HIGH = "HIGH", "High"
        URGENT = "URGENT", "Urgent"

    ticket_no = models.CharField(max_length=20, unique=True, null=True, blank=True)
    property = models.ForeignKey("org.Property", on_delete=models.PROTECT, related_name="tickets")
    room = models.ForeignKey("rooms.Room", null=True, blank=True, on_delete=models.PROTECT, related_name="tickets")
    location = models.CharField(max_length=120, blank=True, help_text="For places that are not rooms, e.g. kitchen.")
    reason = models.ForeignKey("rooms.OutOfOrderReason", on_delete=models.PROTECT)
    description = models.CharField(max_length=500)
    source = models.CharField(max_length=6, choices=[("STAFF", "Found by staff"), ("GUEST", "Guest complaint")],
                              default="STAFF")
    booking = models.ForeignKey("bookings.Booking", null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
                                help_text="The guest who complained, if any.")
    priority = models.CharField(max_length=6, choices=Priority.choices, default=Priority.NORMAL)
    blocks_room = models.BooleanField(default=False, help_text="Room is out of order: not sold, no check-in.")
    block_from = models.DateField(null=True, blank=True)
    block_to = models.DateField(null=True, blank=True, help_text="Expected back in service from this date.")
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.OPEN, db_index=True)
    assigned_to_name = models.CharField("Technician or vendor", max_length=120, blank=True)
    resolved_at = models.DateTimeField(null=True, blank=True)
    resolved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="+")
    resolution_note = models.CharField(max_length=500, blank=True)
    cost = models.DecimalField(max_digits=10, decimal_places=2, default=0)

    SCOPE_PATH = SCOPE
    MODULE = "HOUSEKEEPING"

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return self.ticket_no or f"Ticket {self.pk}"

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        if not self.ticket_no:
            self.ticket_no = f"MT{self.created_at:%y}{self.pk:06d}"
            super().save(update_fields=["ticket_no"])

    def block_stop(self, today):
        """First night back on sale. Still open after the expected date: the room stays off sale tonight too."""
        return max(self.block_to or self.block_from, today + timedelta(days=1), self.block_from + timedelta(days=1))

    def blocked_nights(self, start, end, today):
        """The nights in [start, end) this ticket keeps the room off sale."""
        if not (self.blocks_room and self.room_id and self.status in self.OPEN_STATES and self.block_from):
            return []
        lo, hi = max(start, self.block_from), min(end, self.block_stop(today))
        return [lo + timedelta(days=i) for i in range((hi - lo).days)]


class LinenLog(AuditModel):
    """Linen and amenities put in rooms, sent to the laundry, back from it, thrown away or received."""

    KINDS = [("ISSUED", "Put in room / used"), ("SOILED", "Sent to laundry"), ("RETURNED", "Back from laundry"),
             ("DISCARDED", "Damaged or lost"), ("RECEIVED", "New stock received")]

    property = models.ForeignKey("org.Property", on_delete=models.PROTECT, related_name="linen_logs")
    date = models.DateField(db_index=True)
    item = models.ForeignKey("rooms.LinenItem", on_delete=models.PROTECT)
    kind = models.CharField(max_length=9, choices=KINDS, default="ISSUED")
    quantity = models.PositiveIntegerField()
    room = models.ForeignKey("rooms.Room", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    task = models.ForeignKey(HousekeepingTask, null=True, blank=True, on_delete=models.SET_NULL, related_name="linen")
    note = models.CharField(max_length=200, blank=True)

    SCOPE_PATH = SCOPE
    MODULE = "HOUSEKEEPING"

    class Meta:
        ordering = ["-date", "-id"]

    def __str__(self):
        return f"{self.get_kind_display()} {self.quantity} {self.item}"


class LostFoundItem(AuditModel):
    """Something a guest left behind, from the day it is found until it goes back or is disposed of."""

    class Status(models.TextChoices):
        HELD = "HELD", "In safe keeping"
        RETURNED = "RETURNED", "Returned to owner"
        HANDED_OVER = "HANDED_OVER", "Handed to police / authority"
        DISPOSED = "DISPOSED", "Disposed of"

    CATEGORIES = [("ELECTRONIC", "Phone, charger, electronics"), ("DOCUMENT", "Documents or ID"),
                  ("VALUABLE", "Jewellery, watch, money"), ("CLOTHING", "Clothing"), ("BAG", "Bag or luggage"),
                  ("OTHER", "Other")]
    KEEP_DAYS = 90  # starting value: the department to confirm its rule

    ref_no = models.CharField(max_length=20, unique=True, null=True, blank=True)
    property = models.ForeignKey("org.Property", on_delete=models.PROTECT, related_name="lost_found")
    found_on = models.DateField()
    found_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                 related_name="+")
    room = models.ForeignKey("rooms.Room", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    location = models.CharField(max_length=120, blank=True)
    booking = models.ForeignKey("bookings.Booking", null=True, blank=True, on_delete=models.SET_NULL,
                                related_name="+", help_text="The guest it probably belongs to.")
    category = models.CharField(max_length=10, choices=CATEGORIES, default="OTHER")
    description = models.CharField(max_length=300)
    is_valuable = models.BooleanField(default=False)
    stored_at = models.CharField(max_length=120, blank=True, help_text="e.g. Manager's locker")
    keep_until = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.HELD, db_index=True)
    returned_to = models.CharField(max_length=150, blank=True)
    returned_mobile = models.CharField(max_length=15, blank=True)
    returned_id_proof = models.CharField("ID proof seen", max_length=60, blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)
    closed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                  related_name="+")
    closed_note = models.CharField(max_length=250, blank=True)

    SCOPE_PATH = SCOPE
    MODULE = "HOUSEKEEPING"

    class Meta:
        ordering = ["-found_on", "-id"]
        verbose_name = "lost and found item"

    def __str__(self):
        return self.ref_no or f"Item {self.pk}"

    def save(self, *args, **kwargs):
        if not self.keep_until and self.found_on:
            self.keep_until = self.found_on + timedelta(days=self.KEEP_DAYS)
        super().save(*args, **kwargs)
        if not self.ref_no:
            self.ref_no = f"LF{self.found_on:%y}{self.pk:06d}"
            super().save(update_fields=["ref_no"])


class RoomStatusLog(models.Model):
    """Every change of a room's status: who, when and why."""

    room = models.ForeignKey("rooms.Room", on_delete=models.CASCADE, related_name="status_log")
    from_status = models.ForeignKey("rooms.RoomStatus", null=True, on_delete=models.PROTECT, related_name="+")
    to_status = models.ForeignKey("rooms.RoomStatus", on_delete=models.PROTECT, related_name="+")
    reason = models.CharField(max_length=200, blank=True)
    by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    at = models.DateTimeField(auto_now_add=True)

    SCOPE_PATH = "room__property__org_unit__path"
    MODULE = "HOUSEKEEPING"

    class Meta:
        ordering = ["-at", "-id"]

    def __str__(self):
        return f"{self.room}: {self.from_status} -> {self.to_status}"
