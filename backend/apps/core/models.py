"""
Building blocks shared by every StayHub table.

Every master table inherits from ``MasterModel``, which gives it the common
fields listed in the build plan: code, name, name_hi, is_active, valid_from,
valid_to and audit fields. Masters are never deleted once used; they are made
inactive instead.

Each master class also says two things about itself:

* ``EDIT_LEVEL``: the lowest level (highest number) that may edit it.
  1 = only State HQ (Super admin), 2 = Head office and above, 3 = Cluster and
  above, 4 = Property and above. Desk staff (level 5) never edit masters.
* ``SCOPE_PATH``: for per-property or per-cluster masters, the path from the
  model to the org unit's ``path`` field, for example
  ``"property__org_unit__path"``. Users only see rows inside their own part of
  the hierarchy. ``None`` means the master is global and everyone may read it.
* ``SUPER_ONLY = True``: only the Super admin may add or change rows, whatever
  the role rights say (used for govt room quotas).
"""

from django.conf import settings
from django.db import models


class Level(models.IntegerChoices):
    STATE_HQ = 1, "L1 State HQ"
    HEAD_OFFICE = 2, "L2 Head office"
    CLUSTER = 3, "L3 District / cluster"
    PROPERTY = 4, "L4 Guest house"
    DESK = 5, "L5 Desk staff"


class AuditModel(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, editable=False,
        on_delete=models.SET_NULL, related_name="+",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, editable=False,
        on_delete=models.SET_NULL, related_name="+",
    )

    class Meta:
        abstract = True


class ActiveModel(AuditModel):
    """Audit fields plus the active flag and validity dates (no code or name)."""

    is_active = models.BooleanField(default=True)
    valid_from = models.DateField(null=True, blank=True)
    valid_to = models.DateField(null=True, blank=True)

    EDIT_LEVEL = Level.STATE_HQ
    SCOPE_PATH: str | None = None
    MODULE = "MASTERS"

    class Meta:
        abstract = True


class MasterModel(ActiveModel):
    """A coded master: code + name (+ optional Hindi name)."""

    code = models.CharField(max_length=30, unique=True)
    name = models.CharField(max_length=200)
    name_hi = models.CharField("Name (Hindi)", max_length=200, blank=True)

    class Meta:
        abstract = True
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name
