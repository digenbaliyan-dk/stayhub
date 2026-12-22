"""
Restaurant rules in one place. The API, check-out and the demo data command all use these.

Who may do what (module rights come from the role, see ``apps/core/scoping.py``):

* Restaurant VIEW: look at orders, the kitchen list, the menu and bills.
* Restaurant FULL (front desk, restaurant staff): take orders, work the kitchen list, make bills,
  post to a room, mark an item sold out. May cancel an item or order only while the kitchen has
  not started on it.
* Manager = Restaurant FULL at level 4 (property manager) or above: also cancel food already being
  cooked, cancel a bill, take an order off a room bill, change this guest house's menu and tables.
* Head office (level 2 and above, Restaurant FULL): the standard menu.
* Accounts may see the bills (they are GST documents) without any restaurant right.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from django.db import transaction
from django.db.models import Max, Prefetch, Q
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.billing import services as B
from apps.billing.models import FolioCharge, Invoice
from apps.bookings.models import Booking, BookingRoom
from apps.core.scoping import FULL, can_view as module_view, is_super, module_access, user_level
from apps.nightaudit.dates import posting_date
from apps.org.models import Property

from .models import (DiningTable, KitchenTicket, MenuItem, MenuItemHere, Order, OrderItem, RestaurantBill,
                     RestaurantPayment)

ZERO = Decimal("0.00")
KOT = KitchenTicket


# Rights ----------------------------------------------------------------------------------------

def can_view(user) -> bool:
    return module_view(user, "RESTAURANT")


def can_work(user) -> bool:
    return is_super(user) or module_access(user, "RESTAURANT") == FULL


def is_manager(user) -> bool:
    return can_work(user) and user_level(user) <= 4


def can_edit_standard_menu(user) -> bool:
    return can_work(user) and user_level(user) <= 2


def can_see_bills(user) -> bool:
    return can_view(user) or module_view(user, "ACCOUNTS")


def rights(user) -> dict:
    return {"work": can_work(user), "manage": is_manager(user), "standard_menu": can_edit_standard_menu(user)}


def need(ok: bool, msg: str):
    if not ok:
        raise PermissionDenied(msg)


# Menu ------------------------------------------------------------------------------------------

def menu_for(prop, everything: bool = False) -> list[dict]:
    """The menu of one guest house, with its own prices. ``everything`` adds items not offered here."""
    today = timezone.localdate()
    here = {h.item_id: h for h in MenuItemHere.objects.filter(property=prop)}
    out = []
    for i in (MenuItem.objects.filter(Q(property=None) | Q(property=prop), is_active=True, category__is_active=True)
              .select_related("category")):
        h = here.get(i.id)
        offered = h.offered if h else True
        if not offered and not everything:
            continue
        out.append({
            "id": i.id, "category": i.category_id, "category_name": i.category.name, "name": i.name,
            "name_hi": i.name_hi, "is_veg": i.is_veg, "standard": i.property_id is None, "base_price": i.price,
            "price": h.price if h and h.price is not None else i.price,
            "own_price": bool(h and h.price is not None), "offered": offered,
            "sold_out": bool(h and h.sold_out_on == today),
        })
    return out


# Guests in house -------------------------------------------------------------------------------

def has_meal_plan(b: Booking) -> bool:
    return bool(b.meal_plan_id and b.meal_plan.code != "EP")


def in_house(prop) -> list[dict]:
    """Rooms with a guest in them now. A dormitory appears once per booking."""
    seen, out = set(), []
    for ln in (BookingRoom.objects.filter(booking__property=prop, booking__status=Booking.Status.CHECKED_IN,
                                          room__isnull=False)
               .select_related("room", "booking__guest", "booking__meal_plan").order_by("room__room_no")):
        if (ln.room_id, ln.booking_id) in seen:
            continue
        seen.add((ln.room_id, ln.booking_id))
        b = ln.booking
        out.append({"room": ln.room_id, "room_no": ln.room.room_no, "booking": b.id, "booking_no": b.booking_no,
                    "guest_name": b.guest.full_name, "check_out": b.check_out,
                    "meal_plan": b.meal_plan.name if has_meal_plan(b) else "",
                    "meals_included": b.meal_plan.inclusions if has_meal_plan(b) else ""})
    return out


def guest_room(prop, booking_id, room_id=None) -> BookingRoom:
    qs = BookingRoom.objects.filter(booking_id=booking_id, booking__property=prop, room__isnull=False,
                                    booking__status=Booking.Status.CHECKED_IN)
    if room_id:
        qs = qs.filter(room_id=room_id)
    ln = qs.select_related("room", "booking__guest", "booking__meal_plan").first()
    if ln is None:
        raise ValidationError({"room": "Choose a room with a guest who is checked in."})
    return ln


# Orders ----------------------------------------------------------------------------------------

def order_total(order: Order) -> dict:
    """Taxable value, GST and total of the items not cancelled. The Food charge head sets the GST."""
    taxable = B.money(sum((i.amount for i in order.items.all() if not i.is_void), ZERO))
    head = B._head("FOOD")
    c = B._fill_tax(FolioCharge(charge_head=head, quantity=1, rate=taxable))
    return {"taxable": c.amount, "cgst_percent": c.cgst_percent, "sgst_percent": c.sgst_percent,
            "cgst": c.cgst_amount, "sgst": c.sgst_amount, "total": c.total, "sac": c.sac}


def _lock_property(prop) -> None:
    """One at a time per guest house: keeps KOT numbers in a row and a table to one open order."""
    Property.objects.select_for_update().get(pk=prop.pk)


def _need_open(order: Order) -> None:
    if order.status != Order.Status.OPEN:
        raise ValidationError({"detail": f"Order {order.order_no} is already {order.get_status_display().lower()}."})


def send_to_kitchen(order: Order, lines: list[dict], user) -> KitchenTicket:
    """Add ``lines`` ({item, quantity, note}) to the order as one kitchen ticket."""
    _need_open(order)
    if not lines:
        raise ValidationError({"items": "Add at least one item."})
    menu = {m["id"]: m for m in menu_for(order.property)}
    for ln in lines:
        m = menu.get(ln["item"])
        if m is None:
            raise ValidationError({"items": "An item is no longer on this guest house's menu. Refresh the menu."})
        if m["sold_out"]:
            raise ValidationError({"items": f"{m['name']} is sold out today."})
    _lock_property(order.property)
    last = KOT.objects.filter(property=order.property, date=order.date).aggregate(n=Max("number"))["n"] or 0
    kot = KOT.objects.create(order=order, property=order.property, date=order.date, number=last + 1, sent_by=user)
    OrderItem.objects.bulk_create([
        OrderItem(order=order, kot=kot, item_id=ln["item"], name=menu[ln["item"]]["name"],
                  price=menu[ln["item"]]["price"], quantity=ln["quantity"], note=ln.get("note", "")[:120])
        for ln in lines])
    return kot


@transaction.atomic
def open_order(prop, kind: str, lines: list[dict], user, table: DiningTable | None = None, booking_id=None,
               room_id=None, customer_name: str = "", note: str = "", day: date | None = None) -> Order:
    _lock_property(prop)
    o = Order(property=prop, date=day or posting_date(prop), kind=kind, customer_name=customer_name[:120],
              note=note[:200], created_by=user, updated_by=user)
    if kind == Order.Kind.TABLE:
        if table is None or table.property_id != prop.id or not table.is_active:
            raise ValidationError({"table": "Choose a table of this guest house."})
        if Order.objects.filter(table=table, status=Order.Status.OPEN).exists():
            raise ValidationError({"table": f"Table {table.name} already has an open order. Add to that one."})
        o.table = table
    elif kind == Order.Kind.ROOM:
        ln = guest_room(prop, booking_id, room_id)
        o.booking, o.room, o.customer_name = ln.booking, ln.room, ln.booking.guest.full_name[:120]
    o.save()
    send_to_kitchen(o, lines, user)
    return o


def _may_cancel(kot: KitchenTicket, user) -> None:
    if kot.status != KOT.Status.NEW and not is_manager(user):
        raise PermissionDenied(f"The kitchen has already started KOT {kot.number}. Ask the property manager.")


@transaction.atomic
def void_item(line: OrderItem, user, reason: str) -> None:
    _need_open(line.order)
    if line.is_void:
        raise ValidationError({"detail": "This item is already cancelled."})
    if not reason:
        raise ValidationError({"reason": "Say why the item is cancelled."})
    _may_cancel(line.kot, user)
    line.is_void, line.void_reason, line.voided_by = True, reason[:200], user
    line.save(update_fields=["is_void", "void_reason", "voided_by"])
    if line.kot.status in KOT.ACTIVE and not line.kot.items.filter(is_void=False).exists():
        KOT.objects.filter(pk=line.kot_id).update(status=KOT.Status.CANCELLED)


@transaction.atomic
def cancel_order(order: Order, user, reason: str) -> None:
    _need_open(order)
    if not reason:
        raise ValidationError({"reason": "Say why the order is cancelled."})
    for kot in order.kots.exclude(status=KOT.Status.CANCELLED):
        _may_cancel(kot, user)
    order.kots.filter(status__in=KOT.ACTIVE).update(status=KOT.Status.CANCELLED)
    order.status, order.cancel_reason, order.updated_by = Order.Status.CANCELLED, reason[:200], user
    order.closed_at, order.closed_by = timezone.now(), user
    order.save()


NEXT = {KOT.Status.NEW: (KOT.Status.COOKING, KOT.Status.READY, KOT.Status.SERVED),
        KOT.Status.COOKING: (KOT.Status.READY, KOT.Status.SERVED), KOT.Status.READY: (KOT.Status.SERVED,)}


def move_kot(kot: KitchenTicket, to: str) -> None:
    if to not in NEXT.get(kot.status, ()):
        raise ValidationError({"status": f"KOT {kot.number} is already {kot.get_status_display().lower()}."})
    kot.status, now = to, timezone.now()
    if to == KOT.Status.READY:
        kot.ready_at = now
    if to == KOT.Status.SERVED:
        kot.served_at = now
    kot.save(update_fields=["status", "ready_at", "served_at"])


# Closing an order ------------------------------------------------------------------------------

def _close(order: Order, how: str, user) -> None:
    order.status, order.settled_as, order.updated_by = Order.Status.CLOSED, how, user
    order.closed_at, order.closed_by = timezone.now(), user
    order.save()


def _need_items(order: Order) -> dict:
    _need_open(order)
    if not order.items.filter(is_void=False).exists():
        raise ValidationError({"detail": "There is nothing on this order to bill. Cancel it instead."})
    return order_total(order)


@transaction.atomic
def pay_order(order: Order, payments: list[dict], user, buyer_name: str = "", buyer_gstin: str = "",
              day: date | None = None) -> RestaurantBill:
    """Make the numbered GST bill and record how it was paid ({mode, amount, reference}, one or more)."""
    t = _need_items(order)
    paid = sum((p["amount"] for p in payments), ZERO)
    # As at the front desk, a difference under a rupee (paise on a cash bill) counts as settled.
    if abs(paid - t["total"]) > B.SETTLED:
        raise ValidationError({"payments": f"The bill is Rs {t['total']:,.2f} but the payments add up to "
                                           f"Rs {paid:,.2f}."})
    counts_on = day or posting_date(order.property)
    day = day or timezone.localdate()  # the bill carries the real date, whatever the business date
    no, fy = B.next_number(order.property, "RST", day)
    seller, address, gstin, _, _ = B._seller(order.property)
    bill = RestaurantBill.objects.create(
        order=order, property=order.property, number=no, financial_year=fy, date=day, seller_name=seller,
        seller_address=address, seller_gstin=gstin, buyer_name=(buyer_name or order.customer_name)[:150],
        buyer_gstin=buyer_gstin, sac=t["sac"], taxable_amount=t["taxable"], cgst_percent=t["cgst_percent"],
        sgst_percent=t["sgst_percent"], cgst_amount=t["cgst"], sgst_amount=t["sgst"], total_amount=t["total"],
        created_by=user)
    for p in payments:
        RestaurantPayment.objects.create(
            bill=bill, amount=p["amount"], mode=p["mode"], reference=p.get("reference", ""),
            business_date=counts_on, received_by=user,
            bank_account=B.settlement_account(order.property, p["mode"]))
    _close(order, Order.Settled.PAID, user)
    return bill


def _guest_for(order: Order, booking_id, room_id) -> Booking:
    """The in-house guest an order is charged to. Locked, so check-out cannot pass it by."""
    if order.kind == Order.Kind.ROOM:
        booking_id, room_id = order.booking_id, order.room_id
    if not booking_id:
        raise ValidationError({"room": "Choose the guest's room."})
    Booking.objects.select_for_update().get(pk=guest_room(order.property, booking_id, room_id).booking_id)
    ln = guest_room(order.property, booking_id, room_id)
    order.booking, order.room = ln.booking, ln.room
    return ln.booking


@transaction.atomic
def post_to_room(order: Order, user, booking_id=None, room_id=None) -> FolioCharge:
    t = _need_items(order)
    b = _guest_for(order, booking_id, room_id)
    items = ", ".join(f"{i.quantity} x {i.name}" for i in order.items.filter(is_void=False))
    text = f"Restaurant {order.order_no}: {items}"
    c = B.add_charge(b, B._head("FOOD"), text if len(text) <= 200 else text[:197] + "...", 1, t["taxable"], user,
                     source=FolioCharge.Source.RESTAURANT)
    order.folio_charge = c
    _close(order, Order.Settled.ROOM, user)
    return c


@transaction.atomic
def close_on_plan(order: Order, user, booking_id=None, room_id=None) -> None:
    """The meal is part of the plan the guest already pays for: keep the record, charge nothing."""
    _need_items(order)
    b = _guest_for(order, booking_id, room_id)
    if not has_meal_plan(b):
        raise ValidationError({"detail": f"{b.guest.full_name} has no meal plan. Take payment or add it to the room "
                                         "bill."})
    _close(order, Order.Settled.PLAN, user)


@transaction.atomic
def undo_closed(order: Order, user, reason: str) -> None:
    """
    Cancel an order that is already closed: a paid bill gets a credit note number and the money goes
    back the way it came; an order on a room bill is taken off the folio.
    """
    if order.status != Order.Status.CLOSED:
        raise ValidationError({"detail": "Only a closed order can be cancelled here."})
    if not reason:
        raise ValidationError({"reason": "Say why it is cancelled."})
    today, counts_on = timezone.localdate(), posting_date(order.property)
    if order.settled_as == Order.Settled.PAID:
        bill = RestaurantBill.objects.select_for_update().get(order=order)
        bill.credit_note_no, _ = B.next_number(order.property, "CRN", today)
        bill.credit_note_date, bill.status = today, RestaurantBill.Status.CANCELLED
        bill.cancel_reason, bill.cancelled_by = reason[:200], user
        bill.save()
        for p in list(bill.payments.filter(kind="PAYMENT")):
            RestaurantPayment.objects.create(bill=bill, kind="REFUND", amount=p.amount, mode=p.mode,
                                             reference=p.reference, business_date=counts_on, received_by=user,
                                             bank_account=p.bank_account)
    elif order.settled_as == Order.Settled.ROOM:
        Booking.objects.select_for_update().get(pk=order.booking_id)
        c = FolioCharge.objects.select_related("invoice").get(pk=order.folio_charge_id)
        if c.booking.invoices.filter(doc_type="INV", status=Invoice.Status.ISSUED).exists():
            raise ValidationError({"detail": "The guest's invoice is already made. Accounts must cancel it first."})
        B.void_charge(c, user, reason)
    order.kots.filter(status__in=KOT.ACTIVE).update(status=KOT.Status.CANCELLED)
    order.status, order.cancel_reason, order.updated_by = Order.Status.CANCELLED, reason[:200], user
    order.save()


def open_orders_of(booking: Booking) -> list[Order]:
    """Room-service orders not yet billed: check-out waits for these."""
    return list(Order.objects.filter(booking=booking, status=Order.Status.OPEN).order_by("id"))


# The day ---------------------------------------------------------------------------------------

def day_summary(prop, day: date) -> dict:
    """Sales of one day: paid bills, room postings and meal-plan meals, and the items sold most."""
    orders = Order.objects.filter(property=prop, date=day)
    closed = list(orders.filter(status=Order.Status.CLOSED).select_related("bill", "folio_charge").prefetch_related(
        Prefetch("items", queryset=OrderItem.objects.filter(is_void=False))))
    paid = [o.bill for o in closed if o.settled_as == Order.Settled.PAID]
    room = [o.folio_charge for o in closed if o.settled_as == Order.Settled.ROOM]
    plan = [o for o in closed if o.settled_as == Order.Settled.PLAN]
    modes: dict[str, Decimal] = {}
    for p in RestaurantPayment.objects.filter(bill__in=paid, kind="PAYMENT").select_related("mode"):
        modes[p.mode.name] = modes.get(p.mode.name, ZERO) + p.amount
    items: dict[str, list] = {}
    for o in closed:
        for i in o.items.all():
            row = items.setdefault(i.name, [0, ZERO])
            row[0] += i.quantity
            row[1] += i.amount
    return {
        "date": day, "property": prop.id,
        "paid": {"count": len(paid), "total": sum((b.total_amount for b in paid), ZERO)},
        "room": {"count": len(room), "total": sum((c.total for c in room), ZERO)},
        "plan": {"count": len(plan), "value": sum((i.amount for o in plan for i in o.items.all()), ZERO)},
        "sales": sum((b.total_amount for b in paid), ZERO) + sum((c.total for c in room), ZERO),
        "gst": sum((b.cgst_amount + b.sgst_amount for b in paid), ZERO) + sum((c.tax_amount for c in room), ZERO),
        "open": orders.filter(status=Order.Status.OPEN).count(),
        "cancelled": orders.filter(status=Order.Status.CANCELLED).count(),
        "modes": [{"mode": k, "amount": v} for k, v in sorted(modes.items())],
        "top_items": [{"name": k, "quantity": q, "amount": a}
                      for k, (q, a) in sorted(items.items(), key=lambda x: (-x[1][0], x[0]))[:8]],
    }
