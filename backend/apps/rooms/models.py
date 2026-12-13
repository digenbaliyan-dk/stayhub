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
    """How many rooms (or dorm beds) of each category a property has."""

    property = models.ForeignKey(Property, on_delete=models.PROTECT, related_name="room_categories")
    room_category = models.ForeignKey(RoomCategory, on_delete=models.PROTECT)
    count = models.PositiveIntegerField(help_text="Rooms, or beds for a dormitory.")
    extra_features = models.CharField(max_length=200, blank=True)
    sell_online = models.BooleanField(default=True)

    EDIT_LEVEL = Level.HEAD_OFFICE
    SCOPE_PATH = "property__org_unit__path"
    MODULE = "PROPERTIES"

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


class OutOfOrderReason(MasterModel):
    needs_ticket = models.BooleanField(default=True)

    EDIT_LEVEL = Level.HEAD_OFFICE


class HousekeepingTaskType(MasterModel):
    """The one operations master needed in the first release."""

    standard_minutes = models.PositiveSmallIntegerField(default=20)

    EDIT_LEVEL = Level.HEAD_OFFICE
    MODULE = "HOUSEKEEPING"
