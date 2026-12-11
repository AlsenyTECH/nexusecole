"""
Réinitialisation d'urgence d'un compte (super-admin ou compte d'une école) quand plus personne ne peut se connecter.

    REINITIALISER_MOT_DE_PASSE=... python manage.py reinitialiser_acces --email admin@exemple.sn [--ecole lycee_demo]

Sur Render : définir REINITIALISER_EMAIL et REINITIALISER_MOT_DE_PASSE dans « Environment », redéployer,
se connecter, puis SUPPRIMER ces deux variables (sinon le mot de passe est remis à chaque démarrage).
Le compte est aussi débloqué et sa double authentification désactivée. Le mot de passe n'apparaît jamais dans les journaux.
"""
import os

from django.contrib.auth.password_validation import validate_password
from django.core.management import BaseCommand, CommandError
from django_tenants.utils import schema_context

from clients.models import Ecole
from comptes.models import JournalAction, Utilisateur


class Command(BaseCommand):
    help = "Remet un mot de passe (lu dans REINITIALISER_MOT_DE_PASSE) sur un compte, le débloque et coupe sa 2FA"

    def add_arguments(self, parser):
        parser.add_argument("--email", required=True)
        parser.add_argument("--ecole", default="", help="schéma de l'école ; vide = chercher partout")

    def handle(self, *args, email, ecole, **opts):
        mdp = os.environ.get("REINITIALISER_MOT_DE_PASSE", "")
        if not mdp:
            raise CommandError("Variable REINITIALISER_MOT_DE_PASSE absente.")
        email = email.strip().lower()
        schemas = [ecole] if ecole else ["public"] + list(
            Ecole.objects.exclude(schema_name="public").values_list("schema_name", flat=True))
        trouves = 0
        for schema in schemas:
            with schema_context(schema):
                u = Utilisateur.objects.filter(email=email).first()
                if not u:
                    continue
                validate_password(mdp, u)
                u.set_password(mdp)
                u.is_active, u.totp_actif, u.totp_secret, u.codes_secours = True, False, "", []
                u.save()
                JournalAction.objects.create(utilisateur=u, identifiant=email, action="mot_de_passe.reinitialisation_urgence")
                trouves += 1
                self.stdout.write(self.style.SUCCESS(f"  Accès réinitialisé : {email} ({schema})"))
        if not trouves:
            raise CommandError(f"Aucun compte « {email} » trouvé.")
