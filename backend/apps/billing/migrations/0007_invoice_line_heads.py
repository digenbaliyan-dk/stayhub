"""Give the lines of invoices already issued their charge head, taken from the folio charge they came from."""

from django.db import migrations


def fill(apps, schema_editor):
    Line = apps.get_model("billing", "InvoiceLine")
    Charge = apps.get_model("billing", "FolioCharge")
    todo = Line.objects.filter(charge_head=None)
    if not todo.exists():
        return
    heads = {}
    for c in Charge.objects.filter(booking__invoices__isnull=False).distinct().iterator():
        heads[(c.booking_id, c.date, c.description, c.total)] = c.charge_head_id
    found = []
    for ln in todo.select_related("invoice").iterator():
        ln.charge_head_id = heads.get((ln.invoice.booking_id, ln.date, ln.description, ln.total))
        if ln.charge_head_id:
            found.append(ln)
    Line.objects.bulk_update(found, ["charge_head"], batch_size=500)


class Migration(migrations.Migration):
    dependencies = [("billing", "0006_accounting")]
    operations = [migrations.RunPython(fill, migrations.RunPython.noop)]
