"""Droit « traiter les préinscriptions » ajouté au secrétariat des écoles existantes."""
from django.db import connection, migrations

AJOUTS = {"secretaire": ["admissions.traiter"]}


def installer(apps, schema_editor):
    if connection.schema_name == "public":
        return
    RoleEcole = apps.get_model("comptes", "RoleEcole")
    for code, ajouts in AJOUTS.items():
        for role in RoleEcole.objects.filter(code=code):
            role.permissions = sorted(set(role.permissions) | set(ajouts))
            role.save(update_fields=["permissions"])


class Migration(migrations.Migration):
    dependencies = [("comptes", "0010_droits_etudes")]
    operations = [migrations.RunPython(installer, migrations.RunPython.noop)]
