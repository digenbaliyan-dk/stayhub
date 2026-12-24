"""
10. System settings and integrations, owned by the Super admin.

Secrets such as API keys live in a vault or environment variable; these tables
only store a reference to them.
"""

import re

from django.core.exceptions import ValidationError
from django.db import models

from apps.core.models import ActiveModel, MasterModel


def check_key_name(value: str) -> None:
    """A key itself must never be saved here, only the name it has on the server."""
    if value and not re.fullmatch(r"[A-Z][A-Z0-9_]*", value):
        raise ValidationError({"key_reference": "Write only the name of the key, in capitals, e.g. SMS_API_KEY. Do not paste "
                                                "the key itself: it goes into the .env file on the server."})


class OrganisationProfile(ActiveModel):
    legal_name = models.CharField(max_length=200)
    head_office_address = models.TextField(blank=True)
    gstin = models.CharField("GSTIN", max_length=15, blank=True)
    pan = models.CharField("PAN", max_length=10, blank=True)
    logo = models.ImageField(upload_to="branding/", null=True, blank=True)
    invoice_footer = models.CharField(max_length=200, blank=True)

    MODULE = "SUPERADMIN"
    ONE_ROW = True  # changed, never added to

    def __str__(self):
        return self.legal_name


class GeneralSetting(ActiveModel):
    key = models.CharField(max_length=80, unique=True)
    value = models.CharField(max_length=500)
    value_type = models.CharField(max_length=10, choices=[("str", "Text"), ("int", "Number"), ("bool", "Yes/No"),
                                                          ("time", "Time")], default="str")
    description = models.CharField(max_length=200, blank=True)
    property_overridable = models.BooleanField(default=False)

    MODULE = "SUPERADMIN"

    class Meta:
        ordering = ["key"]

    def __str__(self):
        return self.key


class IntegrationSetting(ActiveModel):
    """SMS, WhatsApp, email and accounting-export connections."""

    KINDS = [("sms", "SMS provider"), ("whatsapp", "WhatsApp provider"), ("email", "Email (SMTP)"),
             ("tally", "Tally export"), ("state_accounts", "State accounts system export"),
             ("channel_manager", "OTA channel manager")]

    kind = models.CharField(max_length=20, choices=KINDS, unique=True)
    provider = models.CharField(max_length=80, blank=True)
    sender_id = models.CharField(max_length=40, blank=True, help_text="SMS sender id, WhatsApp number or from address")
    endpoint = models.CharField(max_length=200, blank=True, help_text="Host or URL")
    dlt_entity_id = models.CharField("DLT entity id", max_length=40, blank=True)
    key_reference = models.CharField(max_length=120, blank=True, help_text="Name of the secret in the vault.")

    MODULE = "SUPERADMIN"

    def __str__(self):
        return self.get_kind_display()

    def clean(self):
        check_key_name(self.key_reference)


class DocumentTemplate(MasterModel):
    TYPES = [("invoice", "Invoice"), ("receipt", "Receipt"), ("allotment", "Allotment letter"),
             ("grc", "GRC"), ("form_b", "Form B"), ("form_c", "Form C draft")]

    type = models.CharField(max_length=20, choices=TYPES)
    language = models.CharField(max_length=10, default="en")
    layout = models.TextField(blank=True, help_text="HTML template")

    MODULE = "SUPERADMIN"


class ActivityLog(models.Model):
    """Who changed what. Written by activity.py; nobody can change or delete a line."""

    at = models.DateTimeField(auto_now_add=True, db_index=True)
    user = models.ForeignKey("users.User", null=True, on_delete=models.SET_NULL, related_name="+")
    who = models.CharField(max_length=160)  # the name and login at that time
    area = models.CharField(max_length=40, db_index=True)
    text = models.CharField(max_length=300)
    changes = models.JSONField(default=list)  # [{"field", "old", "new"}]
    ip = models.GenericIPAddressField(null=True)

    MODULE = "SUPERADMIN"

    class Meta:
        ordering = ["-id"]
        verbose_name = "activity log line"
        verbose_name_plural = "activity log"

    def __str__(self):
        return self.text

    def save(self, *args, **kwargs):
        if self.pk:
            raise ValidationError("The activity log cannot be changed.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("The activity log cannot be deleted.")
