"""Droits du lot « sécurité des enfants » ajoutés aux rôles d'origine des écoles existantes."""
from django.db import connection, migrations

AJOUTS = {
    "secretaire": ["sorties.controler", "discipline.voir"],
    "enseignant": ["discipline.voir", "discipline.saisir"],
    "surveillant": ["sorties.controler", "discipline.voir", "discipline.saisir"],
}


def installer(apps, schema_editor):
    if connection.schema_name == "public":
        return
    RoleEcole = apps.get_model("comptes", "RoleEcole")
    for code, ajouts in AJOUTS.items():
        for role in RoleEcole.objects.filter(code=code):
            role.permissions = sorted(set(role.permissions) | set(ajouts))
            role.save(update_fields=["permissions"])


class Migration(migrations.Migration):
    dependencies = [("comptes", "0006_securite_2fa_journal")]
    operations = [migrations.RunPython(installer, migrations.RunPython.noop)]
