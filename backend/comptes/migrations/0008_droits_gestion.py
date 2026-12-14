"""Droits du lot « argent du promoteur » ajoutés aux rôles d'origine des écoles existantes."""
from django.db import connection, migrations

AJOUTS = {"comptable": ["depenses.saisir"]}


def installer(apps, schema_editor):
    if connection.schema_name == "public":
        return
    RoleEcole = apps.get_model("comptes", "RoleEcole")
    for code, ajouts in AJOUTS.items():
        for role in RoleEcole.objects.filter(code=code):
            role.permissions = sorted(set(role.permissions) | set(ajouts))
            role.save(update_fields=["permissions"])


class Migration(migrations.Migration):
    dependencies = [("comptes", "0007_droits_vie_scolaire")]
    operations = [migrations.RunPython(installer, migrations.RunPython.noop)]
