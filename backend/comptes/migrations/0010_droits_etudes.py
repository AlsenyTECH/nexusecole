"""Droits du lot « études et examens » ajoutés aux rôles d'origine des écoles existantes."""
from django.db import connection, migrations

AJOUTS = {"enseignant": ["cahier.tenir", "examens.noter"]}


def installer(apps, schema_editor):
    if connection.schema_name == "public":
        return
    RoleEcole = apps.get_model("comptes", "RoleEcole")
    for code, ajouts in AJOUTS.items():
        for role in RoleEcole.objects.filter(code=code):
            role.permissions = sorted(set(role.permissions) | set(ajouts))
            role.save(update_fields=["permissions"])


class Migration(migrations.Migration):
    dependencies = [("comptes", "0009_droits_transport")]
    operations = [migrations.RunPython(installer, migrations.RunPython.noop)]
