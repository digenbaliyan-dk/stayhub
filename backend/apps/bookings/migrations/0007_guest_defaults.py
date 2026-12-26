"""
Databases set up before the Guests screen: search keys for mobile numbers, more block reasons, and head
office may allow a booking for a blocked guest.

On an empty database only the first part runs, and finds nothing: seed_demo loads the rest there.
"""

from django.db import migrations


def add(apps, schema_editor):
    Guest = apps.get_model("bookings", "Guest")
    batch = []
    for g in Guest.objects.only("id", "mobile").iterator(chunk_size=1000):
        digits = "".join(c for c in g.mobile or "" if c in "0123456789")  # the same rule as models.mobile_key
        g.mobile_key = digits[-10:] if len(digits) >= 8 else ""
        batch.append(g)
        if len(batch) == 1000:
            Guest.objects.bulk_update(batch, ["mobile_key"], batch_size=200)
            batch = []
    Guest.objects.bulk_update(batch, ["mobile_key"], batch_size=200)

    role = apps.get_model("users", "Role").objects.filter(code="HOA").first()
    if role is None:
        return
    ApprovalType = apps.get_model("users", "ApprovalType")
    ApprovalLimit = apps.get_model("users", "ApprovalLimit")
    kind, _ = ApprovalType.objects.get_or_create(code="BLOCKED", defaults={"name": "Blocked guest"})
    if not ApprovalLimit.objects.filter(approval_type=kind).exists():
        ApprovalLimit.objects.create(approval_type=kind, role=role)
    Reason = apps.get_model("guests", "GuestBlockReason")
    for code, name in [("DAMAGE", "Damage to property"), ("OTHER", "Other")]:
        Reason.objects.get_or_create(code=code, defaults={"name": name})
    apps.get_model("system_settings", "GeneralSetting").objects.get_or_create(key="guest_vip_spend", defaults={
        "value": "40000", "value_type": "int",
        "description": "Guests who spent this much (Rs) are listed with the VIPs. 0 = only those marked VIP"})


class Migration(migrations.Migration):
    dependencies = [("bookings", "0006_guest_profiles"), ("guests", "0004_account_names"), ("users", "0001_initial"),
                    ("system_settings", "0002_initial")]

    operations = [migrations.RunPython(add, migrations.RunPython.noop)]
