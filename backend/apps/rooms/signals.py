"""Keep each guest house's room-category counts in step with its rooms."""

from django.db.models.signals import post_save
from django.dispatch import receiver

from .models import Room, refresh_inventory


@receiver(post_save, sender=Room)
def room_saved(sender, instance, raw=False, **kwargs):
    if not raw:
        refresh_inventory(instance.property_id)
