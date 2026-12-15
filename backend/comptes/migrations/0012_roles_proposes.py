"""Fonctions courantes prêtes à attribuer : censeur, surveillant général, économe, comptable, infirmier."""
from django.db import connection, migrations

ROLES = [
    ("Directeur des études / Censeur", "Le suivi pédagogique : notes, conseils, cahiers de textes, examens, emplois du temps.", [
        "pilotage.voir", "eleves.voir", "classes.toutes", "notes.voir", "notes.saisir_toutes", "notes.valider",
        "cahier.viser", "examens.gerer", "examens.noter", "emploi_du_temps.gerer", "absences.saisir",
        "discipline.voir", "discipline.saisir", "messages.envoyer"]),
    ("Surveillant général", "Toute la vie scolaire : appel, entrées et sorties, discipline, signalements.", [
        "eleves.voir", "classes.toutes", "notes.voir", "absences.saisir", "acces.controler", "sorties.controler",
        "discipline.voir", "discipline.saisir", "sante.voir", "signalements.traiter", "messages.envoyer"]),
    ("Économe", "Les frais de scolarité : grille, encaissements, impayés, contrôle des caisses.", [
        "eleves.voir", "classes.toutes", "frais.voir", "frais.encaisser", "frais.rapports", "frais.parametrer",
        "caisse.superviser", "services.gerer", "portefeuille.voir", "portefeuille.recharger", "ventes.parametrer",
        "depenses.saisir", "messages.envoyer"]),
    ("Comptable (dépenses et paie)", "Les comptes de l'école : dépenses, trésorerie, personnel et bulletins de paie.", [
        "frais.voir", "frais.rapports", "depenses.saisir", "depenses.valider", "tresorerie.voir",
        "personnel.pointer", "paie.gerer"]),
    ("Infirmier / Infirmière", "Le dossier médical des élèves et le cahier d'infirmerie.", [
        "eleves.voir", "classes.toutes", "sante.voir", "sante.gerer"]),
]


def installer(apps, schema_editor):
    if connection.schema_name == "public":
        return
    RoleEcole = apps.get_model("comptes", "RoleEcole")
    for nom, description, droits in ROLES:
        if not RoleEcole.objects.filter(nom__iexact=nom).exists():
            RoleEcole.objects.create(nom=nom, description=description, permissions=droits)


class Migration(migrations.Migration):
    dependencies = [("comptes", "0011_droits_admissions")]
    operations = [migrations.RunPython(installer, migrations.RunPython.noop)]
