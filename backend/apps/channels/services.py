"""
Booking sites (OTAs): what they are told, and the bookings they send.

Sending. Whenever something changes a guest house's rooms or prices, ``touch`` marks it as waiting.
``sync_property`` then works out rooms, price and rules for every mapped room and night, compares
with what each site was last told (ChannelSent) and sends only the differences. Because it always
compares the full picture, a missed or repeated update repairs itself.

Receiving. ``receive`` takes a booking, change or cancellation and puts it in the bookings of the
right guest house. The site has already sold the room, so a booking is never refused for being full:
it is taken and marked "needs attention". A message that cannot be read (e.g. an unknown room code)
is kept as failed and can be tried again once the mapping is right.
"""

from __future__ import annotations

import logging
import time
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.bookings import services as BS
from apps.bookings.guests import block_of, block_text
from apps.bookings.guests import find as find_guest
from apps.bookings.models import Booking, BookingRoom, Guest
from apps.finance.models import PaymentMode
from apps.guests.models import GuestCategory
from apps.nightaudit.dates import hotel_night
from apps.org.models import Property
from apps.rooms.models import RoomCategory
from apps.tariffs.models import CancellationReason
from apps.tariffs.services import RateBook, meal_price, path_and_above, round10

from .models import (BookingSource, ChannelListing, ChannelMapping, ChannelMarkup, ChannelMessage, ChannelRule,
                     ChannelSent, ChannelSync)
from .providers import get_provider

logger = logging.getLogger(__name__)
ONE = timedelta(days=1)
ZERO = Decimal(0)
MAX_WINDOW = 365
STUCK = timedelta(minutes=10)
ST = Booking.Status
MS = ChannelMessage.Status


# What the sites should show ---------------------------------------------------------------------------

def window(prop, today: date) -> tuple[date, date]:
    rule = BS.booking_rule(prop)
    return today, today + timedelta(days=min(MAX_WINDOW, rule.advance_window_days if rule else 180) + 1)


def included_guests(cat) -> int:
    """The site's price with meals covers this many people per room."""
    return 1 if cat.sold_per_bed else min(2, cat.max_occupancy)


def site_price(room_rate: Decimal, markup: Decimal, meal: Decimal, cat) -> Decimal:
    """Price per room and night on a booking site, before GST."""
    return round10(room_rate * (100 + markup) / 100) + meal * included_guests(cat)


def desired(prop, mappings, today: date) -> dict[int, dict[date, tuple]]:
    """{mapping id: {night: (rooms, price, minimum nights, closed)}} as it should be on the sites now."""
    start, end = window(prop, today)
    nights = BS.nights_between(start, end)
    book, free = RateBook(prop, start, end), BS.free_by_night(prop, start, end, today=today)
    public = GuestCategory.objects.filter(code="PUBLIC").first() or \
        GuestCategory.objects.filter(tariff_basis="public").first()
    marks = dict(ChannelMarkup.objects.values_list("channel", "markup_percent"))
    listed = {x.channel_id: x.is_on for x in ChannelListing.objects.filter(property=prop)}
    rules = list(ChannelRule.objects.filter(is_active=True, org_unit__path__in=path_and_above(prop.org_unit.path),
                                            start_date__lt=end, end_date__gte=start))
    rates: dict[int, dict[date, Decimal]] = {}
    meals: dict[tuple, tuple] = {}
    out = {}
    for m in mappings:
        cat = m.room_category
        if cat.pk not in rates:
            rates[cat.pk] = {n: r.rate for n in nights if (r := book.night(cat.pk, public, "public", n)) is not None}
        key = (cat.pk, m.meal_plan_id)
        if key not in meals:
            meals[key] = meal_price(prop, m.meal_plan, {cat.pk: 1})
        meal, offered = meals[key]
        on = (m.is_active and m.sync_on and offered and prop.is_active and prop.open_for_booking
              and m.channel.is_active and m.channel.selling and listed.get(m.channel_id, False))
        mine = [r for r in rules if r.channel_id in (None, m.channel_id) and r.room_category_id in (None, cat.pk)]
        markup = marks.get(m.channel_id, ZERO)
        plan = {}
        for n in nights:
            rate = rates[cat.pk].get(n)
            left, kept = free.get(cat.pk, {}).get(n, (0, 0))
            rooms, least, closed = max(0, left - kept), 1, not on or rate is None
            for r in mine:
                if r.start_date <= n <= r.end_date:
                    if r.kind == "CLOSE":
                        closed = True
                    elif r.kind == "MIN":
                        least = max(least, r.value)
                    else:
                        rooms = min(rooms, max(0, left - kept - r.value))
            price = site_price(rate, markup, meal, cat) if rate is not None else ZERO
            plan[n] = (0 if closed else rooms, str(price.quantize(Decimal("0.01"))), least, closed)
        out[m.pk] = plan
    return out


def to_ranges(plan: dict[date, tuple]) -> list[list]:
    """Join equal neighbouring nights: [[first, last, rooms, price, minimum nights, closed], ...]."""
    out: list[list] = []
    last = None
    for n in sorted(plan):
        if out and last == n - ONE and out[-1][2:] == list(plan[n]):
            out[-1][1] = n.isoformat()
        else:
            out.append([n.isoformat(), n.isoformat(), *plan[n]])
        last = n
    return out


def from_ranges(ranges: list[list]) -> dict[date, tuple]:
    out = {}
    for first, last, *rest in ranges:
        n, end = date.fromisoformat(first), date.fromisoformat(last)
        while n <= end:
            out[n] = tuple(rest)
            n += ONE
    return out


# Sending --------------------------------------------------------------------------------------------------

def touch(property_ids) -> None:
    """Rooms or prices of these guest houses may have changed: update the booking sites after this is saved."""
    provider = get_provider()
    if provider is None:
        return
    ids = set(ChannelListing.objects.filter(property__in=set(property_ids)).values_list("property", flat=True))
    if not ids:
        return
    ChannelSync.objects.bulk_create([ChannelSync(property_id=i) for i in ids], ignore_conflicts=True)
    ChannelSync.objects.filter(property__in=ids).update(queued_at=timezone.now())
    if len(ids) == 1 and provider.instant:
        transaction.on_commit(lambda pid=next(iter(ids)): sync_property(pid))


def sync_property(property_id: int) -> bool:
    """Send what changed at one guest house. Never raises: a failure is kept and tried again later."""
    provider = get_provider()
    if provider is None:
        return False
    now = timezone.now()
    claimed = ChannelSync.objects.filter(property=property_id, queued_at__isnull=False) \
        .filter(Q(running_since=None) | Q(running_since__lt=now - STUCK)) \
        .update(queued_at=None, running_since=now)
    if not claimed:
        return True  # nothing waiting, or another run has it
    errors = []
    try:
        errors = _send(property_id, provider)
    except Exception as e:  # a booking or a rate change is already saved; it must not fail because of a site
        logger.exception("Booking site update failed for guest house %s", property_id)
        errors = [str(e) or type(e).__name__]
    done = {"running_since": None, "error": "; ".join(errors)[:300]}
    if errors:
        done["queued_at"] = timezone.now()
    else:
        done["last_ok"] = timezone.now()
    ChannelSync.objects.filter(property=property_id).update(**done)
    return not errors


def _send(property_id, provider) -> list[str]:
    prop = Property.objects.select_related("org_unit").get(pk=property_id)
    today = timezone.localdate()
    mappings = list(ChannelMapping.objects.filter(property=prop).filter(Q(is_active=True) | Q(sent__isnull=False))
                    .select_related("channel", "room_category", "meal_plan", "sent"))
    want = desired(prop, mappings, today)
    listings = {x.channel_id: x for x in ChannelListing.objects.filter(property=prop).select_related("channel")}
    by_channel = defaultdict(list)
    for m in mappings:
        by_channel[m.channel_id].append(m)
    errors = []
    for channel_id, rows in by_channel.items():
        listing = listings.get(channel_id)
        if listing is None:
            continue
        updates, changed, nights = [], [], set()
        for m in rows:
            before = from_ranges(m.sent.ranges) if hasattr(m, "sent") else {}
            diff = {n: v for n, v in want[m.pk].items() if before.get(n) != v}
            if not diff:
                continue
            changed.append(m)
            nights |= set(diff)
            for first, last, rooms, price, least, closed in to_ranges(diff):
                updates.append({"room_id": m.ota_room_id, "rate_id": m.ota_rate_id, "from": first, "to": last,
                                "rooms": rooms, "price": price, "min_nights": least, "closed": closed})
        if not updates:
            continue
        what = f"{len(changed)} room and meal plan{'s' if len(changed) > 1 else ''}, {len(nights)} " \
               f"night{'s' if len(nights) > 1 else ''} from {min(nights):%d %b}"
        note = {"incoming": False, "kind": "UPDATE", "channel_id": channel_id, "property": prop,
                "payload": {"hotel_code": listing.hotel_code, "updates": updates[:200], "total": len(updates)}}
        try:
            provider.push(listing, updates)
        except Exception as e:
            logger.warning("%s did not take the update for %s: %s", listing.channel, prop, e)
            why = f"{listing.channel.name}: {e}"[:300]
            errors.append(why)
            last = ChannelMessage.objects.filter(incoming=False, channel=channel_id, property=prop).first()
            if last and last.status == MS.FAILED:  # one line per breakdown, not one per try
                ChannelMessage.objects.filter(pk=last.pk).update(at=timezone.now(), text=why, payload=note["payload"])
            else:
                ChannelMessage.objects.create(**note, status=MS.FAILED, text=why)
            continue
        with transaction.atomic():
            for m in changed:
                if m.is_active:
                    ChannelSent.objects.update_or_create(mapping=m, defaults={"ranges": to_ranges(want[m.pk]),
                                                                              "sent_at": timezone.now()})
                else:  # the site was told it is closed; forget it
                    ChannelSent.objects.filter(mapping=m).delete()
            ChannelMessage.objects.filter(incoming=False, channel=channel_id, property=prop, status=MS.FAILED) \
                .update(status=MS.HANDLED)
            ChannelMessage.objects.create(**note, text=what)
    return errors


def process_queue(seconds: float | None = None, properties=None) -> dict:
    """Send for every waiting guest house, for at most ``seconds``. A failing one is tried once per call."""
    began, done, failed = time.monotonic(), 0, 0
    qs = ChannelSync.objects.filter(queued_at__isnull=False)
    if properties is not None:
        qs = qs.filter(property__in=properties)
    for pid in list(qs.order_by("queued_at").values_list("property", flat=True)):
        if seconds is not None and time.monotonic() - began > seconds:
            break
        if sync_property(pid):
            done += 1
        else:
            failed += 1
    return {"done": done, "failed": failed, "waiting": qs.count()}


# Receiving --------------------------------------------------------------------------------------------------

class Unreadable(Exception):
    """The message cannot be turned into a booking; the text says why."""


def receive(msg: dict, user=None, retry_of: ChannelMessage | None = None) -> ChannelMessage:
    """
    Take one message from a booking site. Safe to repeat: the same booking is never made twice.

    {type: NEW | MODIFY | CANCEL, channel: "MMT", hotel_code, ref, check_in, check_out, adults, children,
     guest: {name, phone, email, city}, special_requests, refund (CANCEL, optional),
     rooms: [{room_id, rate_id, nights: [{date, price}]}]}      prices per room and night, before GST
    """
    kind = msg.get("type") if msg.get("type") in ("NEW", "MODIFY", "CANCEL") else "NEW"
    log = retry_of or ChannelMessage(incoming=True, kind=kind, payload=msg, ref=str(msg.get("ref") or "")[:60])
    log.channel = BookingSource.objects.filter(code=msg.get("channel"), channel_type="ota").first()
    listing = ChannelListing.objects.filter(channel=log.channel, hotel_code=str(msg.get("hotel_code") or "")) \
        .select_related("property__org_unit").first() if log.channel else None
    log.property = listing.property if listing else None
    notes: list[str] = []
    try:
        with transaction.atomic():
            if log.channel is None:
                raise Unreadable(f"Unknown booking site {msg.get('channel')!r}.")
            if not log.ref:
                raise Unreadable("The site sent no booking reference.")
            if listing is None:
                raise Unreadable(f"No guest house has the hotel code {msg.get('hotel_code')!r} on {log.channel.name}.")
            Property.objects.select_for_update().filter(pk=listing.property_id).first()  # one sale at a time
            b = Booking.objects.filter(source=log.channel, ota_ref=log.ref).exclude(status=ST.REJECTED) \
                .order_by("-from_channel", "-id").first()
            if b and b.property_id != listing.property_id:
                raise Unreadable(f"{b.booking_no} already has this reference at {b.property.short_name}.")
            if kind == "CANCEL":
                b = _cancel(b, msg, user, notes)
            elif b is None:
                b = _new(listing, msg, log.ref, user, notes)
            elif kind == "NEW":
                if not b.from_channel:
                    notes.append(f"{b.booking_no} was already entered by hand with this reference. Check its price "
                                 "and dates.")
            else:
                b = _modify(b, listing, msg, user, notes)
            log.booking = b
        log.status = MS.ATTENTION if notes else MS.OK
        log.text = " ".join(notes)[:500]
    except Unreadable as e:
        log.status, log.text, log.booking = MS.FAILED, str(e)[:500], None
    except Exception as e:  # keep the message: a paid booking must never be lost
        logger.exception("Booking site message failed")
        log.status, log.text, log.booking = MS.FAILED, f"Could not be saved: {e}"[:500], None
    log.save()
    return log


def _date(msg, key) -> date:
    try:
        return date.fromisoformat(str(msg.get(key)))
    except ValueError:
        raise Unreadable(f"The date {key.replace('_', '-')} is missing or wrong.")


def _number(value, least: int, most: int, default: int) -> int:
    try:
        return max(least, min(most, int(value)))
    except (TypeError, ValueError):
        return default


def _read_stay(listing, msg, notes) -> dict:
    """Dates, rooms and prices of the message, in StayHub's terms."""
    ci, co = _date(msg, "check_in"), _date(msg, "check_out")
    if not ci < co <= ci + timedelta(days=90):
        raise Unreadable("Check-out must be after check-in, at most 90 nights.")
    nights = BS.nights_between(ci, co)
    prop = listing.property
    rows = []
    for r in msg.get("rooms") or []:
        m = ChannelMapping.objects.filter(channel=listing.channel, property=prop, ota_room_id=str(r.get("room_id")),
                                          ota_rate_id=str(r.get("rate_id")), is_active=True) \
            .select_related("room_category", "meal_plan").first()
        if m is None:
            raise Unreadable(f"No room is mapped to code {r.get('room_id')} / {r.get('rate_id')} at "
                             f"{prop.short_name}. Add it under Room mapping, then try again.")
        try:
            prices = {date.fromisoformat(n["date"]): BS.money(n["price"]) for n in r["nights"]}
        except (KeyError, TypeError, ValueError, ArithmeticError):
            raise Unreadable("A night's price is missing or wrong.")
        if set(prices) != set(nights) or any(not p.is_finite() or p < 0 for p in prices.values()):
            raise Unreadable("The prices do not match the nights of the stay.")
        rows.append((m, prices))
    if not rows:
        raise Unreadable("The booking has no rooms.")
    adults = _number(msg.get("adults"), 1, 200, 1)
    children = _number(msg.get("children"), 0, 100, 0)
    persons = adults + children

    # The site sends one price; the meals in it are shown apart, as on every StayHub bill.
    plans = {m.meal_plan_id: m.meal_plan for m, _ in rows}
    plan, share = None, ZERO
    if len(plans) > 1:
        notes.append("The rooms have different meal plans: " + ", ".join(
            f"{m.room_category.short_name} {m.meal_plan.name.lower()}" for m, _ in rows) +
            ". Meals are inside the room price.")
    else:
        only = next(iter(plans.values()))
        qty: dict[int, int] = defaultdict(int)
        for m, _ in rows:
            qty[m.room_category_id] += 1
        meal, _ = meal_price(prop, only, qty)
        if meal > 0:
            covered = min(persons, sum(included_guests(m.room_category) for m, _ in rows))
            share = BS.money(meal * covered / len(rows))
            plan = only
            if any(p < share for _, prices in rows for p in prices.values()):
                share = ZERO
                notes.append(f"Includes {only.name.lower()}, inside the room price.")
                plan = None

    q = BS.Quote()
    for m, prices in rows:
        by_night = {n: p - share for n, p in prices.items()}
        total = sum(by_night.values(), ZERO)
        avg = BS.money(total / len(nights))
        q.lines.append({"room_category": m.room_category_id, "rate": avg, "net_rate": avg,
                        "nights": {n.isoformat(): str(p) for n, p in sorted(by_night.items())}})
        q.room_amount += total
        q.meal_amount += share * len(nights)
        q.tax_amount += sum((BS.money(p * BS.tax_for(p, "room") / 100) for p in by_night.values()), ZERO)
    if q.meal_amount:
        q.tax_amount += BS.money(q.meal_amount * BS.tax_for(q.meal_amount, "food") / 100)
    q.total_amount = BS.money(q.room_amount + q.meal_amount + q.tax_amount)
    return {"check_in": ci, "check_out": co, "adults": adults, "children": children, "meal_plan": plan, "quote": q}


def _check_rooms(prop, stay, notes, exclude=None) -> None:
    """The site has sold the room already; say so clearly when there is none."""
    need: dict[int, int] = defaultdict(int)
    for ln in stay["quote"].lines:
        need[ln["room_category"]] += 1
    free = BS.free_by_night(prop, stay["check_in"], stay["check_out"], exclude)
    names = {c.pk: c.short_name for c in RoomCategory.objects.filter(pk__in=need)}
    for cat, qty in need.items():
        nights = free.get(cat, {})
        full = [n for n, (left, _) in sorted(nights.items()) if left < qty]
        if not nights or full:
            when = " on " + ", ".join(f"{n:%d %b}" for n in full[:5]) if full else ""
            notes.append(f"Overbooked: no {names[cat]} is free{when}. Move a guest to another room type or guest "
                         "house, or call the booking site.")
        elif any(left - kept < qty for left, kept in nights.values()):
            notes.append(f"This booking uses a {names[cat]} kept for govt.")


def _fill(b: Booking, stay) -> None:
    q = stay["quote"]
    for f in ("check_in", "check_out", "adults", "children", "meal_plan"):
        setattr(b, f, stay[f])
    for f in ("room_amount", "discount_amount", "extra_amount", "meal_amount", "tax_amount", "total_amount"):
        setattr(b, f, getattr(q, f))
    b.commission_amount = BS.commission_for(b.source, q)
    b.save()
    b.rooms.all().delete()
    BookingRoom.objects.bulk_create([
        BookingRoom(booking=b, room_category_id=ln["room_category"], rate=ln["rate"], net_rate=ln["net_rate"],
                    night_rates=ln["nights"]) for ln in q.lines])


def _guest(msg, user) -> Guest:
    g = msg.get("guest") or {}
    name = str(g.get("name") or "").strip()[:150]
    if not name:
        raise Unreadable("The site sent no guest name.")
    phone = "".join(c for c in str(g.get("phone") or "") if c.isdigit() or c == "+")[:15]
    known = find_guest(phone, name)
    if known:
        return known
    return Guest.objects.create(full_name=name, mobile=phone, email=str(g.get("email") or "")[:254],
                                city=str(g.get("city") or "")[:80], created_by=user, updated_by=user)


def _money(b: Booking, user, notes) -> None:
    """The site collects from the guest: keep the payment on the booking equal to its total."""
    from apps.billing.services import record_payment

    if not b.source.collects_payment:
        return
    mode = PaymentMode.objects.filter(code="OTA").first()
    if mode is None:
        notes.append("Add the payment mode OTA in Masters: the site's payment is not recorded.")
        return
    diff = b.total_amount - b.paid_amount
    if diff:
        record_payment(b, "PAYMENT" if diff > 0 else "REFUND", abs(diff), mode, user, reference=b.ota_ref,
                       note=f"Collected by {b.source.name}" if diff > 0 else f"Returned by {b.source.name}")


def _new(listing, msg, ref, user, notes) -> Booking:
    stay = _read_stay(listing, msg, notes)
    if stay["check_in"] < hotel_night():
        raise Unreadable(f"Check-in was {stay['check_in']:%d %b %Y}, which has passed. Enter it by hand if the guest came.")
    category = GuestCategory.objects.filter(code="PUBLIC").first() or \
        GuestCategory.objects.filter(tariff_basis="public").first()
    guest = _guest(msg, user)
    blocked = block_of(guest)
    if blocked:  # the site has already confirmed it to the guest, so it is flagged and not held back
        notes.append(f"This guest is on the block list ({block_text(blocked)}). Ask head office.")
    _check_rooms(listing.property, stay, notes)
    b = Booking(property=listing.property, guest=guest, guest_category=category, source=listing.channel,
                rate_type="public", ota_ref=ref, from_channel=True, status=ST.CONFIRMED,
                special_requests=str(msg.get("special_requests") or "")[:2000], created_by=user, updated_by=user)
    _fill(b, stay)
    _money(b, user, notes)
    return b


def _modify(b: Booking, listing, msg, user, notes) -> Booking:
    if b.status not in (ST.PENDING, ST.CONFIRMED):
        notes.append(f"{b.source.name} changed this booking, but it is already {b.get_status_display().lower()}. "
                     "Nothing was changed here: check it by hand.")
        return b
    stay = _read_stay(listing, msg, notes)
    _check_rooms(listing.property, stay, notes, exclude=b)
    b.from_channel, b.updated_by = True, user
    b.discount_percent, b.discount_type = ZERO, None
    b.special_requests = str(msg.get("special_requests") or b.special_requests)[:2000]
    _fill(b, stay)
    _money(b, user, notes)
    # Earlier warnings were about the old dates or rooms.
    b.channel_messages.filter(status=MS.ATTENTION).update(status=MS.HANDLED)
    return b


def _cancel(b: Booking | None, msg, user, notes) -> Booking:
    from apps.billing.services import record_payment

    if b is None:
        raise Unreadable("A cancellation came for a booking StayHub does not have.")
    if b.status == ST.CANCELLED:
        return b
    if b.status not in (ST.PENDING, ST.CONFIRMED):
        notes.append(f"{b.source.name} cancelled this booking, but it is already {b.get_status_display().lower()}. "
                     "Call the booking site.")
        return b
    reason = CancellationReason.objects.filter(code="GUEST").first()
    refund, _ = BS.refund_for(b, reason)
    if msg.get("refund") is not None:
        try:
            refund = min(max(ZERO, BS.money(msg["refund"])), max(ZERO, b.paid_amount))
        except ArithmeticError:
            raise Unreadable("The refund amount is wrong.")
    mode = PaymentMode.objects.filter(code="OTA").first()
    b.status, b.cancelled_at, b.cancel_reason = ST.CANCELLED, timezone.now(), reason
    b.cancel_note, b.updated_by = f"Cancelled on {b.source.name}", user
    b.refund_amount, b.commission_amount = refund, ZERO
    if refund > 0 and mode:
        record_payment(b, "REFUND", refund, mode, user, reference=b.ota_ref, note=f"Returned by {b.source.name}")
        b.refund_status = "APPROVED"
    b.save()
    b.channel_messages.filter(status=MS.ATTENTION).update(status=MS.HANDLED)
    return b


def retry(log: ChannelMessage, user) -> ChannelMessage:
    log = ChannelMessage.objects.select_for_update().get(pk=log.pk)
    if not log.incoming or log.status != MS.FAILED:
        raise ValidationError({"detail": "Only a failed message from a booking site can be tried again."})
    return receive(log.payload, user, retry_of=log)


# Test bookings ------------------------------------------------------------------------------------------------

def _shown(mapping: ChannelMapping, ci: date, nights: int) -> list[tuple[date, Decimal]]:
    """Nightly prices the site shows for a stay; refuses like the site would when it is not for sale."""
    sent = ChannelSent.objects.filter(mapping=mapping).first()
    shown = from_ranges(sent.ranges) if sent else {}
    out = []
    for n in BS.nights_between(ci, ci + timedelta(days=nights)):
        rooms, price, least, closed = shown.get(n, (0, "0", 1, True))
        if closed or rooms < 1:
            raise ValidationError({"detail": f"{mapping.channel.name} shows {mapping.room_category.short_name} as sold "
                                             f"out on {n:%d %b}, so nobody can book it."})
        if n == ci and nights < least:
            raise ValidationError({"detail": f"{mapping.channel.name} asks for at least {least} nights from {ci:%d %b}."})
        out.append((n, Decimal(price)))
    return out


def _test_only():
    p = get_provider()
    if p is None or p.code != "TEST":
        raise ValidationError({"detail": "Test bookings work only in test mode."})


def _message(kind, listing, mapping, ref, ci, prices, guest) -> dict:
    return {"type": kind, "channel": listing.channel.code, "hotel_code": listing.hotel_code, "ref": ref,
            "check_in": ci.isoformat(), "check_out": (ci + timedelta(days=len(prices))).isoformat(), "adults": 2,
            "children": 0, "guest": guest, "special_requests": "Test booking made in StayHub",
            "rooms": [{"room_id": mapping.ota_room_id, "rate_id": mapping.ota_rate_id,
                       "nights": [{"date": n.isoformat(), "price": str(p)} for n, p in prices]}]}


def test_booking(mapping: ChannelMapping, ci: date, nights: int, user) -> ChannelMessage:
    """Act as the booking site: a guest books at the price and rooms the site was last told."""
    _test_only()
    listing = ChannelListing.objects.get(channel=mapping.channel, property=mapping.property)
    prices = _shown(mapping, ci, nights)
    ref = f"TEST-{mapping.channel.code}-{timezone.now():%y%m%d%H%M%S%f}"[:60]
    return receive(_message("NEW", listing, mapping, ref, ci, prices,
                            {"name": f"Test Guest ({mapping.channel.name})", "phone": "", "city": "Delhi"}), user)


def test_follow_up(b: Booking, kind: str, user) -> ChannelMessage:
    """Act as the booking site: the guest cancels, or adds a night."""
    _test_only()
    first = b.channel_messages.filter(incoming=True, kind__in=["NEW", "MODIFY"]).order_by("-id").first()
    if not b.ota_ref.startswith("TEST-") or first is None:
        raise ValidationError({"detail": "Only a test booking can be changed here."})
    if b.status != ST.CONFIRMED:
        raise ValidationError({"detail": f"This booking is {b.get_status_display().lower()}."})
    msg = {**first.payload}
    if kind == "CANCEL":
        return receive({**msg, "type": "CANCEL"}, user)
    room = msg["rooms"][0]
    mapping = ChannelMapping.objects.get(channel=b.source, property=b.property, ota_room_id=room["room_id"],
                                         ota_rate_id=room["rate_id"], is_active=True)
    more = [{"date": n.isoformat(), "price": str(p)} for n, p in _shown(mapping, b.check_out, 1)]
    return receive({**msg, "type": "MODIFY", "check_out": (b.check_out + ONE).isoformat(),
                    "rooms": [{**room, "nights": [*room["nights"], *more]}]}, user)
