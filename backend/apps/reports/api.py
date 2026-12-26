"""
Reports and accounting exports API.

    GET  /api/reports/options/        clusters, guest houses and the list of reports
    GET  /api/reports/mis/            figures and charts for the period, compared with the one before
    GET  /api/reports/mis/file/       the same as a PDF
    GET  /api/reports/<key>/          one report (the first rows, for the screen)
    GET  /api/reports/<key>/file/     ?as=xlsx | pdf   the whole report

    GET  /api/accounting/preview/     what would go to Tally and the state system, and what to check first
    GET  /api/accounting/history/     files made so far
    POST /api/accounting/export/      {"what": "tally" | "ledgers" | "state" | "state-csv", ...}  make a file
    GET  /api/accounting/gst/         GSTR-1 working on screen; /gst/file/ as Excel
    GET  /api/accounting/ledgers/     ledger names; POST /ledgers/<id>/ to change one

All take date_from, date_to, cluster and property, and cover only the user's part of the organisation.
Reports need the Reports module. Accounting needs Accounts: view to look, full to make files or
change ledger names.
"""

from __future__ import annotations

from collections import Counter
from decimal import Decimal

from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.permissions import BasePermission
from rest_framework.response import Response

from apps.billing.pdf import _inr
from apps.core.scoping import can_edit_model, can_view, scope_queryset
from apps.finance.models import LedgerMapping
from apps.org.models import Cluster, Property

from . import catalogue as C
from . import gst, ledger, state, tally
from .docs import documents
from .mis import Figures, percent
from .models import AccountingExport
from .scope import Scope, read_scope
from .table import PDF_ROWS, Col, Table, pdf, workbook

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
SCREEN_ROWS = 200


def attachment(data: bytes, name: str, kind: str) -> HttpResponse:
    r = HttpResponse(data, content_type=kind)
    r["Content-Disposition"] = f'attachment; filename="{name}"'
    return r


class ReportsAccess(BasePermission):
    message = "Your role does not allow reports."

    def has_permission(self, request, view) -> bool:
        return can_view(request.user, view.module)


class ReportsViewSet(viewsets.ViewSet):
    module = "REPORTS"
    permission_classes = [ReportsAccess]
    lookup_value_regex = "[a-z-]+"

    @extend_schema(responses=OpenApiTypes.OBJECT)
    @action(detail=False, methods=["get"])
    def options(self, request):
        return Response({**places(request.user), "reports": [{"key": k, "name": n, "about": a}
                                                             for k, (n, a, _) in C.REPORTS.items()]})

    @extend_schema(responses=OpenApiTypes.OBJECT)
    @action(detail=False, methods=["get"])
    def mis(self, request):
        s = read_scope(request.query_params, request.user)
        now, before = Figures(s), Figures(s.before())
        k, old = now.kpis(), before.kpis()
        change = {x: round(k[x] - old[x], 1) for x in ("occupancy", "direct")}
        change.update({x: percent(k[x] - old[x], old[x]) if old[x] else None
                       for x in ("adr", "revpar", "room_revenue", "other_revenue", "commission")})
        many = len(s.props) > 1
        return Response({
            "scope": s.name, "period": s.period, "days": s.days, "compared_with": s.before().period, "kpis": k,
            "change": change, "daily": C.daily_table(now).json(), "sites": C.source_table(now).json(),
            "room_types": C.category_table(now).json(),
            "clusters": C.cluster_table(now).json() if many else None,
            "guest_houses": C.property_table(now).json() if many else None})

    @extend_schema(responses={(200, "application/pdf"): OpenApiTypes.BINARY})
    @action(detail=False, methods=["get"], url_path="mis/file")
    def mis_file(self, request):
        s = read_scope(request.query_params, request.user)
        return attachment(mis_pdf(s), f"MIS_{s.slug}.pdf", "application/pdf")

    def _report(self, request, pk) -> tuple[Scope, Table]:
        if pk not in C.REPORTS:
            raise NotFound("There is no such report.")
        s = read_scope(request.query_params, request.user)
        return s, C.REPORTS[pk][2](s)

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def retrieve(self, request, pk=None):
        s, t = self._report(request, pk)
        return Response({"scope": s.name, "period": s.period, **t.json(SCREEN_ROWS)})

    @extend_schema(responses={(200, XLSX): OpenApiTypes.BINARY})
    @action(detail=True, methods=["get"])
    def file(self, request, pk=None):
        s, t = self._report(request, pk)
        name, sub = f"{pk}_{s.slug}", f"{s.name}, {s.period}"
        if request.query_params.get("as") == "pdf":
            if len(t.rows) > PDF_ROWS:
                raise ValidationError({"detail": f"This report has {len(t.rows):,} lines, too many for a PDF. Take the "
                                                 "Excel file, or choose fewer days or one guest house."})
            return attachment(pdf(t.title, sub, [t]), f"{name}.pdf", "application/pdf")
        return attachment(workbook([("Report", t)], sub), f"{name}.xlsx", XLSX)


def places(user) -> dict:
    """Clusters and guest houses to choose from. A guest house user has just the one."""
    return {
        "clusters": [{"id": c.id, "name": str(c)} for c in
                     scope_queryset(Cluster.objects.filter(is_active=True), user).select_related("org_unit")],
        "properties": [{"id": p.id, "name": p.name, "cluster": p.cluster_id} for p in
                       scope_queryset(Property.objects.filter(is_active=True), user).order_by("name")],
    }


def mis_pdf(s: Scope) -> bytes:
    f, before = Figures(s), Figures(s.before())
    k, old = f.kpis(), before.kpis()

    def row(label, key, kind):
        def text(v):
            return f"{v}%" if kind == "percent" else f"Rs {_inr(v)}"
        return [label, text(k[key]), text(old[key])]

    figures = Table("Main figures", [Col("Figure"), Col("This period"), Col(f"Before ({s.before().period})")], [
        row("Occupancy", "occupancy", "percent"), row("Average room rate (ADR)", "adr", "money"),
        row("RevPAR", "revpar", "money"), row("Room revenue", "room_revenue", "money"),
        row("Food and other revenue", "other_revenue", "money"), row("OTA commission", "commission", "money"),
        row("Revenue from direct bookings", "direct", "percent")])
    tables = [figures]
    if len(s.props) > 1:
        tables += [C.cluster_table(f), C.source_table(f), C.category_table(f), C.property_table(f)]
    else:
        tables += [C.source_table(f), C.category_table(f)]
    if s.days <= 31:
        tables.append(C.daily_table(f))
    return pdf("Management report (MIS)", f"{s.name}, {s.period}", tables)


# Accounting -------------------------------------------------------------------------------------------

class LedgerIn(serializers.ModelSerializer):
    class Meta:
        model = LedgerMapping
        fields = ["tally_ledger", "tally_group", "per_property", "state_head_code"]

    def validate_tally_ledger(self, v):
        if not v.strip():
            raise serializers.ValidationError("Enter the ledger name.")
        return v.strip()


class ExportIn(serializers.Serializer):
    what = serializers.ChoiceField(choices=["tally", "ledgers", "state", "state-csv"])
    again = serializers.BooleanField(default=False, help_text="These days were exported before; make the file anyway.")


def export_row(e: AccountingExport) -> dict:
    return {"id": e.id, "system": e.system, "system_name": e.get_system_display(), "scope": e.org_unit.name,
            "date_from": e.date_from, "date_to": e.date_to, "vouchers": e.vouchers, "total": e.total,
            "file_name": e.file_name, "created_at": e.created_at,
            "created_by_name": e.created_by.get_full_name() if e.created_by_id else ""}


def may_export(user) -> bool:
    return can_edit_model(user, AccountingExport)


class AccountingViewSet(viewsets.ViewSet):
    module = "ACCOUNTS"
    permission_classes = [ReportsAccess]

    def _need_full(self, request):
        if not may_export(request.user):
            raise PermissionDenied("Only head office Accounts can do this.")

    @extend_schema(responses=OpenApiTypes.OBJECT)
    @action(detail=False, methods=["get"])
    def options(self, request):
        return Response({**places(request.user), "may_export": may_export(request.user),
                         "groups": LedgerMapping.GROUPS})

    @extend_schema(responses=OpenApiTypes.OBJECT)
    @action(detail=False, methods=["get"])
    def preview(self, request):
        s = read_scope(request.query_params, request.user, closed=True)
        led = ledger.Ledgers()
        vs = ledger.vouchers(s, led)
        now = ledger.digest(vs)
        rows = ledger.balances(vs)
        earlier = []
        for system in AccountingExport.System.values:
            for e in ledger.earlier_exports(system, s):
                same = (e.org_unit_id, e.date_from, e.date_to) == (s.unit.id, s.start, s.end)
                earlier.append({**export_row(e), "changed": e.digest != now if same else None})
        return Response({
            "scope": s.name, "period": s.period, "vouchers": len(vs), "types": Counter(v.type for v in vs),
            "ledgers": [{"name": x.name, "group": x.group, "code": x.code, "debit": d, "credit": c, "entries": n}
                        for x, d, c, n in rows],
            "debit": sum((r[1] for r in rows), Decimal(0)), "credit": sum((r[2] for r in rows), Decimal(0)),
            "no_code": sum(1 for r in rows if not r[0].code), "checks": ledger.checks(s, led, vs), "earlier": earlier})

    @extend_schema(responses=OpenApiTypes.OBJECT)
    @action(detail=False, methods=["get"])
    def history(self, request):
        qs = scope_queryset(AccountingExport.objects.select_related("org_unit", "created_by"), request.user)
        return Response([export_row(e) for e in qs[:100]])

    @extend_schema(request=ExportIn, responses={(200, "application/octet-stream"): OpenApiTypes.BINARY})
    @action(detail=False, methods=["post"])
    @transaction.atomic
    def export(self, request):
        self._need_full(request)
        d = ExportIn(data=request.data)
        d.is_valid(raise_exception=True)
        what = d.validated_data["what"]
        s = read_scope(request.data, request.user, closed=True)
        led = ledger.Ledgers()
        vs = ledger.vouchers(s, led)
        if not vs:
            raise ValidationError({"detail": "There are no bills or payments in this period."})
        if what == "ledgers":  # names only: nothing goes into the books
            return attachment(tally.masters_xml([r[0] for r in ledger.balances(vs)]), f"Tally-ledgers_{s.slug}.xml",
                              "application/xml")
        stop = [c["text"] for c in ledger.checks(s, led, vs) if c["stop"]]
        if stop:
            raise ValidationError({"detail": " ".join(stop)})
        system = "TALLY" if what == "tally" else "STATE"
        if not d.validated_data["again"] and ledger.earlier_exports(system, s):
            raise ValidationError({"detail": "Some of these days were exported before. Tick the box to make the file "
                                             "again."})
        if what == "tally":
            data, name, kind = tally.vouchers_xml(vs), f"Tally-vouchers_{s.slug}.xml", "application/xml"
        elif what == "state":
            data, name, kind = state.excel(s, vs), f"State-accounts_{s.slug}.xlsx", XLSX
        else:
            data, name, kind = state.csv_file(vs), f"State-accounts_{s.slug}.csv", "text/csv"
        AccountingExport.objects.create(system=system, org_unit=s.unit, date_from=s.start, date_to=s.end,
                                        vouchers=len(vs), total=sum((v.total for v in vs), Decimal(0)),
                                        digest=ledger.digest(vs), file_name=name[:120], created_by=request.user)
        return attachment(data, name, kind)

    def _gst(self, request):
        s = read_scope(request.query_params, request.user, closed=True)
        docs = documents(s)
        notes = []
        none = sum(1 for d in docs if not d.seller_gstin)
        if none:
            notes.append(f"{none:,} documents carry no GSTIN of ours. Enter it on the guest house page or in the "
                         "organisation profile before more bills are made.")
        if any(len(p.sac) < 6 for d in docs for p in d.parts):
            notes.append("SAC codes have 4 digits. A business with turnover above Rs 5 crore must report 6, for "
                         "example 996311 for rooms. The Super admin changes them in Django admin (SAC or HSN codes).")
        return s, gst.tables(s, docs), notes

    @extend_schema(responses=OpenApiTypes.OBJECT)
    @action(detail=False, methods=["get"])
    def gst(self, request):
        s, sheets, notes = self._gst(request)
        return Response({"scope": s.name, "period": s.period, "notes": notes,
                         "tables": [{"key": k, **t.json(SCREEN_ROWS)} for k, t in sheets]})

    @extend_schema(responses={(200, XLSX): OpenApiTypes.BINARY})
    @action(detail=False, methods=["get"], url_path="gst/file")
    def gst_file(self, request):
        s, sheets, _ = self._gst(request)
        return attachment(workbook(sheets, f"{s.name}, {s.period}"), f"GSTR-1-working_{s.slug}.xlsx", XLSX)

    @extend_schema(responses=OpenApiTypes.OBJECT)
    @action(detail=False, methods=["get"])
    def ledgers(self, request):
        rows = LedgerMapping.objects.filter(is_active=True).select_related("charge_head", "payment_mode").order_by("id")
        return Response({"may_edit": may_export(request.user), "groups": LedgerMapping.GROUPS,
                         "rows": [ledger_row(m) for m in rows]})

    @extend_schema(request=LedgerIn, responses=OpenApiTypes.OBJECT)
    @action(detail=False, methods=["post"], url_path=r"ledgers/(?P<mapping>\d+)")
    def change_ledger(self, request, mapping=None):
        self._need_full(request)
        s = LedgerIn(get_object_or_404(LedgerMapping, pk=mapping), data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        return Response(ledger_row(s.save(updated_by=request.user)))


def ledger_row(m: LedgerMapping) -> dict:
    kind = "fixed" if m.purpose else "income" if m.charge_head_id else "money"
    return {"id": m.id, "kind": kind, "purpose": m.purpose,
            "what": m.get_purpose_display() if m.purpose else str(m.charge_head or m.payment_mode or ""),
            "tally_ledger": m.tally_ledger, "tally_group": m.tally_group, "per_property": m.per_property,
            "state_head_code": m.state_head_code}
