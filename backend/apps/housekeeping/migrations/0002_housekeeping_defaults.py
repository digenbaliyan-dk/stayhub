"""
Housekeeping defaults for databases set up before housekeeping existed (seed_demo adds the same).

* Room status "Inspected, ready" (VI) and task type "Clean after repair".
* The linen and amenity items housekeeping counts.
* The "Housekeeping supervisor" role (level 5): gives out tasks, inspects rooms, closes tickets.

Nothing is added to an empty database: seed_demo loads everything there.
"""

from django.db import migrations

from apps.core import seed_data as D


def defaults(apps, schema_editor):
    RoomStatus = apps.get_model("rooms", "RoomStatus")
    TaskType = apps.get_model("rooms", "HousekeepingTaskType")
    LinenItem = apps.get_model("rooms", "LinenItem")
    Role = apps.get_model("users", "Role")
    Module = apps.get_model("users", "Module")
    RolePermission = apps.get_model("users", "RolePermission")
    if not RoomStatus.objects.exists():
        return
    for code, name, colour in D.ROOM_STATUSES:
        if not RoomStatus.objects.filter(code=code).exists():
            RoomStatus.objects.create(code=code, name=name, colour=colour)
    for code, name, mins in D.HK_TASK_TYPES:
        if not TaskType.objects.filter(code=code).exists():
            TaskType.objects.create(code=code, name=name, standard_minutes=mins)
    for code, name, kind, unit, per_room in D.LINEN_ITEMS:
        if not LinenItem.objects.filter(code=code).exists():
            LinenItem.objects.create(code=code, name=name, kind=kind, unit=unit, per_room=per_room)
    row = next(r for r in D.ROLES if r[0] == "HKS")
    if Role.objects.exists() and not Role.objects.filter(code="HKS").exists():
        role = Role.objects.create(code=row[0], name=row[1], level=row[2], description=row[3])
        rights = D.ROLE_PERMISSIONS["HKS"]
        for m in Module.objects.all():
            RolePermission.objects.create(role=role, module=m, access=rights.get(m.code, "NONE"))


class Migration(migrations.Migration):
    dependencies = [
        ("housekeeping", "0001_initial"),
        ("rooms", "0003_linenitem"),
        ("users", "0001_initial"),
    ]

    operations = [migrations.RunPython(defaults, migrations.RunPython.noop)]
