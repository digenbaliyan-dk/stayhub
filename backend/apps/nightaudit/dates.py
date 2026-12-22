"""
The business date: which day money, charges and bills count on.

A hotel day does not end at midnight. It ends when the night audit closes it:

* A guest house that has never run a night audit uses the calendar date.
* After day D is closed, everything counts on D + 1, even if it is still the evening of D.
* If D is not closed yet, entries after midnight still count on D, until the cut-off time (6 am).
  From then on they count on the new calendar day, so a forgotten audit never mixes two days' money.
  The forgotten day stays open and is closed later with its own figures.

Two times can be changed under General settings: ``night_audit_cutoff`` (06:00) and
``night_audit_from`` (21:00, the earliest a day can be closed on the day itself).

GST invoices keep the real calendar date on them, whatever the business date is.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta

from django.db.models import Max
from django.utils import timezone

from apps.system.models import GeneralSetting

from .models import DayClose

ONE = timedelta(days=1)
DEFAULTS = {"night_audit_cutoff": time(6), "night_audit_from": time(21)}


def now() -> datetime:
    """Local time now. The tests replace this to try different hours."""
    return timezone.localtime()


def setting(key: str) -> time:
    value = GeneralSetting.objects.filter(key=key, is_active=True).values_list("value", flat=True).first()
    try:
        return time.fromisoformat(value.strip()) if value else DEFAULTS[key]
    except ValueError:
        return DEFAULTS[key]


def hotel_night(at: datetime | None = None) -> date:
    """The night guests are arriving for: before the morning cut-off it is still last night."""
    at = at or now()
    return at.date() - ONE if at.time() < setting("night_audit_cutoff") else at.date()


def last_closed(prop) -> date | None:
    return DayClose.objects.filter(property=prop, status=DayClose.Status.CLOSED).aggregate(d=Max("date"))["d"]


def business_date(prop, at: datetime | None = None) -> date:
    at = at or now()
    today = at.date()
    last = last_closed(prop)
    if last is None:
        return today
    if last >= today:
        return last + ONE
    return max(last + ONE, hotel_night(at))


def posting_date(prop) -> date:
    """
    The business date for a new entry. Waits for a night audit that is closing the day at this
    moment, so no entry can slip into a day after its figures are frozen. Call inside a transaction.
    """
    lock_day(prop)
    return business_date(prop)


def lock_day(prop) -> None:
    # Entries and the closing both lock the latest close of the guest house.
    list(DayClose.objects.select_for_update().filter(property=prop, status=DayClose.Status.CLOSED)
         .order_by("-date").values_list("pk")[:1])


def may_close(day: date, at: datetime | None = None) -> bool:
    """A past day any time; today only from the evening."""
    at = at or now()
    return day < at.date() or (day == at.date() and at.time() >= setting("night_audit_from"))
