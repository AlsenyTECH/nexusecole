"""Lot « transport » : rôle Chauffeur / accompagnateur dans chaque école."""
from django.db import connection, migrations

NOM = "Chauffeur / accompagnateur"


def installer(apps, schema_editor):
    if connection.schema_name == "public":
        return
    RoleEcole = apps.get_model("comptes", "RoleEcole")
    if not RoleEcole.objects.filter(nom__iexact=NOM).exists():
        RoleEcole.objects.create(nom=NOM, description="Son car uniquement : feuille de route, pointage des élèves, position.",
                                 permissions=["transport.conduire"])


class Migration(migrations.Migration):
    dependencies = [("comptes", "0008_droits_gestion")]
    operations = [migrations.RunPython(installer, migrations.RunPython.noop)]
