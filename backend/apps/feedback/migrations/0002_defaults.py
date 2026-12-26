"""
Databases set up before the Feedback screen: the front desk and Accounts may look at it, and the two settings.

On an empty database this does nothing: seed_demo loads all of it there.
"""

from django.db import migrations

SETTINGS = [
    ("feedback_message", "Namaste {guest}, thank you for staying at {place}. Please tell us how it was, it takes one "
                         "minute: {link}", "Message that asks a guest for feedback. Keep {link}; {guest} and {place} "
                                           "are filled in"),
    ("public_web_address", "", "Web address guests can open, e.g. https://stayhub.example.gov.in. Empty = the "
                               "address staff use"),
]


def add(apps, schema_editor):
    module = apps.get_model("users", "Module").objects.filter(code="FEEDBACK").first()
    if module is None:
        return
    Right = apps.get_model("users", "RolePermission")
    for role in apps.get_model("users", "Role").objects.filter(code__in=["FD", "ACC"]):
        right, _ = Right.objects.get_or_create(role=role, module=module, defaults={"access": "VIEW"})
        if right.access == "NONE":
            right.access = "VIEW"
            right.save(update_fields=["access"])
    Setting = apps.get_model("system_settings", "GeneralSetting")
    for key, value, text in SETTINGS:
        Setting.objects.get_or_create(key=key, defaults={"value": value, "description": text})


class Migration(migrations.Migration):
    dependencies = [("feedback", "0001_initial"), ("users", "0001_initial"), ("system_settings", "0002_initial")]

    operations = [migrations.RunPython(add, migrations.RunPython.noop)]
