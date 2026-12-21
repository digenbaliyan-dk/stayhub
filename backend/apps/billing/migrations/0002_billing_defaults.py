"""
Billing defaults for databases set up before billing existed.

* Adds the "Online (payment gateway)" payment mode.
* Shortens unused invoice and receipt prefixes to the GST limit: a number may have at most
  16 characters (e.g. INV/SUKHAT/00001). Series that have already issued numbers are left alone.
"""

from django.db import migrations


def defaults(apps, schema_editor):
    PaymentMode = apps.get_model("finance", "PaymentMode")
    InvoiceSeries = apps.get_model("finance", "InvoiceSeries")
    if PaymentMode.objects.filter(code="ONLINE").exists() or not PaymentMode.objects.exists():
        pass
    else:
        PaymentMode.objects.create(code="ONLINE", name="Online (payment gateway)", needs_reference=True,
                                   settles_same_day=False)
    for s in InvoiceSeries.objects.filter(next_number=1).select_related("property__org_unit"):
        short = s.property.org_unit.code.replace("TRH-", "").replace("-", "")[:6].upper()
        want = f"{s.document_type}/{short}/"
        if len(s.prefix) + 5 > 16 and s.prefix != want:
            s.prefix = want
            s.save(update_fields=["prefix"])


class Migration(migrations.Migration):
    dependencies = [
        ("billing", "0001_initial"),
        ("bookings", "0003_payment_receipts"),
    ]

    operations = [migrations.RunPython(defaults, migrations.RunPython.noop)]
