"""
Files for TallyPrime (Import > Masters, then Import > Transactions).

Layout as in Tally's own XML samples (help.tallysolutions.com/sample-xml): debits are negative with
ISDEEMEDPOSITIVE "Yes", credits positive with "No". The groups named here are Tally's built-in ones.
Each voucher carries a fixed REMOTEID so that Tally can recognise one it already has.
"""

from __future__ import annotations

import re
from xml.sax.saxutils import escape, quoteattr

from .ledger import Ledger, Voucher

_BAD = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")


def _clean(x) -> str:
    return _BAD.sub("", str(x)).replace("₹", "Rs ").replace("·", "-")


def _tag(name: str, x) -> str:
    return f"<{name}>{escape(_clean(x))}</{name}>"


def _file(report: str, messages: list[str]) -> bytes:
    head = ('<?xml version="1.0" encoding="UTF-8"?>\n<ENVELOPE>\n<HEADER><TALLYREQUEST>Import Data</TALLYREQUEST></HEADER>\n'
            f"<BODY><IMPORTDATA>\n<REQUESTDESC><REPORTNAME>{report}</REPORTNAME></REQUESTDESC>\n<REQUESTDATA>\n")
    return (head + "\n".join(messages) + "\n</REQUESTDATA>\n</IMPORTDATA></BODY>\n</ENVELOPE>\n").encode()


def masters_xml(ledgers: list[Ledger]) -> bytes:
    out = []
    for x in {x.name: x for x in ledgers}.values():
        name = _clean(x.name)
        out.append(f'<TALLYMESSAGE xmlns:UDF="TallyUDF"><LEDGER NAME={quoteattr(name)} ACTION="Create">'
                   + _tag("NAME", name) + _tag("PARENT", x.group)
                   + _tag("ISBILLWISEON", "Yes" if x.billwise else "No") + "</LEDGER></TALLYMESSAGE>")
    return _file("All Masters", out)


def vouchers_xml(vs: list[Voucher]) -> bytes:
    out = []
    for v in vs:
        rows = []
        # Tally wants the debit side first in a payment, receipt and journal alike.
        for e in sorted(v.entries, key=lambda e: e.amount < 0):
            amount = f"{-e.amount:.2f}"
            bill = ""
            if e.bill:
                kind, ref = e.bill
                bill = ("<BILLALLOCATIONS.LIST>" + (_tag("NAME", ref) if ref else "") + _tag("BILLTYPE", kind)
                        + _tag("AMOUNT", amount) + "</BILLALLOCATIONS.LIST>")
            rows.append("<ALLLEDGERENTRIES.LIST>" + _tag("LEDGERNAME", e.ledger.name)
                        + _tag("ISDEEMEDPOSITIVE", "Yes" if e.amount > 0 else "No") + _tag("AMOUNT", amount) + bill
                        + "</ALLLEDGERENTRIES.LIST>")
        out.append(f'<TALLYMESSAGE xmlns:UDF="TallyUDF"><VOUCHER REMOTEID="stayhub-{v.uid}" VCHTYPE="{v.type}" '
                   'ACTION="Create">' + _tag("DATE", f"{v.date:%Y%m%d}") + _tag("VOUCHERTYPENAME", v.type)
                   + _tag("VOUCHERNUMBER", v.number) + _tag("REFERENCE", v.number)
                   + _tag("NARRATION", f"{v.property.short_name}: {v.narration}")
                   + "<PERSISTEDVIEW>Accounting Voucher View</PERSISTEDVIEW>" + "".join(rows)
                   + "</VOUCHER></TALLYMESSAGE>")
    return _file("Vouchers", out)
