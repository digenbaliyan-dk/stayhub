"""Adds the two night audit times to databases set up before the night audit existed."""

from django.db import migrations

SETTINGS = [
    ("night_audit_from", "21:00", "Earliest time a guest house can close the day on the day itself"),
    ("night_audit_cutoff", "06:00", "Until this time, entries after midnight count on the day before if it is not "
                                    "closed yet"),
]


def add(apps, schema_editor):
    GeneralSetting = apps.get_model("system_settings", "GeneralSetting")
    if not GeneralSetting.objects.exists():
        return  # a new database: seed_demo adds them
    for key, value, text in SETTINGS:
        GeneralSetting.objects.get_or_create(key=key, defaults={"value": value, "value_type": "time",
                                                                "description": text})


class Migration(migrations.Migration):
    dependencies = [("nightaudit", "0001_initial"), ("system_settings", "0002_initial")]

    operations = [migrations.RunPython(add, migrations.RunPython.noop)]
