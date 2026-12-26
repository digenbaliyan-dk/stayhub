"""
Databases set up before this module: head office may approve bookings above a credit limit.

Nothing is added to an empty database: seed_demo loads it there. An existing CREDIT limit is kept.
"""

from django.db import migrations


def add(apps, schema_editor):
    ApprovalType = apps.get_model("users", "ApprovalType")
    ApprovalLimit = apps.get_model("users", "ApprovalLimit")
    role = apps.get_model("users", "Role").objects.filter(code="HOA").first()
    if role is None:
        return
    kind, _ = ApprovalType.objects.get_or_create(code="CREDIT", defaults={"name": "Credit over limit"})
    if not ApprovalLimit.objects.filter(approval_type=kind).exists():
        ApprovalLimit.objects.create(approval_type=kind, role=role)


class Migration(migrations.Migration):
    dependencies = [("corporate", "0001_initial"), ("users", "0001_initial")]

    operations = [migrations.RunPython(add, migrations.RunPython.noop)]
