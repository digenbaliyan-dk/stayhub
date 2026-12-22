"""
Restaurant defaults for databases set up before the restaurant existed (seed_demo adds the same).

* The standard menu (sample dishes and prices from the demo, for head office to change).
* Tables 1 to 12 at every guest house.
* The "Restaurant staff" role (level 5).

Nothing is added to an empty database: seed_demo loads everything there.
"""

from django.db import migrations

from apps.core import seed_data as D


def defaults(apps, schema_editor):
    Property = apps.get_model("org", "Property")
    Role = apps.get_model("users", "Role")
    Module = apps.get_model("users", "Module")
    RolePermission = apps.get_model("users", "RolePermission")
    MenuCategory = apps.get_model("restaurant", "MenuCategory")
    MenuItem = apps.get_model("restaurant", "MenuItem")
    DiningTable = apps.get_model("restaurant", "DiningTable")
    if not Property.objects.exists():
        return
    for c, (code, name, items) in enumerate(D.MENU):
        cat = MenuCategory.objects.create(code=code, name=name, display_order=c)
        for i, (item, price, veg) in enumerate(items):
            MenuItem.objects.create(category=cat, name=item, price=price, is_veg=veg, display_order=i)
    for p in Property.objects.all():
        DiningTable.objects.bulk_create([DiningTable(property=p, name=str(n), display_order=n)
                                         for n in range(1, D.TABLES_PER_PROPERTY + 1)])
    row = next(r for r in D.ROLES if r[0] == "RST")
    if Role.objects.exists() and not Role.objects.filter(code="RST").exists():
        role = Role.objects.create(code=row[0], name=row[1], level=row[2], description=row[3])
        rights = D.ROLE_PERMISSIONS["RST"]
        for m in Module.objects.all():
            RolePermission.objects.create(role=role, module=m, access=rights.get(m.code, "NONE"))


class Migration(migrations.Migration):
    dependencies = [
        ("restaurant", "0001_initial"),
        ("users", "0001_initial"),
    ]

    operations = [migrations.RunPython(defaults, migrations.RunPython.noop)]
