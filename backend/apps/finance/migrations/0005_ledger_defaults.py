"""Ledgers for GST, guests, deposits and restaurant income, and Tally groups for the mappings already there."""

from django.db import migrations

FIXED = {
    "CGST": ("Output CGST", "Duties & Taxes"),
    "SGST": ("Output SGST", "Duties & Taxes"),
    "GUESTS": ("Guest Accounts", "Sundry Debtors"),
    "DEPARTMENTS": ("Name of the department", "Sundry Debtors"),
    "DEPOSITS": ("Guest Security Deposits", "Current Liabilities"),
    "RESTAURANT": ("Restaurant Income", "Sales Accounts"),
    "OTHER": ("Other Guest House Income", "Sales Accounts"),
}
MODES = {"CASH": "Cash-in-Hand", "OTA": "Sundry Debtors", "BILLTO": "Sundry Debtors"}


def fill(apps, schema_editor):
    Mapping = apps.get_model("finance", "LedgerMapping")
    for m in Mapping.objects.filter(purpose="", tally_group="").select_related("payment_mode"):
        if m.payment_mode_id:
            m.tally_group = MODES.get(m.payment_mode.code, "Bank Accounts")
            m.per_property = m.payment_mode.code == "CASH"
        elif m.charge_head_id:
            m.tally_group = "Sales Accounts"
        m.save()
    for purpose, (ledger, group) in FIXED.items():
        Mapping.objects.get_or_create(purpose=purpose, defaults={"tally_ledger": ledger, "tally_group": group})


class Migration(migrations.Migration):
    dependencies = [("finance", "0004_accounting")]
    operations = [migrations.RunPython(fill, migrations.RunPython.noop)]
