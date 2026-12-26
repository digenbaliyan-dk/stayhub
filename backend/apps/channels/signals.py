"""Anything that changes rooms or prices of a guest house tells the booking sites (see services.touch)."""

from django.db.models.signals import post_save
from django.dispatch import receiver


@receiver(post_save)
def rooms_or_prices_changed(sender, instance, raw=False, **kwargs):
    # Rate changes, meal prices, markups and rules call touch() themselves: they cover many guest houses.
    if raw or sender._meta.label not in WATCHED:
        return
    from .services import touch

    touch([instance.pk if sender._meta.label == "org.Property" else instance.property_id])


WATCHED = {"bookings.Booking", "bookings.GovtQuota", "housekeeping.MaintenanceTicket", "nightaudit.DayClose",
           "org.Property", "rooms.PropertyRoomCategory", "tariffs.Tariff", "tariffs.MealPlanOverride",
           "sales_channels.ChannelMapping", "sales_channels.ChannelListing"}
