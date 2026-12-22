"""
Housekeeping rules in one place. The API, the booking check-in / check-out and the demo
data command all call these functions, so every path follows the same rules.

Who may do what (module rights come from the user's role, see ``apps/core/scoping.py``):

* Attendant: Housekeeping FULL. Sees their guest house, starts and finishes cleaning tasks,
  logs linen, raises maintenance tickets and lost & found entries.
* Supervisor: Housekeeping FULL and either the "Housekeeping supervisor" role or level 4
  (property manager) and above. Also makes and assigns tasks, inspects rooms, sets a room
  clean or dirty by hand, resolves tickets and disposes of lost property.
* Front desk (Front desk FULL) may raise tickets for guest complaints and log or return
  lost property. Everyone with Housekeeping view (or Front desk full) may look.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta

from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.core.scoping import FULL, VIEW, is_super, module_access, user_level
from apps.rooms.models import HousekeepingTaskType, Room, RoomStatus

from .models import HousekeepingTask, LinenLog, MaintenanceTicket, RoomStatusLog

# Room status codes (Room status master).
VI, VC, VD, OCC, OOO, BLK = "VI", "VC", "VD", "OCC", "OOO", "BLK"
READY = (VI, VC)  # a guest may be checked in
NOT_SELLABLE = (OOO, BLK)
SUPERVISOR_ROLE = "HKS"

# Task type codes (Housekeeping task type master).
CHECKOUT, STAYOVER, DEEP, REPAIR = "CHECKOUT", "STAYOVER", "DEEP", "REPAIR"
MAKES_CLEAN = (CHECKOUT, DEEP, REPAIR)  # finishing these makes a dirty room clean


# Rights --------------------------------------------------------------------------------------

def can_view(user) -> bool:
    return is_super(user) or module_access(user, "HOUSEKEEPING") in (FULL, VIEW) or is_desk(user)


def is_attendant(user) -> bool:
    return is_super(user) or module_access(user, "HOUSEKEEPING") == FULL


def is_supervisor(user) -> bool:
    if is_super(user):
        return True
    if module_access(user, "HOUSEKEEPING") != FULL:
        return False
    return user.role_code == SUPERVISOR_ROLE or user_level(user) <= 4


def is_desk(user) -> bool:
    return is_super(user) or module_access(user, "FRONTDESK") == FULL


def can_report(user) -> bool:
    """Raise a maintenance ticket, log or return lost property."""
    return is_attendant(user) or is_desk(user)


def need(ok: bool, msg: str):
    if not ok:
        raise PermissionDenied(msg)


def rights(user) -> dict:
    return {"work": is_attendant(user), "supervise": is_supervisor(user), "report": can_report(user),
            "desk": is_desk(user)}


# Room status ---------------------------------------------------------------------------------

def _statuses() -> dict[str, RoomStatus]:
    return {s.code: s for s in RoomStatus.objects.all()}


def set_status(room: Room, code: str, user=None, reason: str = "", statuses=None) -> bool:
    """Change a room's status and log it. Returns False when it already had that status."""
    statuses = statuses or _statuses()
    new = statuses.get(code)
    if new is None or room.status_id == new.id:
        return False
    RoomStatusLog.objects.create(room=room, from_status_id=room.status_id, to_status=new, reason=reason[:200],
                                 by=user if user and user.is_authenticated else None)
    room.status = new
    Room.objects.filter(pk=room.pk).update(status=new)
    return True


def code_of(room: Room) -> str:
    return room.status.code if room.status_id else ""


def staff_for(prop) -> list:
    """Users who work at this guest house and may do housekeeping (for assigning tasks)."""
    from apps.users.models import User

    out = []
    for u in User.objects.filter(org_unit=prop.org_unit, is_active=True).select_related("role").order_by("first_name"):
        if not is_super(u) and module_access(u, "HOUSEKEEPING") == FULL:
            out.append(u)
    return out


def attendants_for(prop) -> list:
    staff = staff_for(prop)
    plain = [u for u in staff if not is_supervisor(u)]
    return plain or staff


# Out of order / blocked from sale ------------------------------------------------------------

def _open_blocks(prop):
    return MaintenanceTicket.objects.filter(property=prop, blocks_room=True, room__isnull=False,
                                            status__in=MaintenanceTicket.OPEN_STATES).select_related("room__category")


def _held_room_nights(prop, start: date, end: date) -> set[tuple[int, date]]:
    """(room, night) pairs a booking already has: a blocked room with a guest in it is not counted twice."""
    from apps.bookings.models import Booking, BookingRoom
    from apps.bookings.services import nights_between

    out = set()
    for ln in BookingRoom.objects.filter(booking__property=prop, booking__status__in=Booking.HOLDING,
                                         room__isnull=False, booking__check_in__lt=end,
                                         booking__check_out__gt=start).values("room", "booking__check_in",
                                                                               "booking__check_out"):
        for d in nights_between(max(ln["booking__check_in"], start), min(ln["booking__check_out"], end)):
            out.add((ln["room"], d))
    return out


def blocked_counts(prop, start: date, end: date, today: date | None = None) -> dict[int, dict[date, int]]:
    """Rooms (beds for a dormitory) per room type per night taken off sale by maintenance tickets."""
    today = today or timezone.localdate()
    tickets = list(_open_blocks(prop))
    out: dict[int, dict[date, int]] = defaultdict(lambda: defaultdict(int))
    if not tickets:
        return out
    held = _held_room_nights(prop, start, end)
    seen = set()
    for t in tickets:
        room = t.room
        units = room.beds if room.category.sold_per_bed else 1
        for d in t.blocked_nights(start, end, today):
            if (room.id, d) in held or (room.id, d) in seen:
                continue
            seen.add((room.id, d))
            out[room.category_id][d] += units
    return out


def blocked_bars(prop, start: date, end: date, today: date | None = None) -> dict[int, list[dict]]:
    """For the room calendar: room id -> the out-of-order stretches shown on screen."""
    today = today or timezone.localdate()
    out: dict[int, list[dict]] = defaultdict(list)
    for t in _open_blocks(prop):
        nights = t.blocked_nights(start, end, today)
        if not nights:
            continue
        out[t.room_id].append({
            "ticket": t.id, "ticket_no": t.ticket_no, "reason": t.reason.name if t.reason_id else "",
            "description": t.description, "state": "blocked", "start": (nights[0] - start).days, "span": len(nights),
            "starts_before": t.block_from < start, "ends_after": t.block_stop(today) > end,
            "block_from": t.block_from, "block_to": t.block_to,
        })
    return out


def blocked_rooms(prop, start: date, end: date, today: date | None = None) -> dict[int, MaintenanceTicket]:
    """Rooms that a ticket keeps out of order on any night in [start, end): room id -> ticket."""
    today = today or timezone.localdate()
    return {t.room_id: t for t in _open_blocks(prop) if t.blocked_nights(start, end, today)}


def sync_blocks(prop, today: date | None = None, user=None) -> None:
    """Put vacant rooms whose out-of-order period has started into OOO (a ticket can start in the future)."""
    today = today or timezone.localdate()
    st = _statuses()
    for room_id, t in blocked_rooms(prop, today, today + timedelta(days=1), today).items():
        room = t.room
        if code_of(room) not in (OCC, OOO):
            set_status(room, OOO, user, f"{t.ticket_no}: {t.reason}", st)


def _blocked_tonight(room: Room, today: date) -> MaintenanceTicket | None:
    return blocked_rooms(room.property, today, today + timedelta(days=1), today).get(room.id)


# Check-in and check-out ----------------------------------------------------------------------

def check_room_for_stay(room: Room, check_in: date, check_out: date, today: date | None = None) -> str | None:
    """Why a guest may not be put in this room now, or None when they may."""
    code = code_of(room)
    if code == VD:
        return f"Room {room.room_no} is dirty. Ask housekeeping to clean it first."
    if code in NOT_SELLABLE:
        return f"Room {room.room_no} is {room.status.name.lower()}."
    t = blocked_rooms(room.property, max(check_in, today or timezone.localdate()), check_out, today).get(room.id)
    if t:
        return f"Room {room.room_no} is out of order ({t.ticket_no}, {t.reason}) on some nights of this stay."
    return None


def task_type(code: str) -> HousekeepingTaskType:
    tt = HousekeepingTaskType.objects.filter(code=code).first()
    if tt is None:
        tt = HousekeepingTaskType.objects.create(code=code, name=code.title(), standard_minutes=30)
    return tt


def _arrivals_waiting(prop, today: date) -> set[int]:
    """Room types with guests arriving today who have no room yet."""
    from apps.bookings.models import Booking, BookingRoom

    return set(BookingRoom.objects.filter(booking__property=prop, booking__check_in=today, room__isnull=True,
                                          booking__status__in=[Booking.Status.CONFIRMED, Booking.Status.PENDING])
               .values_list("room_category", flat=True))


def _ensure_task(room: Room, code: str, day: date, user=None, booking=None, rush=False, auto=True,
                 note="") -> HousekeepingTask:
    tt = task_type(code)
    task, made = HousekeepingTask.objects.get_or_create(
        room=room, task_type=tt, date=day,
        defaults={"property": room.property, "booking": booking, "rush": rush, "auto": auto, "note": note,
                  "created_by": user, "updated_by": user})
    if not made and task.status not in HousekeepingTask.OPEN:
        # A second check-out the same day (e.g. a dorm bed): clean again.
        task.status, task.done_at, task.done_by, task.inspected_at, task.inspected_by = \
            HousekeepingTask.Status.PENDING, None, None, None, None
        task.booking, task.rush = booking or task.booking, rush or task.rush
        task.save()
    return task


def room_vacated(room: Room, booking=None, user=None, today: date | None = None) -> None:
    """A guest has left: the room needs a checkout clean (or stays out of order if a ticket says so)."""
    from apps.bookings.models import Booking, BookingRoom

    today = today or timezone.localdate()
    if BookingRoom.objects.filter(room=room, booking__status=Booking.Status.CHECKED_IN).exists():
        return  # other guests still in this dormitory
    room = Room.objects.select_related("status", "property", "category").get(pk=room.pk)
    st = _statuses()
    ticket = _blocked_tonight(room, today)
    ref = booking.booking_no if booking else ""
    if ticket:
        set_status(room, OOO, user, f"Guest left ({ref}); {ticket.ticket_no} keeps it out of order", st)
    else:
        set_status(room, VD, user, f"Guest checked out ({ref})", st)
    HousekeepingTask.objects.filter(room=room, date=today, task_type__code=STAYOVER,
                                    status__in=HousekeepingTask.OPEN).update(
        status=HousekeepingTask.Status.SKIPPED, note="Guest checked out; checkout clean instead")
    if not ticket:
        _ensure_task(room, CHECKOUT, today, user, booking=booking,
                     rush=room.category_id in _arrivals_waiting(room.property, today))


def room_occupied(room: Room, booking=None, user=None) -> None:
    set_status(room, OCC, user, f"Guest checked in ({booking.booking_no if booking else ''})")


# Daily list and assignment -------------------------------------------------------------------

def generate_daily(prop, day: date, user=None) -> dict:
    """
    Make the day's cleaning list: a checkout clean for every dirty room, a stayover clean for
    every occupied room whose guest is not leaving that day. Existing tasks are left alone.
    """
    from apps.bookings.models import Booking, BookingRoom

    sync_blocks(prop, day, user)
    staying = set(BookingRoom.objects.filter(booking__property=prop, booking__status=Booking.Status.CHECKED_IN,
                                             booking__check_out__gt=day, room__isnull=False)
                  .values_list("room", flat=True))
    rush_cats = _arrivals_waiting(prop, day)
    made = {"checkout": 0, "stayover": 0}
    have = set(HousekeepingTask.objects.filter(property=prop, date=day).values_list("room", "task_type__code"))
    for room in Room.objects.filter(property=prop, is_active=True).select_related("status", "property"):
        code = code_of(room)
        if code == VD and (room.id, CHECKOUT) not in have and (room.id, REPAIR) not in have:
            _ensure_task(room, CHECKOUT, day, user, rush=room.category_id in rush_cats)
            made["checkout"] += 1
        elif code == OCC and room.id in staying and (room.id, STAYOVER) not in have:
            _ensure_task(room, STAYOVER, day, user)
            made["stayover"] += 1
    return made


def auto_assign(prop, day: date, user=None) -> int:
    """Share the day's unassigned tasks among the attendants, evening out the minutes of work."""
    people = attendants_for(prop)
    if not people:
        raise ValidationError({"detail": "Nobody at this guest house has housekeeping rights to give tasks to."})
    tasks = HousekeepingTask.objects.filter(property=prop, date=day, status__in=HousekeepingTask.OPEN) \
        .select_related("task_type", "room")
    load = {u.id: 0 for u in people}
    for t in tasks:
        if t.assigned_to_id in load:
            load[t.assigned_to_id] += t.task_type.standard_minutes
    todo = sorted((t for t in tasks if t.assigned_to_id is None),
                  key=lambda t: (not t.rush, t.room.room_no))
    for t in todo:
        uid = min(load, key=lambda k: (load[k], k))
        t.assigned_to_id, t.updated_by = uid, user
        t.save(update_fields=["assigned_to", "updated_by", "updated_at"])
        load[uid] += t.task_type.standard_minutes
    return len(todo)


# Task steps ----------------------------------------------------------------------------------

def _may_work_on(user, task: HousekeepingTask):
    need(is_attendant(user), "Your role cannot do housekeeping tasks.")
    if not is_supervisor(user) and task.assigned_to_id not in (None, user.id):
        raise PermissionDenied(f"This room is given to {task.assigned_to.get_full_name()}. Ask your supervisor.")


def start_task(task: HousekeepingTask, user) -> None:
    _may_work_on(user, task)
    if task.status not in (task.Status.PENDING, task.Status.FAILED):
        raise ValidationError({"detail": f"This task is already {task.get_status_display().lower()}."})
    task.status, task.started_at, task.updated_by = task.Status.IN_PROGRESS, timezone.now(), user
    if task.assigned_to_id is None:
        task.assigned_to = user  # an attendant who picks up an unassigned room takes it
    task.save()


def finish_task(task: HousekeepingTask, user, note: str = "", linen: list[dict] | None = None) -> None:
    _may_work_on(user, task)
    if task.status not in HousekeepingTask.OPEN:
        raise ValidationError({"detail": f"This task is already {task.get_status_display().lower()}."})
    room = Room.objects.select_related("status", "property").get(pk=task.room_id)
    task.status = task.Status.DONE
    task.done_at, task.done_by, task.updated_by = timezone.now(), user, user
    task.started_at = task.started_at or task.done_at
    task.assigned_to = task.assigned_to or user
    if note:
        task.note = note[:250]
    task.save()
    for row in linen or []:
        if int(row.get("quantity") or 0) > 0:
            LinenLog.objects.create(property=task.property, date=task.date, item_id=row["item"], kind="ISSUED",
                                    quantity=int(row["quantity"]), room=room, task=task,
                                    note=f"{task.task_type.name}", created_by=user, updated_by=user)
    if task.task_type.code in MAKES_CLEAN and code_of(room) == VD:
        set_status(room, VC, user, f"{task.task_type.name} done by {user.get_full_name() or user.username}")


def inspect_task(task: HousekeepingTask, user, passed: bool, note: str = "") -> None:
    need(is_supervisor(user), "Only a housekeeping supervisor or the manager inspects rooms.")
    if task.status != task.Status.DONE:
        raise ValidationError({"detail": "Only a cleaned room can be inspected."})
    if not passed and not note:
        raise ValidationError({"note": "Say what is not right, so the attendant can fix it."})
    room = Room.objects.select_related("status", "property").get(pk=task.room_id)
    task.inspected_at, task.inspected_by, task.inspection_note, task.updated_by = timezone.now(), user, note[:250], user
    if passed:
        task.status = task.Status.PASSED
        task.save()
        if code_of(room) == VC:
            set_status(room, VI, user, "Passed inspection")
    else:
        task.status = task.Status.FAILED
        task.done_at = task.done_by = None
        task.save()
        if code_of(room) in READY:
            set_status(room, VD, user, f"Failed inspection: {note}"[:200])


def skip_task(task: HousekeepingTask, user, note: str) -> None:
    need(is_supervisor(user) or (task.task_type.code == STAYOVER and is_attendant(user)),
         "Only a supervisor may cancel this task.")
    if task.status not in HousekeepingTask.OPEN:
        raise ValidationError({"detail": "This task is already finished."})
    if not note:
        raise ValidationError({"note": "Say why, e.g. guest asked not to disturb."})
    task.status, task.note, task.updated_by = task.Status.SKIPPED, note[:250], user
    task.save()


def manual_status(room: Room, code: str, user, reason: str) -> None:
    """A supervisor sets a room clean, inspected or dirty by hand (out of order goes through a ticket)."""
    need(is_supervisor(user), "Only a housekeeping supervisor or the manager may change a room's status by hand.")
    if code not in (VD, VC, VI):
        raise ValidationError({"status": "Choose dirty, clean or inspected. Raise a maintenance ticket to put a "
                                         "room out of order; check-in makes it occupied."})
    if code_of(room) in (OCC, OOO):
        raise ValidationError({"status": f"Room {room.room_no} is {room.status.name.lower()}; that changes with "
                                         "check-out or when its ticket is resolved."})
    if not reason:
        raise ValidationError({"reason": "Say why."})
    set_status(room, code, user, reason)


# Maintenance tickets -------------------------------------------------------------------------

def open_ticket(t: MaintenanceTicket, user, today: date | None = None) -> list[str]:
    """After a ticket is saved: take the room out of order if the block has started. Returns warnings."""
    today = today or timezone.localdate()
    warnings = []
    if not (t.blocks_room and t.room_id):
        return warnings
    room = Room.objects.select_related("status", "property", "category").get(pk=t.room_id)
    if t.block_from <= today:
        if code_of(room) == OCC:
            warnings.append(f"Room {room.room_no} has a guest in it now; it goes out of order when they leave.")
        else:
            set_status(room, OOO, user, f"{t.ticket_no}: {t.reason}")
    # Will the remaining rooms of this type still cover the bookings already taken?
    from apps.bookings.services import availability

    end = max(t.block_to or t.block_from + timedelta(days=1), t.block_from + timedelta(days=1))
    free = availability(room.property, max(t.block_from, today), max(end, today + timedelta(days=1)), govt=True,
                        today=today).get(room.category_id)
    if free is not None and free["free"] <= 0:
        warnings.append(f"No {room.category.short_name} rooms are left free on some of these nights. Check the room "
                        "calendar for guests who need moving to another room type.")
    return warnings


def close_ticket(t: MaintenanceTicket, user, resolved: bool, note: str, cost=0, today: date | None = None) -> None:
    today = today or timezone.localdate()
    if t.status not in MaintenanceTicket.OPEN_STATES:
        raise ValidationError({"detail": "This ticket is already closed."})
    if not note:
        raise ValidationError({"note": "Say what was done." if resolved else "Say why it is cancelled."})
    t.status = t.Status.RESOLVED if resolved else t.Status.CANCELLED
    t.resolved_at, t.resolved_by, t.resolution_note, t.updated_by = timezone.now(), user, note[:500], user
    if resolved and cost:
        t.cost = cost
    t.save()
    if not (t.blocks_room and t.room_id):
        return
    room = Room.objects.select_related("status", "property", "category").get(pk=t.room_id)
    if code_of(room) != OOO or _blocked_tonight(room, today):
        return  # still occupied, or another ticket keeps it out of order
    if resolved:
        set_status(room, VD, user, f"{t.ticket_no} fixed; clean before sale")
        _ensure_task(room, REPAIR, today, user, note=f"After {t.ticket_no}: {t.reason}",
                     rush=room.category_id in _arrivals_waiting(room.property, today))
    else:
        set_status(room, VC, user, f"{t.ticket_no} cancelled")


# Linen ---------------------------------------------------------------------------------------

def linen_summary(prop_ids, date_from: date, date_to: date) -> list[dict]:
    """Per item: totals of each movement in the period, and pieces still at the laundry (all time)."""
    from django.db.models import Sum

    from apps.rooms.models import LinenItem

    period = defaultdict(lambda: defaultdict(int))
    for r in LinenLog.objects.filter(property__in=prop_ids, date__gte=date_from, date__lte=date_to) \
            .values("item", "kind").annotate(n=Sum("quantity")):
        period[r["item"]][r["kind"]] = r["n"]
    laundry = defaultdict(int)
    for r in LinenLog.objects.filter(property__in=prop_ids, kind__in=["SOILED", "RETURNED"]) \
            .values("item", "kind").annotate(n=Sum("quantity")):
        laundry[r["item"]] += r["n"] if r["kind"] == "SOILED" else -r["n"]
    out = []
    for item in LinenItem.objects.filter(Q(is_active=True) | Q(pk__in=list(period))).order_by("kind", "name"):
        p = period.get(item.id, {})
        out.append({"item": item.id, "name": item.name, "kind": item.kind, "unit": item.unit,
                    **{k.lower(): p.get(k, 0) for k, _ in LinenLog.KINDS},
                    "at_laundry": max(0, laundry.get(item.id, 0)) if item.kind == "linen" else None})
    return out
