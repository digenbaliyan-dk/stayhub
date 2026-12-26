"""
Reports are worked out when they are opened, so they need no tables. What is kept is the list of
files handed to Tally and to the state accounts system: who made which file for which days. It is
how StayHub warns before the same days go into the books twice.
"""

from __future__ import annotations

from django.conf import settings
from django.db import models

from apps.core.models import Level


class AccountingExport(models.Model):
    class System(models.TextChoices):
        TALLY = "TALLY", "Tally"
        STATE = "STATE", "State accounts system"

    system = models.CharField(max_length=5, choices=System.choices)
    org_unit = models.ForeignKey("org.OrgUnit", on_delete=models.PROTECT, related_name="+",
                                 help_text="The part of the organisation in the file.")
    date_from = models.DateField()
    date_to = models.DateField()
    vouchers = models.PositiveIntegerField()
    total = models.DecimalField(max_digits=16, decimal_places=2, help_text="Sum of the debits (equals the credits).")
    digest = models.CharField(max_length=64, help_text="Fingerprint of the entries, to see if they changed later.")
    file_name = models.CharField(max_length=120)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    EDIT_LEVEL = Level.HEAD_OFFICE
    SCOPE_PATH = "org_unit__path"
    MODULE = "ACCOUNTS"

    class Meta:
        ordering = ["-created_at", "-id"]
        verbose_name = "accounting export"

    def __str__(self):
        return self.file_name
