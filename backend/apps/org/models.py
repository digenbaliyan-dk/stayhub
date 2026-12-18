"""
2. Organisation hierarchy: the tree every access rule hangs on.

    L1 State HQ  >  L2 Head office  >  L3 District / cluster  >  L4 Guest house
    (L5 Desk staff are users attached to a guest house; they own no unit.)

``OrgUnit.path`` is a dotted list of codes from the root, for example
``uk.kmvn.nainital.sukhatal``. It is rebuilt automatically when a unit is
saved, so a user's scope is simply "units whose path starts with mine".
"""

from django.core.exceptions import ValidationError
from django.db import models

from apps.core.models import ActiveModel, Level, MasterModel
from apps.geography.models import District


class OrgLevel(ActiveModel):
    level_no = models.PositiveSmallIntegerField(choices=Level.choices, unique=True)
    name = models.CharField(max_length=60)
    can_own_data = models.BooleanField(default=True)

    class Meta:
        ordering = ["level_no"]

    def __str__(self):
        return f"L{self.level_no} {self.name}"


class OrgUnit(MasterModel):
    level = models.PositiveSmallIntegerField(choices=[c for c in Level.choices if c[0] < 5])
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="children")
    path = models.CharField(max_length=255, unique=True, editable=False, db_index=True)
    head_user = models.ForeignKey(
        "users.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="heads_units"
    )

    SCOPE_PATH = "path"

    class Meta(MasterModel.Meta):
        ordering = ["path"]

    def __str__(self):
        return f"{self.name} ({self.get_level_display()})"

    def clean(self):
        if self.level == Level.STATE_HQ and self.parent_id:
            raise ValidationError("The State HQ unit has no parent.")
        if self.level > Level.STATE_HQ:
            if not self.parent:
                raise ValidationError("Choose the parent unit.")
            if self.parent.level != self.level - 1:
                raise ValidationError("The parent must be exactly one level above.")

    def save(self, *args, **kwargs):
        slug = self.code.lower().replace(".", "-").replace(" ", "-")
        old_path = None
        if self.pk:
            old_path = OrgUnit.objects.filter(pk=self.pk).values_list("path", flat=True).first()
        self.path = f"{self.parent.path}.{slug}" if self.parent_id else slug
        super().save(*args, **kwargs)
        if old_path and old_path != self.path:
            for child in self.children.all():
                child.save()


class Cluster(ActiveModel):
    org_unit = models.OneToOneField(OrgUnit, on_delete=models.PROTECT, limit_choices_to={"level": Level.CLUSTER})
    districts = models.ManyToManyField(District, blank=True, related_name="clusters")
    manager = models.ForeignKey("users.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    govt_quota_pool = models.PositiveIntegerField(default=0, help_text="Rooms per night pooled for govt allotment.")
    group_by = models.CharField(max_length=10, choices=[("location", "By location"), ("manager", "By manager")],
                                default="location")

    EDIT_LEVEL = Level.HEAD_OFFICE
    SCOPE_PATH = "org_unit__path"

    class Meta:
        ordering = ["org_unit__name"]

    def __str__(self):
        return self.org_unit.name


class Property(ActiveModel):
    """A guest house / tourist rest house (TRH)."""

    org_unit = models.OneToOneField(OrgUnit, on_delete=models.PROTECT, limit_choices_to={"level": Level.PROPERTY})
    name = models.CharField(max_length=200)
    short_name = models.CharField(max_length=80)
    cluster = models.ForeignKey(Cluster, on_delete=models.PROTECT, related_name="properties")
    district = models.ForeignKey(District, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    address = models.TextField(blank=True)
    latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    phone = models.CharField(max_length=20, blank=True)
    email = models.EmailField(blank=True)
    gstin = models.CharField("GSTIN", max_length=15, blank=True)
    check_in_time = models.TimeField(default="12:00")
    check_out_time = models.TimeField(default="11:00")
    open_for_booking = models.BooleanField(default=True)
    seasonal_closure = models.CharField(max_length=200, blank=True, help_text="e.g. 15 Dec to 15 Feb")
    description = models.TextField(blank=True)
    photo = models.ImageField(upload_to="properties/", null=True, blank=True)

    EDIT_LEVEL = Level.PROPERTY  # L4 may edit contact and photos of their own property
    CREATE_LEVEL = Level.HEAD_OFFICE  # only head office adds a guest house
    # ...but only head office may rename it, move it, change its GSTIN or open / close it.
    FIELD_EDIT_LEVELS = {
        "org_unit": Level.HEAD_OFFICE, "name": Level.HEAD_OFFICE, "short_name": Level.HEAD_OFFICE,
        "cluster": Level.HEAD_OFFICE, "district": Level.HEAD_OFFICE, "gstin": Level.HEAD_OFFICE,
        "open_for_booking": Level.HEAD_OFFICE, "is_active": Level.HEAD_OFFICE,
    }
    MODULE = "PROPERTIES"
    SCOPE_PATH = "org_unit__path"

    class Meta:
        ordering = ["name"]
        verbose_name = "property (guest house)"
        verbose_name_plural = "properties (guest houses)"

    def __str__(self):
        return self.name

    def clean(self):
        if self.org_unit_id and self.org_unit.level != Level.PROPERTY:
            raise ValidationError({"org_unit": "A guest house needs a level 4 (guest house) unit."})

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        # Keep the access tree in step: the guest house's unit sits under its cluster's unit,
        # so moving a guest house to another cluster moves who can see it.
        unit = self.org_unit
        changed = False
        if self.cluster_id and unit.parent_id != self.cluster.org_unit_id:
            unit.parent_id = self.cluster.org_unit_id
            changed = True
        if unit.name != self.name:
            unit.name = self.name
            changed = True
        if unit.is_active != self.is_active:
            unit.is_active = self.is_active
            changed = True
        if changed:
            unit.save()


class Department(MasterModel):
    """Internal departments such as Reservations, Accounts, Protocol."""


class FinancialYear(MasterModel):
    start_date = models.DateField()
    end_date = models.DateField()
    is_open = models.BooleanField(default=True)

    EDIT_LEVEL = Level.HEAD_OFFICE

    class Meta(MasterModel.Meta):
        ordering = ["-start_date"]


class HolidayDate(ActiveModel):
    date = models.DateField()
    name = models.CharField(max_length=120)
    is_peak = models.BooleanField(default=False)
    clusters = models.ManyToManyField(Cluster, blank=True, help_text="Leave empty for all clusters.")

    EDIT_LEVEL = Level.HEAD_OFFICE

    class Meta:
        ordering = ["date"]
        verbose_name = "holiday and peak date"

    def __str__(self):
        return f"{self.date:%d %b %Y} {self.name}"
