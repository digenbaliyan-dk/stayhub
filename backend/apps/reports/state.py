"""
Files for the state accounts system.

The department has not given a file layout yet, so this is a plain one any system can read: a
head-wise summary per guest house, and every entry with its head code. When the real layout is
known, change ``COLS`` and ``rows`` here; the entries themselves stay the same.
"""

from __future__ import annotations

import csv
from collections import defaultdict
from io import StringIO

from apps.billing.services import ZERO

from .ledger import Voucher
from .scope import Scope
from .table import Col, Table, workbook

COLS = [Col("Date", "date"), Col("Guest house code"), Col("Guest house"), Col("Voucher type"), Col("Voucher no."),
        Col("State head code"), Col("Head"), Col("Debit", "money", True), Col("Credit", "money", True),
        Col("Details")]


def rows(vs: list[Voucher]) -> list[list]:
    return [[v.date, v.property.org_unit.code, v.property.name, v.type, v.number, e.ledger.code, e.ledger.name,
             max(e.amount, ZERO), max(-e.amount, ZERO), v.narration] for v in vs for e in v.entries]


def summary(vs: list[Voucher]) -> Table:
    sums = defaultdict(lambda: [ZERO, ZERO])
    for v in vs:
        for e in v.entries:
            r = sums[(v.property.org_unit.code, v.property.name, e.ledger.code, e.ledger.name)]
            r[0 if e.amount > 0 else 1] += abs(e.amount)
    return Table("Head-wise summary", [Col("Guest house code"), Col("Guest house"), Col("State head code"), Col("Head"),
                                       Col("Debit", "money", True), Col("Credit", "money", True)],
                 [[*k, *v] for k, v in sorted(sums.items())])


def excel(s: Scope, vs: list[Voucher]) -> bytes:
    return workbook([("Summary", summary(vs)), ("Entries", Table("Entries", COLS, rows(vs)))], f"{s.name}, {s.period}")


def csv_file(vs: list[Voucher]) -> bytes:
    buf = StringIO()
    w = csv.writer(buf)
    w.writerow([c.name for c in COLS])
    for r in rows(vs):
        # A text that Excel would read as a formula gets a quote in front.
        w.writerow([r[0].strftime("%d-%m-%Y"), *("'" + x if isinstance(x, str) and x[:1] in "=+-@\t" and x else x
                                                 for x in r[1:])])
    return ("\ufeff" + buf.getvalue()).encode()  # the mark lets Excel show Hindi names correctly
