"""
Working sheets for the monthly GSTR-1 return, from the bills StayHub has issued.

A hotel stay is taxed where the guest house is, so every supply is within the state (CGST + SGST) and
the tables for sales to other states stay empty. The sheets follow the tables of the return; the
accountant checks them and enters or uploads them. Not covered: tax on advances (table 11),
sales through booking sites (table 14) and changes to earlier months.
"""

from __future__ import annotations

from collections import defaultdict
from decimal import Decimal

from apps.billing.services import ZERO

from .docs import Doc, documents, net
from .scope import Scope
from .table import Col, Table

M = "money"  # added up at the bottom; "value" is money that is not (an invoice may take two lines)


def _t(title, cols, rows, note=""):
    return Table(title, [Col(c, M if k == "value" else k, k == M) for c, k in cols], rows, note)


def tables(s: Scope, docs: list[Doc] | None = None) -> list[tuple[str, Table]]:
    docs = documents(s) if docs is None else docs
    b2b, cdnr = [], []
    b2cs, nil = defaultdict(lambda: [ZERO] * 3), defaultdict(lambda: ZERO)
    hsn: dict[tuple, list[Decimal]] = defaultdict(lambda: [ZERO] * 4)
    for d in docs:
        reg = bool(d.buyer_gstin)
        for p in d.parts:
            if not p.taxable:
                continue
            h = hsn[(d.seller_gstin, "B2B" if reg else "B2C", p.sac, p.rate)]
            for i, v in enumerate((p.quantity, p.taxable, p.cgst, p.sgst)):
                h[i] += d.sign * v
            if not p.rate:
                nil[(d.seller_gstin, "Registered" if reg else "Unregistered")] += d.sign * p.taxable
            elif reg:
                money = [p.rate, p.taxable, p.cgst, p.sgst]
                if d.credit:
                    cdnr.append([d.seller_gstin, d.buyer_gstin, d.buyer, d.number, d.date, d.against, d.against_date,
                                 d.place, d.total, *money])
                else:
                    b2b.append([d.seller_gstin, d.buyer_gstin, d.buyer, d.number, d.date, d.total, d.place, "N",
                                "Regular", *money])
            else:
                row = b2cs[(d.seller_gstin, d.place, p.rate)]
                for i, v in enumerate((p.taxable, p.cgst, p.sgst)):
                    row[i] += d.sign * v
    tax = [("Rate %", "percent"), ("Taxable value", M), ("CGST", M), ("SGST", M)]
    seller = ("Our GSTIN", "text")
    series: dict[tuple, list[Doc]] = defaultdict(list)
    for d in docs:
        series[(d.seller_gstin, "Credit notes" if d.credit else "Invoices", d.number.rsplit("/", 1)[0])].append(d)
    issued = [[*k, min(x.number for x in v), max(x.number for x in v), len(v)] for k, v in sorted(series.items())]
    summary = [[name, sum(1 for d in docs if d.kind == name), *(net([d for d in docs if d.kind == name], w)
                                                                for w in ("taxable", "cgst", "sgst", "total"))]
               for name in ("Invoice", "Restaurant bill", "Credit note")]
    return [
        ("Summary", _t("GSTR-1 working: summary", [("Documents", "text"), ("Number", "int"), ("Taxable value", M),
                                                  ("CGST", M), ("SGST", M), ("Total", M)], summary,
                       "Credit notes are minus. Advances (table 11) and sales through booking sites (table 14) are "
                       "not worked out here.")),
        ("4 B2B", _t("Table 4: bills to GST-registered buyers",
                     [seller, ("Buyer GSTIN", "text"), ("Buyer", "text"), ("Invoice no.", "text"), ("Date", "date"),
                      ("Invoice value", "value"), ("Place of supply", "text"), ("Reverse charge", "text"),
                      ("Invoice type", "text"), *tax], b2b, "One line per invoice and GST rate.")),
        ("7 B2C", _t("Table 7: bills to everyone else, by rate", [seller, ("Place of supply", "text"), *tax],
                     [[k[0], k[1], k[2], *v] for k, v in sorted(b2cs.items())], "Less their credit notes.")),
        ("9B Credit notes", _t("Table 9B: credit notes to GST-registered buyers",
                               [seller, ("Buyer GSTIN", "text"), ("Buyer", "text"), ("Credit note no.", "text"),
                                ("Date", "date"), ("Against invoice", "text"), ("Invoice date", "date"),
                                ("Place of supply", "text"), ("Note value", "value"), *tax], cdnr)),
        ("8 Exempt", _t("Table 8: supplies without GST", [seller, ("Buyers", "text"), ("Value", M)],
                        [[*k, v] for k, v in sorted(nil.items())])),
        ("12 HSN", _t("Table 12: summary by SAC", [seller, ("Buyers", "text"), ("SAC", "text"), ("Rate %", "percent"),
                                                   ("Quantity", "int"), ("Taxable value", M), ("CGST", M), ("SGST", M)],
                      [[*k, *v] for k, v in sorted(hsn.items())], "Registered (B2B) and other (B2C) buyers apart.")),
        ("13 Documents", _t("Table 13: documents issued", [seller, ("Kind", "text"), ("Series", "text"),
                                                           ("From", "text"), ("To", "text"), ("Number", "int")],
                            issued, "A cancelled invoice is still an issued document; its credit note reverses it.")),
    ]
