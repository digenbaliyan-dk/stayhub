"""The list of reports. Each one takes a ``Scope`` and returns a ``Table``."""

from __future__ import annotations

from collections import defaultdict
from decimal import Decimal

from django.db.models import Avg, Count, Q, Sum
from django.utils import timezone

from apps.billing import services as B
from apps.billing.models import Invoice
from apps.bookings.models import Booking, Payment
from apps.channels.models import BookingSource
from apps.feedback import services as FB
from apps.feedback.models import FeedbackRequest, Review
from apps.finance.models import ChargeHead
from apps.nightaudit.models import DayClose
from apps.restaurant.models import RestaurantPayment
from apps.rooms.models import RoomCategory
from apps.tariffs.models import Tariff

from .docs import documents
from .mis import Figures, folio_extras, per, percent, restaurant_bills
from .scope import ONE, Scope
from .table import Col, Table

ZERO = B.ZERO
ST = Booking.Status


def money(name, total=True):
    return Col(name, "money", total)


def count(name, total=True):
    return Col(name, "int", total)


def with_ratios(t: Table, nights: int, available: int, occ: int, adr: int, revpar: int, revenue: int) -> Table:
    """Percentages and averages in the total row are worked out again, never added up."""
    if t.totals:
        t.totals[occ] = percent(nights, available)
        t.totals[adr] = per(t.totals[revenue], nights)
        t.totals[revpar] = per(t.totals[revenue], available)
    return t


ROOM_COLS = [count("Room nights available"), count("Room nights sold"), Col("Occupancy %", "percent"),
             money("Room revenue"), Col("ADR", "money"), Col("RevPAR", "money"), money("Food and other revenue"),
             money("OTA commission")]


def _room_cells(sums, available, other):
    return [available, sums.nights, percent(sums.nights, available), sums.revenue, per(sums.revenue, sums.nights),
            per(sums.revenue, available), other, B.money(sums.commission)]


def property_table(f: Figures) -> Table:
    rows = [[p.name, str(p.cluster), f.rooms.get(p.id, 0),
             *_room_cells(f.by["property"][p.id], f.available(p.id), f.other.get(p.id, ZERO))] for p in f.scope.props]
    t = Table("Occupancy and revenue by guest house", [Col("Guest house"), Col("Cluster"), count("Rooms"), *ROOM_COLS],
              rows, "Revenue is before GST. Rooms include dormitory beds.")
    return with_ratios(t, f.all.nights, f.available(), 5, 7, 8, 6)


def cluster_table(f: Figures) -> Table:
    groups = defaultdict(list)
    for r in property_table(f).rows:
        groups[r[1]].append(r)
    rows = []
    for name, rs in sorted(groups.items()):
        av, sold, rev = (sum((r[i] for r in rs), 0) for i in (3, 4, 6))
        rows.append([name, len(rs), sum(r[2] for r in rs), av, sold, percent(sold, av), rev, per(rev, sold),
                     per(rev, av), sum(r[9] for r in rs), sum(r[10] for r in rs)])
    t = Table("Cluster summary", [Col("Cluster"), count("Guest houses"), count("Rooms"), *ROOM_COLS], rows,
              "Revenue is before GST. Rooms include dormitory beds.")
    return with_ratios(t, f.all.nights, f.available(), 5, 7, 8, 6)


def daily_table(f: Figures) -> Table:
    rows, d = [], f.scope.start
    while d <= f.scope.end:
        x = f.by["day"][d]
        rows.append([d, f.total_rooms, x.nights, percent(x.nights, f.total_rooms), x.revenue,
                     per(x.revenue, x.nights), per(x.revenue, f.total_rooms), B.money(x.commission)])
        d += ONE
    t = Table("Daily occupancy and room revenue", [Col("Date", "date"), *ROOM_COLS[:6], ROOM_COLS[7]], rows,
              "Room revenue is before GST. Days still to come show what is booked so far.")
    return with_ratios(t, f.all.nights, f.available(), 3, 5, 6, 4)


def source_table(f: Figures) -> Table:
    rows = []
    for src in BookingSource.objects.order_by("name"):
        x = f.by["source"].get(src.id)
        if x:
            fee = B.money(x.commission)
            rows.append([src.name, src.get_channel_type_display(), len(x.bookings), x.nights, x.revenue,
                         percent(x.revenue, f.all.revenue), fee, x.revenue - fee])
    rows.sort(key=lambda r: -r[4])
    return Table("Booking sites and commission",
                 [Col("Booked through"), Col("Type"), count("Bookings"), count("Room nights"), money("Room revenue"),
                  Col("Share %", "percent"), money("Commission"), money("Net")], rows,
                 "Commission is before the GST the site adds to it.")


def category_table(f: Figures) -> Table:
    names = dict(RoomCategory.objects.order_by("display_order").values_list("id", "name"))
    rows = [[n, x.nights, percent(x.nights, f.all.nights), x.revenue, per(x.revenue, x.nights)]
            for i, n in names.items() if (x := f.by["category"].get(i))]
    return Table("Room types", [Col("Room type"), count("Room nights"), Col("Share %", "percent"),
                                money("Room revenue"), Col("ADR", "money")], rows)


def revenue_table(s: Scope) -> Table:
    """Revenue by type: the booked room nights, plus what was added to guest bills and sold in the restaurant."""
    rows = [["Room nights", Figures(s).all.revenue]]
    heads = dict(ChargeHead.objects.values_list("id", "name"))
    for h, t in folio_extras(s).values_list("charge_head").annotate(t=Sum("amount")):
        rows.append([f"{heads[h]} (on guest bills)", t])
    food = restaurant_bills(s).aggregate(t=Sum("taxable_amount"))["t"]
    if food:
        rows.append(["Restaurant bills", food])
    total = sum((r[1] for r in rows), ZERO)
    rows = [[n, v, percent(v, total)] for n, v in sorted(rows, key=lambda r: -r[1])]
    return Table("Revenue by type", [Col("Type"), money("Revenue"), Col("Share %", "percent")], rows,
                 "Before GST. Room nights at the booked price; the rest from guest bills and restaurant bills.")


def _paid(q) -> dict[int, Decimal]:
    out: dict[int, Decimal] = defaultdict(lambda: ZERO)
    for b, kind, t in Payment.objects.filter(q, kind__in=["PAYMENT", "REFUND"]).order_by() \
            .values_list("booking", "kind").annotate(t=Sum("amount")):
        out[b] += t if kind == "PAYMENT" else -t
    return out


def bookings_table(s: Scope) -> Table:
    here = Q(property__in=s.ids, check_in__range=(s.start, s.end))
    paid = _paid(Q(booking__property__in=s.ids, booking__check_in__range=(s.start, s.end)))
    rows = []
    for b in Booking.objects.filter(here).select_related("property", "guest", "guest_category", "source") \
            .annotate(n_rooms=Count("rooms")).order_by("check_in", "property__name", "id"):
        gone = b.status in (ST.CANCELLED, ST.REJECTED, ST.NO_SHOW)
        fee = b.commission_amount
        if fee is None:
            fee = B.money((b.room_amount - b.discount_amount) * b.source.commission_percent / 100) \
                if b.source.channel_type == "ota" else ZERO
        rows.append([b.booking_no, b.property.short_name, b.guest.full_name, b.guest_category.name, b.source.name,
                     b.check_in, b.check_out, b.nights, b.n_rooms, b.get_status_display(), b.total_amount, paid[b.id],
                     ZERO if gone else fee])
    return Table("Booking register",
                 [Col("Booking no."), Col("Guest house"), Col("Guest"), Col("Guest category"), Col("Booked through"),
                  Col("Check-in", "date"), Col("Check-out", "date"), count("Nights", False), count("Rooms"),
                  Col("Status"), money("Amount with GST"), money("Paid"), money("Commission")], rows,
                 "Bookings with check-in in this period. The amount is the booked price; extras are on the bill.")


def cancelled_table(s: Scope) -> Table:
    qs = Booking.objects.filter(property__in=s.ids).filter(
        Q(status=ST.CANCELLED, cancelled_at__date__range=(s.start, s.end))
        | Q(status=ST.NO_SHOW, check_in__range=(s.start, s.end)))
    ids = Q(booking__in=qs.values("id"))
    kept = _paid(ids)
    back = dict(Payment.objects.filter(ids, kind="REFUND").order_by().values_list("booking").annotate(t=Sum("amount")))
    rows = []
    for b in qs.select_related("property", "guest", "source", "cancel_reason").order_by("check_in", "id"):
        on = timezone.localtime(b.cancelled_at).date() if b.cancelled_at and b.status == ST.CANCELLED else b.check_in
        refund = back.get(b.id, ZERO)
        rows.append([b.booking_no, b.property.short_name, b.guest.full_name, b.source.name, b.check_in,
                     b.get_status_display(), on, str(b.cancel_reason or ""), b.total_amount, kept[b.id] + refund, refund,
                     kept[b.id]])
    return Table("Cancellations, no-shows and refunds",
                 [Col("Booking no."), Col("Guest house"), Col("Guest"), Col("Booked through"), Col("Check-in", "date"),
                  Col("What"), Col("On", "date"), Col("Reason"), money("Booking amount"), money("Paid"),
                  money("Refunded"), money("Kept")], rows)


def govt_table(s: Scope) -> Table:
    rows = []
    for b in Booking.objects.filter(property__in=s.ids, status__in=Booking.SOLD, rate_type__in=["govt", "free"],
                                    check_in__range=(s.start, s.end)) \
            .select_related("property", "guest", "account", "guest_category", "govt_grade") \
            .annotate(n_rooms=Count("rooms")).order_by("check_in", "id"):
        rows.append([b.booking_no, b.property.short_name, b.guest.full_name, b.guest.designation, str(b.account or ""),
                     b.requisition_ref, b.get_rate_type_display(), b.check_in, b.check_out, b.n_rooms * b.nights,
                     b.total_amount])
    return Table("Govt and complimentary stays",
                 [Col("Booking no."), Col("Guest house"), Col("Guest"), Col("Designation"), Col("Department billed"),
                  Col("Requisition no."), Col("Rate"), Col("Check-in", "date"), Col("Check-out", "date"),
                  count("Room nights"), money("Amount with GST")], rows,
                 "Stays at govt or complimentary rates with check-in in this period.")


def collections_table(s: Scope) -> Table:
    """Money in and out by payment mode, for each guest house, on the business date (as the cash report)."""
    got: dict[tuple, dict] = defaultdict(lambda: defaultdict(lambda: ZERO))
    names = {p.id: p.short_name for p in s.props}
    for qs, prop in ((Payment.objects.filter(adjustment=False), "booking__property"),
                     (RestaurantPayment.objects.all(), "bill__property")):
        for r in qs.filter(**{f"{prop}__in": s.ids}, business_date__range=(s.start, s.end)).order_by() \
                .values(prop, "mode__name", "kind").annotate(t=Sum("amount")):
            got[(names[r[prop]], r["mode__name"])][r["kind"]] += r["t"]
    rows = [[*key, k["PAYMENT"], k["DEPOSIT"], k["REFUND"], k["DEP_RET"],
             k["PAYMENT"] + k["DEPOSIT"] - k["REFUND"] - k["DEP_RET"]] for key, k in sorted(got.items())]
    return Table("Money received and paid back",
                 [Col("Guest house"), Col("Payment mode"), money("Received"), money("Deposits taken"), money("Refunds"),
                  money("Deposits returned"), money("Net")], rows, "Rooms and restaurant together, by business date.")


def documents_table(s: Scope) -> Table:
    rows = [[d.kind, d.number, d.date, d.property.short_name, d.buyer, d.buyer_gstin, d.against, d.status,
             d.sign * d.taxable, d.sign * d.cgst, d.sign * d.sgst, d.sign * d.total] for d in documents(s)]
    return Table("GST bill register",
                 [Col("Document"), Col("Number"), Col("Date", "date"), Col("Guest house"), Col("Billed to"),
                  Col("Buyer GSTIN"), Col("Against"), Col("Status"), money("Taxable"), money("CGST"), money("SGST"),
                  money("Total")], rows,
                 "Stay invoices, restaurant bills and credit notes. Credit notes are minus.")


def dues_table(s: Scope) -> Table:
    rows = []
    for r in B.credit_invoices(Invoice.objects.filter(property__in=s.ids)):
        i = r["invoice"]
        rows.append([i.account.name, i.number, i.date, i.due_date, i.property.short_name, i.guest_name, r["age"],
                     r["bucket"], i.total_amount, r["paid"], r["due"]])
    rows.sort(key=lambda r: (r[0], r[2]))
    return Table("Department dues",
                 [Col("Department / company"), Col("Invoice"), Col("Date", "date"), Col("Due by", "date"),
                  Col("Guest house"), Col("Guest"), count("Days old", False), Col("Age group"), money("Bill"),
                  money("Paid"), money("Due")], rows,
                 f"Unpaid bills as they stand today, {timezone.localdate():%d %b %Y}, whatever period is chosen.")


def cash_table(s: Scope) -> Table:
    rows = [[c.property.short_name, c.date, c.opening_cash, c.cash_net, c.expected_cash, c.counted_cash, c.difference,
             c.difference_reason, c.deposited, c.closing_cash, c.closed_by.get_full_name() if c.closed_by_id else ""]
            for c in DayClose.objects.filter(property__in=s.ids, date__range=(s.start, s.end),
                                             status=DayClose.Status.CLOSED)
            .select_related("property", "closed_by").order_by("property__name", "date")]
    return Table("Night audit and cash count",
                 [Col("Guest house"), Col("Day", "date"), money("Opening cash", False), money("Cash in less out"),
                  money("Expected", False), money("Counted", False), money("Difference"), Col("Reason"),
                  money("To bank"), money("Left in drawer", False), Col("Closed by")], rows,
                 "Closed days only. A minus difference means cash was short.")


def rate_card_table(s: Scope) -> Table:
    rows = [[t.property.name, t.room_category.name, str(t.guest_category or "All guests"), str(t.season or "All year"),
             t.base_rate, t.extra_adult]
            for t in Tariff.objects.filter(property__in=s.ids, is_active=True)
            .select_related("property", "room_category", "guest_category", "season")
            .order_by("property__name", "room_category__display_order", "guest_category__name", "season")]
    return Table("Rate card", [Col("Guest house"), Col("Room type"), Col("Guest category"), Col("Season"),
                               money("Rate per night", False), money("Extra adult", False)], rows,
                 "The rates in force now, before GST and before any price change for chosen nights.")


def _reviews(s: Scope):
    return FB.counted().filter(property__in=s.ids, date__range=(s.start, s.end))


def ratings_table(s: Scope) -> Table:
    qs = _reviews(s)
    found = {r["property"]: r for r in qs.order_by().values("property").annotate(
        n=Count("id"), avg=Avg("rating"), happy=Count("id", filter=Q(rating__gte=Review.HAPPY)),
        low=Count("id", filter=Q(rating__lte=Review.LOW)), waiting=Count("id", filter=FB.NEEDS_REPLY),
        **{f"avg_{a}": Avg(a) for a in Review.AREAS})}
    asked = dict(FeedbackRequest.objects.filter(booking__property__in=s.ids, asked_at__date__range=(s.start, s.end))
                 .order_by().values("booking__property").annotate(n=Count("id")).values_list("booking__property", "n"))
    rows = []
    for p in s.props:
        r = found.get(p.id)
        if r is None and p.id not in asked:
            continue
        r = r or {}
        n = r.get("n", 0)
        rows.append([p.name, str(p.cluster), n, FB.one(r.get("avg")), percent(r.get("happy", 0), n), r.get("low", 0),
                     r.get("waiting", 0), *[FB.one(r.get(f"avg_{a}")) for a in Review.AREAS], asked.get(p.id, 0)])
    t = Table("Guest ratings by guest house",
              [Col("Guest house"), Col("Cluster"), count("Reviews"), Col("Average", "rating"),
               Col("Happy guests %", "percent"), count("1-2 stars"), count("Waiting for reply"),
               *[Col(n, "rating") for n in Review.AREAS.values()], count("Guests asked")], rows,
              "Stars from 1 to 5, all sources. Happy guests gave 4 or 5 stars. Guest houses with no review and no "
              "guest asked are left out.")
    if t.totals:
        f = FB.figures(qs)
        t.totals[3], t.totals[4] = f["average"], percent(f["happy"], f["reviews"])
        t.totals[7:11] = [a["average"] for a in f["areas"]]
    return t


def feedback_table(s: Scope) -> Table:
    rows = [[r.date, r.property.short_name, r.guest_name, r.get_source_display(), r.rating, r.comment, r.reply,
             r.replied_by.get_full_name() if r.replied_by_id else ""]
            for r in _reviews(s).select_related("property", "replied_by")]
    return Table("Guest feedback", [Col("Date", "date"), Col("Guest house"), Col("Guest"), Col("Source"),
                                    count("Stars", False), Col("What the guest wrote"), Col("Reply"),
                                    Col("Replied by")], rows)


# key: (name, what it shows, function)
REPORTS = {
    "guest-houses": ("Occupancy and revenue by guest house", "Room nights, occupancy, ADR, RevPAR and revenue of each "
                     "guest house", lambda s: property_table(Figures(s))),
    "clusters": ("Cluster summary", "The same figures added up for each cluster", lambda s: cluster_table(Figures(s))),
    "daily": ("Daily occupancy and room revenue", "One line per day", lambda s: daily_table(Figures(s))),
    "revenue": ("Revenue by type", "Rooms, food, laundry, taxi and other income", revenue_table),
    "sites": ("Booking sites and commission", "Bookings, revenue and commission of each booking site",
              lambda s: source_table(Figures(s))),
    "bookings": ("Booking register", "Every booking with guest, dates, status and amount", bookings_table),
    "govt": ("Govt and complimentary stays", "Who stayed at govt rates, with requisition number and department",
             govt_table),
    "cancelled": ("Cancellations, no-shows and refunds", "Reason, refund and money kept", cancelled_table),
    "collections": ("Money received and paid back", "By guest house and payment mode", collections_table),
    "gst-bills": ("GST bill register", "Invoices, restaurant bills and credit notes with CGST and SGST",
                  documents_table),
    "dues": ("Department dues", "Unpaid department and company bills with their age", dues_table),
    "cash": ("Night audit and cash count", "Cash expected, counted and sent to the bank, day by day", cash_table),
    "ratings": ("Guest ratings by guest house", "Average stars, happy guests and low ratings waiting for a reply",
                ratings_table),
    "feedback": ("Guest feedback", "Every review with its reply", feedback_table),
    "rate-card": ("Rate card", "Every room type with its rates", rate_card_table),
}
