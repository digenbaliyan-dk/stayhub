"""
Bring old data in from Excel.

    python manage.py import_excel --template properties.xlsx   # write a blank template to fill in
    python manage.py import_excel properties.xlsx               # check and load it
    python manage.py import_excel properties.xlsx --dry-run     # check only, save nothing

The template has one sheet, "Properties", with one row per guest house and one
column per room category (the number of rooms or dorm beds). Existing guest
houses (matched on Code) are updated; new ones are created under their cluster.
Every row is checked first; if any row has an error, nothing is saved.

More sheets (guests, accounts, past bookings) follow the same pattern and can
be added here as the department shares its old files.
"""

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from openpyxl import Workbook, load_workbook

from apps.org.models import Cluster, OrgUnit, Property
from apps.rooms.models import PropertyRoomCategory, RoomCategory

BASE_COLUMNS = ["Code", "Name", "Short name", "Cluster", "Phone", "Email", "GSTIN", "Address"]


class Command(BaseCommand):
    help = "Import guest houses and their room counts from an Excel file."

    def add_arguments(self, parser):
        parser.add_argument("file", nargs="?")
        parser.add_argument("--template", metavar="OUT.xlsx", help="Write a blank template and stop.")
        parser.add_argument("--dry-run", action="store_true")

    def handle(self, *args, **o):
        cats = list(RoomCategory.objects.order_by("display_order"))
        if o["template"]:
            return self.write_template(o["template"], cats)
        if not o["file"]:
            raise CommandError("Give the Excel file to import, or --template OUT.xlsx")
        ws = load_workbook(o["file"], data_only=True)["Properties"]
        header = [str(c.value).strip() if c.value else "" for c in ws[1]]
        missing = [c for c in BASE_COLUMNS[:4] if c not in header]
        if missing:
            raise CommandError(f"Missing columns: {', '.join(missing)}")
        clusters = {str(c).replace(" cluster", "").lower(): c for c in Cluster.objects.select_related("org_unit")}
        errors, rows = [], []
        for i, values in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
            row = dict(zip(header, values))
            if not any(values):
                continue
            cl = clusters.get(str(row.get("Cluster") or "").strip().lower())
            if not row.get("Code") or not row.get("Name"):
                errors.append(f"Row {i}: Code and Name are required")
            if not cl:
                errors.append(f"Row {i}: unknown cluster '{row.get('Cluster')}'")
            counts = {}
            for cat in cats:
                v = row.get(cat.code)
                if v not in (None, ""):
                    try:
                        counts[cat] = int(v)
                    except (TypeError, ValueError):
                        errors.append(f"Row {i}: {cat.code} must be a whole number")
            rows.append((row, cl, counts))
        if errors:
            raise CommandError("Nothing imported. Fix these rows:\n  " + "\n  ".join(errors))
        with transaction.atomic():
            for row, cl, counts in rows:
                self.save_row(row, cl, counts)
            if o["dry_run"]:
                transaction.set_rollback(True)
        verb = "Checked (dry run, nothing saved)" if o["dry_run"] else "Imported"
        self.stdout.write(self.style.SUCCESS(f"{verb}: {len(rows)} guest houses."))

    def save_row(self, row, cluster, counts):
        code = str(row["Code"]).strip()
        unit, _ = OrgUnit.objects.update_or_create(
            code=code, defaults={"name": row["Name"], "level": 4, "parent": cluster.org_unit})
        prop, _ = Property.objects.update_or_create(org_unit=unit, defaults={
            "name": row["Name"], "short_name": row.get("Short name") or row["Name"], "cluster": cluster,
            "phone": row.get("Phone") or "", "email": row.get("Email") or "", "gstin": row.get("GSTIN") or "",
            "address": row.get("Address") or ""})
        for cat, n in counts.items():
            PropertyRoomCategory.objects.update_or_create(property=prop, room_category=cat, defaults={"count": n})

    def write_template(self, path, cats):
        wb = Workbook()
        ws = wb.active
        ws.title = "Properties"
        ws.append(BASE_COLUMNS + [c.code for c in cats])
        for p in Property.objects.select_related("org_unit", "cluster__org_unit")[:3]:
            counts = {r.room_category.code: r.count for r in p.room_categories.all()}
            ws.append([p.org_unit.code, p.name, p.short_name, str(p.cluster).replace(" cluster", ""), p.phone,
                       p.email, p.gstin, p.address] + [counts.get(c.code, "") for c in cats])
        wb.save(path)
        self.stdout.write(self.style.SUCCESS(f"Template written to {path} (with 3 example rows)."))
