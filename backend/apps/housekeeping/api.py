"""
Housekeeping API.

    GET  /api/housekeeping/rooms/options/       ?property= lists the screens need, the user's rights
    GET  /api/housekeeping/rooms/board/         ?property=&date= room status board: every room, its guest,
                                                today's tasks and open tickets, counts by status
    GET  /api/housekeeping/rooms/<id>/          one room: status history, recent tasks, tickets, recent guests
    POST /api/housekeeping/rooms/<id>/status/   {status: VD|VC|VI, reason} set by hand (supervisor)

    GET  /api/housekeeping/tasks/               ?property=&date=&mine=1&status=open|done|all&assigned_to=
    POST /api/housekeeping/tasks/               add a task {room, task_type, date, assigned_to, rush, note} (supervisor)
    PATCH /api/housekeeping/tasks/<id>/         {assigned_to, rush, note} (supervisor)
    POST /api/housekeeping/tasks/generate/      {property, date} make the day's list from room status (supervisor)
    POST /api/housekeeping/tasks/auto_assign/   {property, date} share unassigned tasks among attendants (supervisor)
    POST /api/housekeeping/tasks/<id>/start/    attendant starts cleaning
    POST /api/housekeeping/tasks/<id>/done/     {note, linen: [{item, quantity}]} attendant finished
    POST /api/housekeeping/tasks/<id>/inspect/  {result: pass|fail, note} (supervisor)
    POST /api/housekeeping/tasks/<id>/skip/     {note} not needed, e.g. do not disturb

    GET  /api/housekeeping/tickets/             ?property=&status=open|closed|all&room=
    POST /api/housekeeping/tickets/             {room or property, reason, description, source, booking, priority,
                                                blocks_room, block_from, block_to}
    PATCH /api/housekeeping/tickets/<id>/       {status: IN_PROGRESS, assigned_to_name, priority, block_to} (supervisor)
    POST /api/housekeeping/tickets/<id>/resolve/  {note, cost} (supervisor)
    POST /api/housekeeping/tickets/<id>/cancel/   {note} (supervisor)

    GET  /api/housekeeping/linen/               ?property=&date_from=&date_to=&item=&kind=
    POST /api/housekeeping/linen/               {property, date, item, kind, quantity, room, note}
    GET  /api/housekeeping/linen/summary/       ?property=&date_from=&date_to= totals per item, pieces at laundry

    GET  /api/housekeeping/lost-found/          ?property=&status=&search=
    POST /api/housekeeping/lost-found/          {room or property, found_on, location, booking, category,
                                                description, is_valuable, stored_at}
    POST /api/housekeeping/lost-found/<id>/return_item/  {returned_to, returned_mobile, returned_id_proof, note}
    POST /api/housekeeping/lost-found/<id>/dispose/      {how: DISPOSED|HANDED_OVER, note} (supervisor)

Rights are explained in ``services.py``. Every list is limited to the user's part of the organisation.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import timedelta

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import BasePermission
from rest_framework.response import Response

from apps.bookings.models import Booking, BookingRoom
from apps.core.scoping import scope_queryset
from apps.org.models import Property
from apps.rooms.models import HousekeepingTaskType, LinenItem, OutOfOrderReason, Room, RoomStatus

from . import services as S
from .models import HousekeepingTask, LinenLog, LostFoundItem, MaintenanceTicket, RoomStatusLog

Task = HousekeepingTask
Ticket = MaintenanceTicket


class HousekeepingAccess(BasePermission):
    message = "Your role has no access to housekeeping."

    def has_permission(self, request, view) -> bool:
        u = request.user
        return bool(u and u.is_authenticated and S.can_view(u))


def _name(u) -> str:
    return (u.get_full_name() or u.username) if u else ""


def _date(value, default=None):
    if not value:
        return default or timezone.localdate()
    try:
        return serializers.DateField().to_internal_value(value)
    except serializers.ValidationError:
        raise ValidationError({"date": "Use YYYY-MM-DD."})


def _properties(user):
    return scope_queryset(Property.objects.filter(is_active=True), user).order_by("name")


def _property(user, pid, required=True) -> Property | None:
    if not pid:
        if not required:
            return None
        props = list(_properties(user)[:2])
        if len(props) == 1:
            return props[0]
        raise ValidationError({"property": "Choose a guest house."})
    prop = _properties(user).filter(pk=pid).first()
    if prop is None:
        raise ValidationError({"property": "That guest house is not in your part of the organisation."})
    return prop


def _room(user, rid) -> Room:
    room = scope_queryset(Room.objects.filter(is_active=True), user).select_related(
        "status", "property", "category").filter(pk=rid).first()
    if room is None:
        raise ValidationError({"room": "That room is not in your part of the organisation."})
    return room


def _status(r: Room) -> dict:
    s = r.status
    return {"status_code": s.code if s else "", "status_name": s.name if s else "",
            "status_colour": s.colour if s else ""}


# Rows ----------------------------------------------------------------------------------------

def task_row(t: Task, user, guests: dict | None = None) -> dict:
    room = t.room
    sup, mine = S.is_supervisor(user), t.assigned_to_id in (None, user.id)
    worker = S.is_attendant(user) and (sup or mine)
    acts = []
    if worker and t.status in (Task.Status.PENDING, Task.Status.FAILED):
        acts.append("start")
    if worker and t.status in Task.OPEN:
        acts.append("done")
    if sup and t.status == Task.Status.DONE:
        acts.append("inspect")
    if t.status in Task.OPEN and (sup or (worker and t.task_type.code == S.STAYOVER)):
        acts.append("skip")
    if sup and t.status in Task.OPEN:
        acts.append("assign")
    g = (guests or {}).get(room.id)
    return {
        "id": t.id, "date": t.date, "room": room.id, "room_no": room.room_no, "category": room.category.short_name,
        "block": str(room.block.block_name) if room.block_id else "",
        "task_type": t.task_type_id, "task_type_code": t.task_type.code, "task_type_name": t.task_type.name,
        "minutes": t.task_type.standard_minutes, "status": t.status, "status_name": t.get_status_display(),
        "rush": t.rush, "auto": t.auto, "note": t.note,
        "assigned_to": t.assigned_to_id, "assigned_to_name": _name(t.assigned_to),
        "booking_no": t.booking.booking_no if t.booking_id else "",
        "started_at": t.started_at, "done_at": t.done_at, "done_by_name": _name(t.done_by),
        "inspected_at": t.inspected_at, "inspected_by_name": _name(t.inspected_by),
        "inspection_note": t.inspection_note, "guest_name": g["guest_name"] if g else "",
        **{f"room_{k}": v for k, v in _status(room).items()}, "actions": acts,
    }


def ticket_row(t: Ticket, user) -> dict:
    sup = S.is_supervisor(user)
    open_ = t.status in Ticket.OPEN_STATES
    return {
        "id": t.id, "ticket_no": t.ticket_no, "property": t.property_id, "property_name": t.property.short_name,
        "room": t.room_id, "room_no": t.room.room_no if t.room_id else "", "location": t.location,
        "reason": t.reason_id, "reason_name": t.reason.name, "description": t.description,
        "source": t.source, "source_name": t.get_source_display(),
        "booking": t.booking_id, "booking_no": t.booking.booking_no if t.booking_id else "",
        "guest_name": t.booking.guest.full_name if t.booking_id else "",
        "priority": t.priority, "priority_name": t.get_priority_display(),
        "blocks_room": t.blocks_room, "block_from": t.block_from, "block_to": t.block_to,
        "status": t.status, "status_name": t.get_status_display(), "assigned_to_name": t.assigned_to_name,
        "reported_by_name": _name(t.created_by), "created_at": t.created_at,
        "resolved_at": t.resolved_at, "resolved_by_name": _name(t.resolved_by), "resolution_note": t.resolution_note,
        "cost": t.cost,
        "actions": (["progress", "resolve", "cancel", "extend"] if sup and open_ else []),
    }


def linen_row(x: LinenLog) -> dict:
    return {"id": x.id, "date": x.date, "item": x.item_id, "item_name": x.item.name, "unit": x.item.unit,
            "kind": x.kind, "kind_name": x.get_kind_display(), "quantity": x.quantity,
            "room": x.room_id, "room_no": x.room.room_no if x.room_id else "", "note": x.note,
            "recorded_by_name": _name(x.created_by), "created_at": x.created_at}


def lost_row(x: LostFoundItem, user) -> dict:
    held = x.status == LostFoundItem.Status.HELD
    today = timezone.localdate()
    acts = []
    if held and S.can_report(user):
        acts.append("return")
    if held and S.is_supervisor(user):
        acts.append("dispose")
    return {
        "id": x.id, "ref_no": x.ref_no, "property": x.property_id, "property_name": x.property.short_name,
        "found_on": x.found_on, "found_by_name": _name(x.found_by), "room": x.room_id,
        "room_no": x.room.room_no if x.room_id else "", "location": x.location,
        "booking": x.booking_id, "booking_no": x.booking.booking_no if x.booking_id else "",
        "guest_name": x.booking.guest.full_name if x.booking_id else "",
        "guest_mobile": x.booking.guest.mobile if x.booking_id else "",
        "category": x.category, "category_name": x.get_category_display(), "description": x.description,
        "is_valuable": x.is_valuable, "stored_at": x.stored_at, "keep_until": x.keep_until,
        "overdue": held and bool(x.keep_until and x.keep_until < today),
        "status": x.status, "status_name": x.get_status_display(), "returned_to": x.returned_to,
        "returned_mobile": x.returned_mobile, "returned_id_proof": x.returned_id_proof,
        "closed_at": x.closed_at, "closed_by_name": _name(x.closed_by), "closed_note": x.closed_note,
        "actions": acts,
    }


def _guests_in(prop) -> dict[int, dict]:
    """Room id -> the guest in it now."""
    out = {}
    for ln in BookingRoom.objects.filter(booking__property=prop, booking__status=Booking.Status.CHECKED_IN,
                                         room__isnull=False).select_related("booking__guest"):
        b = ln.booking
        g = out.setdefault(ln.room_id, {"booking": b.id, "booking_no": b.booking_no, "guest_name": b.guest.full_name,
                                        "check_out": b.check_out, "guests": 0})
        g["guests"] += 1
    return out


# Rooms and the status board ------------------------------------------------------------------

class HKRoomViewSet(viewsets.GenericViewSet):
    queryset = Room.objects.filter(is_active=True).select_related("status", "category", "property", "block")
    permission_classes = [HousekeepingAccess]
    pagination_class = None

    def get_queryset(self):
        return scope_queryset(super().get_queryset(), self.request.user)

    @extend_schema(responses=OpenApiTypes.OBJECT)
    @action(detail=False, methods=["get"])
    def options(self, request):
        u = request.user
        prop = _property(u, request.query_params.get("property"), required=False)
        props = list(_properties(u))
        if prop is None and len(props) == 1:
            prop = props[0]
        return Response({
            "properties": [{"id": p.id, "name": p.name, "short_name": p.short_name} for p in props],
            "property": prop.id if prop else None,
            "statuses": [{"code": s.code, "name": s.name, "colour": s.colour}
                         for s in RoomStatus.objects.filter(is_active=True).order_by("id")],
            "task_types": [{"id": t.id, "code": t.code, "name": t.name, "minutes": t.standard_minutes}
                           for t in HousekeepingTaskType.objects.filter(is_active=True)],
            "reasons": [{"id": r.id, "code": r.code, "name": r.name}
                        for r in OutOfOrderReason.objects.filter(is_active=True)],
            "linen_items": [{"id": i.id, "code": i.code, "name": i.name, "kind": i.kind, "unit": i.unit,
                             "per_room": i.per_room} for i in LinenItem.objects.filter(is_active=True)
                            .order_by("kind", "name")],
            "linen_kinds": [{"code": k, "name": n} for k, n in LinenLog.KINDS],
            "lost_categories": [{"code": k, "name": n} for k, n in LostFoundItem.CATEGORIES],
            "staff": [{"id": s.id, "name": _name(s), "role": s.role.name if s.role_id else "",
                       "supervisor": S.is_supervisor(s)} for s in (S.staff_for(prop) if prop else [])],
            "rooms": [{"id": r.id, "room_no": r.room_no, "category": r.category.short_name}
                      for r in (Room.objects.filter(property=prop, is_active=True).select_related("category")
                                .order_by("room_no") if prop else [])],
            "rights": S.rights(u), "me": u.id, "today": timezone.localdate(),
        })

    @extend_schema(responses=OpenApiTypes.OBJECT)
    @action(detail=False, methods=["get"])
    def board(self, request):
        u = request.user
        prop = _property(u, request.query_params.get("property"))
        day = _date(request.query_params.get("date"))
        today = timezone.localdate()
        S.sync_blocks(prop, today)
        guests = _guests_in(prop)
        arriving = defaultdict(list)
        waiting = defaultdict(int)
        for ln in BookingRoom.objects.filter(booking__property=prop, booking__check_in=day,
                                             booking__status__in=[Booking.Status.CONFIRMED, Booking.Status.PENDING]) \
                .select_related("booking__guest", "room_category"):
            if ln.room_id:
                arriving[ln.room_id].append(ln.booking.guest.full_name)
            else:
                waiting[ln.room_category.short_name] += 1
        tasks = defaultdict(list)
        for t in Task.objects.filter(property=prop, date=day).exclude(status=Task.Status.SKIPPED) \
                .select_related("task_type", "assigned_to"):
            tasks[t.room_id].append({"id": t.id, "type": t.task_type.name, "code": t.task_type.code,
                                     "status": t.status, "status_name": t.get_status_display(), "rush": t.rush,
                                     "assigned_to_name": _name(t.assigned_to)})
        tickets = defaultdict(list)
        for t in Ticket.objects.filter(property=prop, status__in=Ticket.OPEN_STATES, room__isnull=False) \
                .select_related("reason"):
            tickets[t.room_id].append({"id": t.id, "ticket_no": t.ticket_no, "reason": t.reason.name,
                                       "blocks_room": t.blocks_room, "block_to": t.block_to,
                                       "description": t.description})
        rooms, counts = [], defaultdict(int)
        for r in Room.objects.filter(property=prop, is_active=True).select_related("status", "category", "block") \
                .order_by("room_no"):
            g = guests.get(r.id)
            code = S.code_of(r)
            counts[code] += 1
            rooms.append({
                "id": r.id, "room_no": r.room_no, "category": r.category.short_name, "category_code": r.category.code,
                "block": r.block.block_name if r.block_id else "", "floor": r.block.floor_no if r.block_id else None,
                "beds": r.beds, "sold_per_bed": r.category.sold_per_bed, **_status(r),
                "guest": g, "departing": bool(g and g["check_out"] <= day),
                "arriving": arriving.get(r.id, []), "tasks": tasks.get(r.id, []), "tickets": tickets.get(r.id, []),
            })
        open_tasks = Task.objects.filter(property=prop, date=day)
        return Response({
            "property": prop.id, "property_name": prop.name, "date": day, "today": today,
            "counts": dict(counts), "rooms": rooms,
            "arrivals_waiting": [{"category": k, "rooms": v} for k, v in sorted(waiting.items())],
            "tasks": {"total": open_tasks.exclude(status=Task.Status.SKIPPED).count(),
                      "open": open_tasks.filter(status__in=Task.OPEN).count(),
                      "to_inspect": open_tasks.filter(status=Task.Status.DONE).count(),
                      "unassigned": open_tasks.filter(status__in=Task.OPEN, assigned_to=None).count()},
            "rights": S.rights(u),
        })

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def retrieve(self, request, pk=None):
        r = self.get_object()
        log = RoomStatusLog.objects.filter(room=r).select_related("from_status", "to_status", "by")[:15]
        recent = (BookingRoom.objects.filter(room=r, booking__status__in=[Booking.Status.CHECKED_IN,
                                                                           Booking.Status.CHECKED_OUT])
                  .select_related("booking__guest").order_by("-booking__check_out")[:5])
        return Response({
            "id": r.id, "room_no": r.room_no, "category": r.category.short_name, "property": r.property_id,
            "property_name": r.property.short_name, "beds": r.beds, **_status(r),
            "guest": _guests_in(r.property).get(r.id),
            "log": [{"at": x.at, "from": x.from_status.name if x.from_status_id else "", "to": x.to_status.name,
                     "reason": x.reason, "by": _name(x.by)} for x in log],
            "tasks": [task_row(t, request.user) for t in Task.objects.filter(room=r).select_related(
                "room__category", "room__status", "room__block", "task_type", "assigned_to", "done_by",
                "inspected_by", "booking").order_by("-date", "-id")[:10]],
            "tickets": [ticket_row(t, request.user) for t in Ticket.objects.filter(room=r).select_related(
                "property", "room", "reason", "booking__guest", "created_by", "resolved_by")[:10]],
            "recent_guests": [{"booking": ln.booking_id, "booking_no": ln.booking.booking_no,
                               "guest_name": ln.booking.guest.full_name, "check_out": ln.booking.check_out}
                              for ln in recent],
            "rights": S.rights(request.user),
        })

    @extend_schema(request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["post"])
    @transaction.atomic
    def status(self, request, pk=None):
        r = self.get_object()
        S.manual_status(r, str(request.data.get("status", "")), request.user, str(request.data.get("reason", ""))[:200])
        return self.retrieve(request, pk)


# Tasks ---------------------------------------------------------------------------------------

class TaskIn(serializers.Serializer):
    room = serializers.IntegerField()
    task_type = serializers.PrimaryKeyRelatedField(queryset=HousekeepingTaskType.objects.filter(is_active=True))
    date = serializers.DateField(required=False)
    assigned_to = serializers.IntegerField(required=False, allow_null=True)
    rush = serializers.BooleanField(required=False, default=False)
    note = serializers.CharField(required=False, allow_blank=True, max_length=250, default="")


class TaskViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    queryset = Task.objects.select_related("room__category", "room__status", "room__block", "task_type",
                                           "assigned_to", "done_by", "inspected_by", "booking", "property")
    permission_classes = [HousekeepingAccess]

    def get_queryset(self):
        return scope_queryset(super().get_queryset(), self.request.user)

    def _staff(self, prop, uid):
        if not uid:
            return None
        u = next((s for s in S.staff_for(prop) if s.id == int(uid)), None)
        if u is None:
            raise ValidationError({"assigned_to": "Choose someone with housekeeping rights at this guest house."})
        return u

    def list(self, request, *args, **kwargs):
        p = request.query_params
        u = request.user
        qs = self.get_queryset()
        if p.get("property"):
            qs = qs.filter(property_id=p["property"])
        qs = qs.filter(date=_date(p.get("date")))
        if p.get("mine"):
            qs = qs.filter(Q(assigned_to=u) | Q(assigned_to=None, status__in=Task.OPEN))
        if p.get("assigned_to"):
            qs = qs.filter(assigned_to_id=p["assigned_to"])
        st = p.get("status") or "all"
        if st == "open":
            qs = qs.filter(status__in=Task.OPEN)
        elif st == "done":
            qs = qs.filter(status__in=[Task.Status.DONE, Task.Status.PASSED])
        elif st == "inspect":
            qs = qs.filter(status=Task.Status.DONE)
        elif st != "skipped":
            qs = qs.exclude(status=Task.Status.SKIPPED)
        else:
            qs = qs.filter(status=Task.Status.SKIPPED)
        rows = list(qs)
        order = {Task.Status.FAILED: 0, Task.Status.IN_PROGRESS: 1, Task.Status.PENDING: 2, Task.Status.DONE: 3,
                 Task.Status.PASSED: 4, Task.Status.SKIPPED: 5}
        rows.sort(key=lambda t: (order[t.status], not t.rush, t.room.room_no))
        page = self.paginate_queryset(rows)
        guests = {}
        for prop in {t.property for t in page}:
            guests.update(_guests_in(prop))
        return self.get_paginated_response([task_row(t, u, guests) for t in page])

    def _one(self, pk) -> Task:
        t = self.get_queryset().filter(pk=pk).first()
        if t is None:
            raise ValidationError({"detail": "Task not found."})
        return t

    def _reply(self, t: Task, code=200):
        t = self._one(t.pk)
        return Response(task_row(t, self.request.user, _guests_in(t.property)), status=code)

    @extend_schema(request=TaskIn, responses=OpenApiTypes.OBJECT)
    @transaction.atomic
    def create(self, request, *args, **kwargs):
        u = request.user
        S.need(S.is_supervisor(u), "Only a housekeeping supervisor or the manager gives out tasks.")
        s = TaskIn(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        room = _room(u, d["room"])
        day = d.get("date") or timezone.localdate()
        if Task.objects.filter(room=room, task_type=d["task_type"], date=day).exists():
            raise ValidationError({"detail": f"Room {room.room_no} already has a {d['task_type'].name.lower()} "
                                             f"on {day:%d %b}."})
        t = Task.objects.create(property=room.property, room=room, task_type=d["task_type"], date=day,
                                assigned_to=self._staff(room.property, d.get("assigned_to")), rush=d["rush"],
                                note=d["note"], created_by=u, updated_by=u)
        if d["task_type"].code in S.MAKES_CLEAN and S.code_of(room) in S.READY:
            S.set_status(room, S.VD, u, f"{d['task_type'].name} ordered")
        return self._reply(t, status.HTTP_201_CREATED)

    @extend_schema(request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT)
    @transaction.atomic
    def partial_update(self, request, pk=None):
        u = request.user
        S.need(S.is_supervisor(u), "Only a housekeeping supervisor or the manager gives out tasks.")
        t = self._one(pk)
        if t.status not in Task.OPEN:
            raise ValidationError({"detail": "This task is finished."})
        if "assigned_to" in request.data:
            t.assigned_to = self._staff(t.property, request.data.get("assigned_to"))
        if "rush" in request.data:
            t.rush = bool(request.data["rush"])
        if "note" in request.data:
            t.note = str(request.data["note"])[:250]
        t.updated_by = u
        t.save()
        return self._reply(t)

    def _day_action(self, request):
        u = request.user
        S.need(S.is_supervisor(u), "Only a housekeeping supervisor or the manager does this.")
        prop = _property(u, request.data.get("property"))
        return prop, _date(request.data.get("date"))

    @extend_schema(request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT)
    @action(detail=False, methods=["post"])
    @transaction.atomic
    def generate(self, request):
        prop, day = self._day_action(request)
        made = S.generate_daily(prop, day, request.user)
        return Response({"made": made, "date": day})

    @extend_schema(request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT)
    @action(detail=False, methods=["post"])
    @transaction.atomic
    def auto_assign(self, request):
        prop, day = self._day_action(request)
        return Response({"assigned": S.auto_assign(prop, day, request.user), "date": day})

    @extend_schema(request=None, responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["post"])
    @transaction.atomic
    def start(self, request, pk=None):
        t = self._one(pk)
        S.start_task(t, request.user)
        return self._reply(t)

    @extend_schema(request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["post"])
    @transaction.atomic
    def done(self, request, pk=None):
        t = self._one(pk)
        linen = request.data.get("linen") or []
        if not isinstance(linen, list):
            raise ValidationError({"linen": "Send a list of {item, quantity}."})
        ok = set(LinenItem.objects.filter(is_active=True).values_list("id", flat=True))
        for row in linen:
            if not isinstance(row, dict) or row.get("item") not in ok:
                raise ValidationError({"linen": "Unknown linen item."})
        S.finish_task(t, request.user, str(request.data.get("note", "")), linen)
        return self._reply(t)

    @extend_schema(request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["post"])
    @transaction.atomic
    def inspect(self, request, pk=None):
        t = self._one(pk)
        result = request.data.get("result")
        if result not in ("pass", "fail"):
            raise ValidationError({"result": "Say pass or fail."})
        S.inspect_task(t, request.user, result == "pass", str(request.data.get("note", "")))
        return self._reply(t)

    @extend_schema(request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["post"])
    @transaction.atomic
    def skip(self, request, pk=None):
        t = self._one(pk)
        S.skip_task(t, request.user, str(request.data.get("note", "")))
        return self._reply(t)


# Maintenance tickets -------------------------------------------------------------------------

class TicketIn(serializers.Serializer):
    room = serializers.IntegerField(required=False, allow_null=True)
    property = serializers.IntegerField(required=False, allow_null=True)
    location = serializers.CharField(required=False, allow_blank=True, max_length=120, default="")
    reason = serializers.PrimaryKeyRelatedField(queryset=OutOfOrderReason.objects.filter(is_active=True))
    description = serializers.CharField(max_length=500)
    source = serializers.ChoiceField(choices=["STAFF", "GUEST"], default="STAFF")
    booking = serializers.IntegerField(required=False, allow_null=True)
    priority = serializers.ChoiceField(choices=Ticket.Priority.values, default="NORMAL")
    blocks_room = serializers.BooleanField(default=False)
    block_from = serializers.DateField(required=False, allow_null=True)
    block_to = serializers.DateField(required=False, allow_null=True)


class TicketViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    queryset = Ticket.objects.select_related("property", "room", "reason", "booking__guest", "created_by",
                                             "resolved_by")
    permission_classes = [HousekeepingAccess]

    def get_queryset(self):
        return scope_queryset(super().get_queryset(), self.request.user)

    def list(self, request, *args, **kwargs):
        p = request.query_params
        qs = self.get_queryset()
        if p.get("property"):
            qs = qs.filter(property_id=p["property"])
        if p.get("room"):
            qs = qs.filter(room_id=p["room"])
        st = p.get("status") or "open"
        if st == "open":
            qs = qs.filter(status__in=Ticket.OPEN_STATES)
        elif st == "closed":
            qs = qs.exclude(status__in=Ticket.OPEN_STATES)
        if p.get("search"):
            s = p["search"].strip()
            qs = qs.filter(Q(ticket_no__icontains=s) | Q(description__icontains=s) | Q(room__room_no=s))
        page = self.paginate_queryset(qs)
        return self.get_paginated_response([ticket_row(t, request.user) for t in page])

    def _one(self, pk) -> Ticket:
        t = self.get_queryset().filter(pk=pk).first()
        if t is None:
            raise ValidationError({"detail": "Ticket not found."})
        return t

    @extend_schema(request=TicketIn, responses=OpenApiTypes.OBJECT)
    @transaction.atomic
    def create(self, request, *args, **kwargs):
        u = request.user
        S.need(S.can_report(u), "Your role cannot raise maintenance tickets.")
        s = TicketIn(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        today = timezone.localdate()
        room = _room(u, d["room"]) if d.get("room") else None
        prop = room.property if room else _property(u, d.get("property"))
        if not room and not d["location"]:
            raise ValidationError({"room": "Choose the room, or say where the problem is."})
        booking = None
        if d.get("booking"):
            booking = Booking.objects.filter(pk=d["booking"], property=prop).first()
            if booking is None:
                raise ValidationError({"booking": "That booking is not at this guest house."})
        elif d["source"] == "GUEST" and room:
            ln = BookingRoom.objects.filter(room=room, booking__status=Booking.Status.CHECKED_IN).first()
            booking = ln.booking if ln else None
        block_from = block_to = None
        if d["blocks_room"]:
            if not room:
                raise ValidationError({"blocks_room": "Only a room can be put out of order."})
            block_from = d.get("block_from") or today
            if block_from < today:
                raise ValidationError({"block_from": "The start cannot be in the past."})
            block_to = d.get("block_to") or block_from + timedelta(days=1)
            if block_to <= block_from:
                raise ValidationError({"block_to": "Back in service must be after the start."})
        t = Ticket.objects.create(property=prop, room=room, location=d["location"], reason=d["reason"],
                                  description=d["description"], source=d["source"], booking=booking,
                                  priority=d["priority"], blocks_room=d["blocks_room"], block_from=block_from,
                                  block_to=block_to, created_by=u, updated_by=u)
        warnings = S.open_ticket(t, u, today)
        return Response({**ticket_row(self._one(t.pk), u), "warnings": warnings}, status=status.HTTP_201_CREATED)

    @extend_schema(request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT)
    @transaction.atomic
    def partial_update(self, request, pk=None):
        u = request.user
        S.need(S.is_supervisor(u), "Only a housekeeping supervisor or the manager updates tickets.")
        t = self._one(pk)
        if t.status not in Ticket.OPEN_STATES:
            raise ValidationError({"detail": "This ticket is closed."})
        d = request.data
        if d.get("status") == "IN_PROGRESS":
            t.status = Ticket.Status.IN_PROGRESS
        if "assigned_to_name" in d:
            t.assigned_to_name = str(d["assigned_to_name"])[:120]
        if d.get("priority") in Ticket.Priority.values:
            t.priority = d["priority"]
        warnings = []
        if d.get("block_to"):
            if not t.blocks_room:
                raise ValidationError({"block_to": "This ticket does not put the room out of order."})
            new = _date(d["block_to"])
            if new <= t.block_from:
                raise ValidationError({"block_to": "Back in service must be after the start."})
            t.block_to = new
        t.updated_by = u
        t.save()
        if d.get("block_to"):
            warnings = S.open_ticket(t, u)
        return Response({**ticket_row(self._one(t.pk), u), "warnings": warnings})

    def _close(self, request, pk, resolved):
        u = request.user
        S.need(S.is_supervisor(u), "Only a housekeeping supervisor or the manager closes tickets.")
        t = self._one(pk)
        cost = request.data.get("cost") or 0
        try:
            cost = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=0).to_internal_value(cost)
        except serializers.ValidationError:
            raise ValidationError({"cost": "Enter the cost in rupees."})
        S.close_ticket(t, u, resolved, str(request.data.get("note", "")), cost)
        return Response(ticket_row(self._one(t.pk), u))

    @extend_schema(request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["post"])
    @transaction.atomic
    def resolve(self, request, pk=None):
        return self._close(request, pk, True)

    @extend_schema(request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["post"])
    @transaction.atomic
    def cancel(self, request, pk=None):
        return self._close(request, pk, False)


# Linen and amenities -------------------------------------------------------------------------

class LinenIn(serializers.Serializer):
    property = serializers.IntegerField(required=False, allow_null=True)
    date = serializers.DateField(required=False)
    item = serializers.PrimaryKeyRelatedField(queryset=LinenItem.objects.filter(is_active=True))
    kind = serializers.ChoiceField(choices=[k for k, _ in LinenLog.KINDS])
    quantity = serializers.IntegerField(min_value=1, max_value=10000)
    room = serializers.IntegerField(required=False, allow_null=True)
    note = serializers.CharField(required=False, allow_blank=True, max_length=200, default="")


class LinenViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    queryset = LinenLog.objects.select_related("item", "room", "created_by")
    permission_classes = [HousekeepingAccess]

    def get_queryset(self):
        return scope_queryset(super().get_queryset(), self.request.user)

    def _period(self, p):
        today = timezone.localdate()
        return _date(p.get("date_from"), today - timedelta(days=6)), _date(p.get("date_to"), today)

    def list(self, request, *args, **kwargs):
        p = request.query_params
        qs = self.get_queryset()
        if p.get("property"):
            qs = qs.filter(property_id=p["property"])
        lo, hi = self._period(p)
        qs = qs.filter(date__gte=lo, date__lte=hi)
        if p.get("item"):
            qs = qs.filter(item_id=p["item"])
        if p.get("kind"):
            qs = qs.filter(kind=p["kind"])
        page = self.paginate_queryset(qs)
        return self.get_paginated_response([linen_row(x) for x in page])

    @extend_schema(request=LinenIn, responses=OpenApiTypes.OBJECT)
    @transaction.atomic
    def create(self, request, *args, **kwargs):
        u = request.user
        S.need(S.is_attendant(u), "Your role cannot record linen.")
        s = LinenIn(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        room = _room(u, d["room"]) if d.get("room") else None
        prop = room.property if room else _property(u, d.get("property"))
        day = d.get("date") or timezone.localdate()
        if day > timezone.localdate():
            raise ValidationError({"date": "The date cannot be in the future."})
        x = LinenLog.objects.create(property=prop, date=day, item=d["item"], kind=d["kind"], quantity=d["quantity"],
                                    room=room, note=d["note"], created_by=u, updated_by=u)
        return Response(linen_row(x), status=status.HTTP_201_CREATED)

    @extend_schema(responses=OpenApiTypes.OBJECT)
    @action(detail=False, methods=["get"])
    def summary(self, request):
        p = request.query_params
        props = _properties(request.user)
        if p.get("property"):
            props = props.filter(pk=p["property"])
        lo, hi = self._period(p)
        return Response({"date_from": lo, "date_to": hi,
                         "items": S.linen_summary(list(props.values_list("id", flat=True)), lo, hi)})


# Lost and found ------------------------------------------------------------------------------

class LostIn(serializers.Serializer):
    property = serializers.IntegerField(required=False, allow_null=True)
    room = serializers.IntegerField(required=False, allow_null=True)
    found_on = serializers.DateField(required=False)
    location = serializers.CharField(required=False, allow_blank=True, max_length=120, default="")
    booking = serializers.IntegerField(required=False, allow_null=True)
    category = serializers.ChoiceField(choices=[k for k, _ in LostFoundItem.CATEGORIES], default="OTHER")
    description = serializers.CharField(max_length=300)
    is_valuable = serializers.BooleanField(default=False)
    stored_at = serializers.CharField(required=False, allow_blank=True, max_length=120, default="")


class LostFoundViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    queryset = LostFoundItem.objects.select_related("property", "room", "booking__guest", "found_by", "closed_by")
    permission_classes = [HousekeepingAccess]

    def get_queryset(self):
        return scope_queryset(super().get_queryset(), self.request.user)

    def list(self, request, *args, **kwargs):
        p = request.query_params
        qs = self.get_queryset()
        if p.get("property"):
            qs = qs.filter(property_id=p["property"])
        st = p.get("status") or "HELD"
        if st != "all":
            qs = qs.filter(status=st)
        if p.get("search"):
            s = p["search"].strip()
            qs = qs.filter(Q(ref_no__icontains=s) | Q(description__icontains=s)
                           | Q(booking__guest__full_name__icontains=s) | Q(booking__guest__mobile__icontains=s)
                           | Q(booking__booking_no__icontains=s))
        page = self.paginate_queryset(qs)
        return self.get_paginated_response([lost_row(x, request.user) for x in page])

    def _one(self, pk) -> LostFoundItem:
        x = self.get_queryset().filter(pk=pk).first()
        if x is None:
            raise ValidationError({"detail": "Item not found."})
        return x

    @extend_schema(request=LostIn, responses=OpenApiTypes.OBJECT)
    @transaction.atomic
    def create(self, request, *args, **kwargs):
        u = request.user
        S.need(S.can_report(u), "Your role cannot log lost property.")
        s = LostIn(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        room = _room(u, d["room"]) if d.get("room") else None
        prop = room.property if room else _property(u, d.get("property"))
        day = d.get("found_on") or timezone.localdate()
        if day > timezone.localdate():
            raise ValidationError({"found_on": "The date cannot be in the future."})
        booking = None
        if d.get("booking"):
            booking = Booking.objects.filter(pk=d["booking"], property=prop).first()
            if booking is None:
                raise ValidationError({"booking": "That booking is not at this guest house."})
        elif room:
            # The last guest who stayed in the room is the likely owner.
            ln = (BookingRoom.objects.filter(room=room, booking__status__in=[Booking.Status.CHECKED_OUT,
                                                                              Booking.Status.CHECKED_IN],
                                             booking__check_in__lte=day)
                  .select_related("booking").order_by("-booking__check_out").first())
            booking = ln.booking if ln else None
        x = LostFoundItem.objects.create(
            property=prop, found_on=day, found_by=u, room=room, location=d["location"], booking=booking,
            category=d["category"], description=d["description"],
            is_valuable=d["is_valuable"] or d["category"] in ("VALUABLE", "DOCUMENT"),
            stored_at=d["stored_at"], created_by=u, updated_by=u)
        return Response(lost_row(self._one(x.pk), u), status=status.HTTP_201_CREATED)

    @extend_schema(request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["post"])
    @transaction.atomic
    def return_item(self, request, pk=None):
        u = request.user
        S.need(S.can_report(u), "Your role cannot hand back lost property.")
        x = self._one(pk)
        if x.status != LostFoundItem.Status.HELD:
            raise ValidationError({"detail": "This item is no longer held."})
        d = request.data
        to, mobile, proof = (str(d.get(k, "")).strip() for k in ("returned_to", "returned_mobile", "returned_id_proof"))
        if not to:
            raise ValidationError({"returned_to": "Who is collecting it?"})
        if x.is_valuable and not proof:
            raise ValidationError({"returned_id_proof": "A valuable item goes back only after seeing an ID proof."})
        x.status, x.returned_to, x.returned_mobile, x.returned_id_proof = LostFoundItem.Status.RETURNED, to[:150], \
            mobile[:15], proof[:60]
        x.closed_at, x.closed_by, x.closed_note, x.updated_by = timezone.now(), u, str(d.get("note", ""))[:250], u
        x.save()
        return Response(lost_row(self._one(x.pk), u))

    @extend_schema(request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["post"])
    @transaction.atomic
    def dispose(self, request, pk=None):
        u = request.user
        S.need(S.is_supervisor(u), "Only a housekeeping supervisor or the manager disposes of lost property.")
        x = self._one(pk)
        if x.status != LostFoundItem.Status.HELD:
            raise ValidationError({"detail": "This item is no longer held."})
        how = request.data.get("how")
        if how not in ("DISPOSED", "HANDED_OVER"):
            raise ValidationError({"how": "Say DISPOSED or HANDED_OVER."})
        note = str(request.data.get("note", "")).strip()
        if not note:
            raise ValidationError({"note": "Say how, e.g. police station and receipt number."})
        if how == "DISPOSED" and x.keep_until and x.keep_until > timezone.localdate():
            raise ValidationError({"how": f"Keep it until {x.keep_until:%d %b %Y} before disposing of it."})
        if how == "DISPOSED" and x.is_valuable:
            raise ValidationError({"how": "Valuables and documents are handed to the police or authority, "
                                          "not disposed of."})
        x.status = how
        x.closed_at, x.closed_by, x.closed_note, x.updated_by = timezone.now(), u, note[:250], u
        x.save()
        return Response(lost_row(self._one(x.pk), u))
