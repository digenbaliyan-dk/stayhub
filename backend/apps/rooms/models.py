"""4. Rooms and facilities."""

from django.db import models

from apps.core.models import ActiveModel, Level, MasterModel
from apps.org.models import Property


class BedType(MasterModel):
    pass


class Amenity(MasterModel):
    icon = models.CharField(max_length=40, blank=True)
    type = models.CharField(max_length=10, choices=[("room", "Room"), ("property", "Property")], default="room")

    EDIT_LEVEL = Level.HEAD_OFFICE

    class Meta(MasterModel.Meta):
        verbose_name_plural = "amenities"


class RoomCategory(MasterModel):
    """Defined once for the state (SDX, FS, CTG, DLX, STD, DRM) so reports compare like with like."""

    short_name = models.CharField(max_length=40)
    description = models.CharField(max_length=200, blank=True)
    max_occupancy = models.PositiveSmallIntegerField(default=2)
    size_sqft = models.PositiveIntegerField(default=0)
    bed_setup = models.CharField(max_length=120, blank=True)
    sold_per_bed = models.BooleanField(default=False, help_text="True for dormitories.")
    display_order = models.PositiveSmallIntegerField(default=0)
    amenities = models.ManyToManyField(Amenity, blank=True)
    min_rate = models.DecimalField(max_digits=10, decimal_places=2, default=0, help_text="Guide rate, lower end")
    max_rate = models.DecimalField(max_digits=10, decimal_places=2, default=0, help_text="Guide rate, upper end")

    EDIT_LEVEL = Level.HEAD_OFFICE

    class Meta(MasterModel.Meta):
        ordering = ["display_order"]
        verbose_name_plural = "room categories"


class PropertyRoomCategory(ActiveModel):
    """
    How many rooms (or dorm beds) of each category a property has.

    ``count`` is worked out from the Room rows (see ``refresh_inventory``), so the
    number on screens always matches the rooms that really exist. Add or switch off
    rooms to change it.
    """

    property = models.ForeignKey(Property, on_delete=models.PROTECT, related_name="room_categories")
    room_category = models.ForeignKey(RoomCategory, on_delete=models.PROTECT)
    count = models.PositiveIntegerField(help_text="Rooms, or beds for a dormitory.")
    extra_features = models.CharField(max_length=200, blank=True)
    sell_online = models.BooleanField(default=True)

    EDIT_LEVEL = Level.HEAD_OFFICE
    SCOPE_PATH = "property__org_unit__path"
    MODULE = "PROPERTIES"
    READ_ONLY_FIELDS = ("count",)

    class Meta:
        unique_together = [("property", "room_category")]
        ordering = ["property__name", "room_category__display_order"]
        verbose_name_plural = "property room categories"

    def __str__(self):
        return f"{self.property.short_name}: {self.room_category.short_name} x {self.count}"


class BlockFloor(ActiveModel):
    property = models.ForeignKey(Property, on_delete=models.PROTECT, related_name="blocks")
    block_name = models.CharField(max_length=60)
    floor_no = models.SmallIntegerField(default=0)

    EDIT_LEVEL = Level.PROPERTY
    SCOPE_PATH = "property__org_unit__path"
    MODULE = "PROPERTIES"

    class Meta:
        verbose_name = "block and floor"

    def __str__(self):
        return f"{self.property.short_name} / {self.block_name} / floor {self.floor_no}"


class RoomStatus(MasterModel):
    colour = models.CharField(max_length=9, default="#1565f5")

    class Meta(MasterModel.Meta):
        verbose_name_plural = "room statuses"


class Room(ActiveModel):
    property = models.ForeignKey(Property, on_delete=models.PROTECT, related_name="rooms")
    room_no = models.CharField(max_length=10)
    category = models.ForeignKey(RoomCategory, on_delete=models.PROTECT)
    block = models.ForeignKey(BlockFloor, null=True, blank=True, on_delete=models.SET_NULL)
    beds = models.PositiveSmallIntegerField(default=1)
    is_accessible = models.BooleanField(default=False)
    is_smoking = models.BooleanField(default=False)
    connecting_room = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL)
    status = models.ForeignKey(RoomStatus, null=True, blank=True, on_delete=models.PROTECT)

    EDIT_LEVEL = Level.PROPERTY
    SCOPE_PATH = "property__org_unit__path"
    MODULE = "PROPERTIES"

    class Meta:
        unique_together = [("property", "room_no")]
        ordering = ["property__name", "room_no"]

    def __str__(self):
        return f"{self.property.short_name} #{self.room_no}"


def refresh_inventory(property_id: int) -> None:
    """
    Recount a guest house's sellable inventory per room category from its active rooms.

    A dormitory is sold per bed, so it counts beds; every other category counts rooms.
    Called automatically whenever a room is added, changed or switched off.
    """
    from django.db.models import Count, Sum

    totals = {
        row["category"]: row
        for row in Room.objects.filter(property_id=property_id, is_active=True)
        .values("category").annotate(rooms=Count("id"), beds=Sum("beds"))
    }
    existing = {p.room_category_id: p for p in PropertyRoomCategory.objects.filter(property_id=property_id)}
    for cat in RoomCategory.objects.filter(pk__in=set(totals) | set(existing)):
        row = totals.get(cat.pk)
        count = (row["beds"] if cat.sold_per_bed else row["rooms"]) if row else 0
        prc = existing.get(cat.pk)
        if prc is None:
            PropertyRoomCategory.objects.create(property_id=property_id, room_category=cat, count=count)
        elif prc.count != count or prc.is_active != (count > 0):
            prc.count, prc.is_active = count, count > 0
            prc.save(update_fields=["count", "is_active", "updated_at"])


class OutOfOrderReason(MasterModel):
    needs_ticket = models.BooleanField(default=True)

    EDIT_LEVEL = Level.HEAD_OFFICE


class HousekeepingTaskType(MasterModel):
    """The one operations master needed in the first release."""

    standard_minutes = models.PositiveSmallIntegerField(default=20)

    EDIT_LEVEL = Level.HEAD_OFFICE
    MODULE = "HOUSEKEEPING"


class LinenItem(MasterModel):
    """Linen and guest amenities that housekeeping counts: bedsheets, towels, soap, water bottles..."""

    kind = models.CharField(max_length=10, choices=[("linen", "Linen (washed and reused)"),
                                                    ("amenity", "Amenity (used up)")], default="linen")
    unit = models.CharField(max_length=20, default="piece")
    per_room = models.PositiveSmallIntegerField(default=0, help_text="Usual number put in a room at each clean.")

    EDIT_LEVEL = Level.HEAD_OFFICE
    MODULE = "HOUSEKEEPING"

    class Meta(MasterModel.Meta):
        verbose_name = "linen or amenity item"
