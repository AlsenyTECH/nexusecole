"""
Prépare un environnement de développement prêt à l'emploi (utilisé par Docker) :
plateforme, super-admin et école de démo. Sans effet si tout existe déjà.
"""
import os

from django.core.management import BaseCommand, call_command

from clients import demo
from clients.models import Ecole, Forfait
from clients.services import creer_ecole


class Command(BaseCommand):
    help = "Initialise la plateforme et une école de démo (idempotent)"

    def handle(self, *args, **opts):
        call_command("init_plateforme", email=os.environ.get("SUPERADMIN_EMAIL", "admin@nexusecole.sn"))
        call_command("migrate_schemas", interactive=False, verbosity=0)  # migre aussi les écoles existantes

        if not Ecole.objects.filter(schema_name="lycee_demo").exists():
            creer_ecole(
                nom="Lycée Démo",
                sous_domaine="lycee-demo",
                forfait=Forfait.objects.get(code="standard"),
                ville="Dakar",
                directeur={"email": "directeur@lycee-demo.sn", "mot_de_passe": "Demo-Nexus-2026",
                           "prenom": "Awa", "nom": "Diop"},
            )
        ecole_demo = Ecole.objects.get(schema_name="lycee_demo")
        if demo.remplir(ecole_demo):
            self.stdout.write("  Données de démonstration ajoutées (élèves, frais, paiements).")
        if demo.remplir_pedagogie(ecole_demo):
            self.stdout.write("  Pédagogie de démonstration ajoutée (matières, enseignants, notes, absences).")
        if demo.remplir_familles(ecole_demo):
            self.stdout.write("  Familles de démonstration ajoutées (parents, tuteur, emploi du temps).")
        if "paiement_mobile" not in (ecole_demo.modules_supplementaires or []):
            ecole_demo.modules_supplementaires = [*(ecole_demo.modules_supplementaires or []), "paiement_mobile"]
            ecole_demo.save(update_fields=["modules_supplementaires"])
        if not ecole_demo.groupe:  # la page « Groupe scolaire » se voit ; d'autres écoles s'y rattachent depuis la console
            ecole_demo.groupe = "Groupe scolaire Démo"
            ecole_demo.save(update_fields=["groupe"])
        if demo.remplir_carte(ecole_demo):
            self.stdout.write("  Services, cartes, porte-monnaie, cantine, boutique et activités de démonstration ajoutés.")
        if demo.remplir_edt(ecole_demo):
            self.stdout.write("  Générateur d'emplois du temps : volumes, laboratoire, terrain, disponibilités de démonstration.")
        if demo.remplir_lycee(ecole_demo):
            self.stdout.write("  Lycée : Seconde S et L, Premières S1, S2 et L, Terminales S2 et L2, et leurs professeurs.")
        if demo.remplir_disponibilites(ecole_demo):
            self.stdout.write("  Disponibilités de démonstration des professeurs (dont 2 propositions à valider).")
        if demo.remplir_planification(ecole_demo):
            self.stdout.write("  Planification : devoirs annoncés et calendrier des compositions du lycée.")
        if demo.remplir_messages(ecole_demo):
            self.stdout.write("  Messages : reçus, absences et relances prêts dans la boîte d'envoi.")
        if demo.remplir_vie_scolaire(ecole_demo):
            self.stdout.write("  Vie scolaire : sorties, dossier santé, infirmerie, discipline et un signalement anonyme.")
        if demo.remplir_gestion(ecole_demo):
            self.stdout.write("  Gestion : dépenses, petite caisse, personnel et paie du mois dernier.")
        if demo.remplir_transport(ecole_demo):
            self.stdout.write("  Transport : deux lignes, arrêts, élèves affectés, compte chauffeur, ramassage du matin.")
        if demo.remplir_ia(ecole_demo):
            self.stdout.write("  Aide à la décision : alerte de décrochage et appréciations de la 6e A à relire.")
        try:  # simple confort de démo : un échec ne doit jamais empêcher le serveur de démarrer
            if demo.remplir_volume(ecole_demo):
                self.stdout.write("  École pleine : ≈ 330 élèves, familles, paiements depuis la rentrée, notes, absences, portail.")
        except Exception as exc:  # noqa: BLE001
            self.stderr.write(f"  Remplissage de démo ignoré : {exc}")
        if demo.remplir_admissions(ecole_demo):
            self.stdout.write("  Préinscriptions : page publique ouverte, cinq demandes à traiter.")
        if demo.remplir_etudes(ecole_demo):
            self.stdout.write("  Études : cahier de textes rempli, un examen blanc publié, un autre en préparation.")
        self.stdout.write(self.style.SUCCESS(
            "\n  Console : http://admin.localhost:5173      (admin@nexusecole.sn)"
            "\n  École   : http://lycee-demo.localhost:5173 (directeur@lycee-demo.sn / Demo-Nexus-2026)"
            "\n  Caisse  : caisse@lycee-demo.sn / Demo-Nexus-2026"
            "\n  Prof    : prof@lycee-demo.sn / Demo-Nexus-2026 (mathématiques)"
            "\n  Profs du lycée : moussa.diallo@, khady.diouf@, seydou.cisse@… lycee-demo.sn / Demo-Nexus-2026"
            "\n  Surveillant : surveillant@lycee-demo.sn / Demo-Nexus-2026 (6e A, 5e A)"
            "\n  Parent  : parent@lycee-demo.sn / Demo-Nexus-2026 (mère d'Aminata, tutrice de Babacar)\n"
        ))
