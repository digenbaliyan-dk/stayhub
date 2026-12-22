"""
Property managers may change rates by up to 15% (as in the demo) in databases set up before this module.
Without this row every change they make would wait for approval. The Super admin can change it.
"""

from django.db import migrations


def add(apps, schema_editor):
    ApprovalLimit = apps.get_model("users", "ApprovalLimit")
    kind = apps.get_model("users", "ApprovalType").objects.filter(code="RATE").first()
    role = apps.get_model("users", "Role").objects.filter(code="PM").first()
    if kind and role:  # an empty database gets it from seed_demo
        ApprovalLimit.objects.get_or_create(approval_type=kind, role=role, defaults={"max_percent": 15})


class Migration(migrations.Migration):
    dependencies = [("tariffs", "0003_rates_and_channels"), ("users", "0001_initial")]

    operations = [migrations.RunPython(add, migrations.RunPython.noop)]
