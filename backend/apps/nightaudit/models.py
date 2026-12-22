"""
Night audit: closing the business day of a guest house.

One ``DayClose`` row is the signed-off day: the cash count and a frozen copy of the day's figures.
After a day is closed, new money, charges and bills count on the next business day (see
``dates.py``), so the figures of a closed day never move.
"""

from __future__ import annotations

import builtins

from django.conf import settings
from django.core.serializers.json import DjangoJSONEncoder
from django.db import models
from django.db.models import Q

from apps.core.models import Level


class DayClose(models.Model):
    class Status(models.TextChoices):
        CLOSED = "CLOSED", "Closed"
        REOPENED = "REOPENED", "Reopened"

    property = models.ForeignKey("org.Property", on_delete=models.PROTECT, related_name="day_closes")
    date = models.DateField(db_index=True, help_text="The business day.")
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.CLOSED, db_index=True)

    opening_cash = models.DecimalField(max_digits=12, decimal_places=2, default=0,
                                       help_text="Cash left in the drawer when the last day was closed.")
    cash_net = models.DecimalField(max_digits=12, decimal_places=2, default=0,
                                   help_text="Cash received less cash paid out on the day.")
    expected_cash = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    counted_cash = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    difference = models.DecimalField(max_digits=12, decimal_places=2, default=0,
                                     help_text="Counted less expected: minus is short, plus is extra.")
    difference_reason = models.CharField(max_length=200, blank=True)
    notes_count = models.JSONField(default=dict, blank=True, help_text="Pieces counted per note, e.g. {'500': 12}.")
    deposited = models.DecimalField(max_digits=12, decimal_places=2, default=0,
                                    help_text="Cash taken out for the bank or handed over.")
    deposit_reference = models.CharField(max_length=80, blank=True)
    closing_cash = models.DecimalField(max_digits=12, decimal_places=2, default=0,
                                       help_text="Left in the drawer for the next day.")

    figures = models.JSONField(default=dict, encoder=DjangoJSONEncoder,
                               help_text="The day's figures as they were when it was closed.")
    note = models.CharField(max_length=500, blank=True)
    closed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    closed_at = models.DateTimeField()
    reopened_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="+")
    reopened_at = models.DateTimeField(null=True, blank=True)
    reopen_reason = models.CharField(max_length=200, blank=True)

    EDIT_LEVEL = Level.DESK
    SCOPE_PATH = "property__org_unit__path"
    MODULE = "NIGHTAUDIT"

    class Meta:
        ordering = ["-date", "-id"]
        constraints = [models.UniqueConstraint(fields=["property", "date"], condition=Q(status="CLOSED"),
                                               name="one_close_per_day")]
        verbose_name = "day close"

    def __str__(self):
        return f"{self.property.short_name} {self.date:%d %b %Y}"

    @builtins.property  # plain @property would mean the 'property' field above
    def number(self) -> str:
        return f"NA-{self.date:%Y%m%d}-{self.pk:05d}"
