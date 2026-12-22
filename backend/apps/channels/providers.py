"""
The link to the channel manager (the company that connects StayHub to MakeMyTrip, Booking.com and others).

No provider is chosen yet, so only TEST exists: it accepts every update and sends nothing out.
To connect a real one, write a class with the same ``push`` for the provider's API, add it to
``PROVIDERS``, and add an address that turns the provider's booking messages into the plain form
that ``services.receive`` takes. Its key belongs in an environment variable; put only the
variable's name in the Integration setting master (kind "OTA channel manager").
"""

from __future__ import annotations

from apps.system.models import IntegrationSetting


class Provider:
    code = ""
    name = ""
    # True: quick and local, so updates go out right after a change is saved.
    # A provider on the internet keeps False: updates wait for ``manage.py sync_channels``.
    instant = False

    def push(self, listing, updates: list[dict]) -> None:
        """
        Tell one booking site about one guest house. Raise an exception if the site did not accept it.
        Each update: {room_id, rate_id, from, to, rooms, price, min_nights, closed}; ``price`` is before GST.
        """
        raise NotImplementedError


class TestProvider(Provider):
    code = "TEST"
    name = "Test mode"
    instant = True

    def push(self, listing, updates):
        return None


PROVIDERS: dict[str, Provider] = {p.code: p for p in (TestProvider(),)}


def get_provider() -> Provider | None:
    row = IntegrationSetting.objects.filter(kind="channel_manager", is_active=True).first()
    return PROVIDERS.get(row.provider) if row else None
