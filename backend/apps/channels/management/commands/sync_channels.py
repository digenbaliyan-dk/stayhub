"""
Send waiting room and price updates to the booking sites.

    python manage.py sync_channels           what is waiting
    python manage.py sync_channels --all     compare every guest house (run once a night, after midnight)

On a live server run it every minute from the server's scheduler. It also clears old "update sent"
lines from the log; bookings and problems are kept.
"""

from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from ... import services as S
from ...models import ChannelListing, ChannelMessage
from ...providers import get_provider

KEEP_DAYS = 30


class Command(BaseCommand):
    help = "Send waiting room and price updates to the booking sites."

    def add_arguments(self, parser):
        parser.add_argument("--all", action="store_true", help="Compare every guest house, not only the waiting ones.")

    def handle(self, *args, **o):
        if get_provider() is None:
            self.stdout.write("No channel manager is connected; nothing to send.")
            return
        if o["all"]:
            S.touch(ChannelListing.objects.values_list("property", flat=True).distinct())
        r = S.process_queue()
        ChannelMessage.objects.filter(incoming=False, at__lt=timezone.now() - timedelta(days=KEEP_DAYS)) \
            .exclude(status=ChannelMessage.Status.FAILED).delete()
        self.stdout.write(f"Booking sites: {r['done']} guest houses up to date, {r['failed']} failed, "
                          f"{r['waiting']} waiting.")
