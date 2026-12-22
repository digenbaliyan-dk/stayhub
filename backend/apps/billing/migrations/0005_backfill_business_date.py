"""Invoices made before the night audit existed count on the date printed on them."""

from django.db import migrations
from django.db.models import F


def backfill(apps, schema_editor):
    apps.get_model("billing", "Invoice").objects.update(business_date=F("date"))


class Migration(migrations.Migration):
    dependencies = [("billing", "0004_invoice_business_date")]

    operations = [migrations.RunPython(backfill, migrations.RunPython.noop)]
