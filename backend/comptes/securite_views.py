"""API de sécurité : double authentification, mot de passe oublié, liens de réinitialisation, journal."""
from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.mail import send_mail
from django.db import connection
from django.utils.encoding import force_str
from django.utils.http import urlsafe_base64_decode
from rest_framework import serializers, status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.generics import ListAPIView
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from . import securite
from .models import JournalAction, Utilisateur
from .permissions import AbonnementValide, permission


def _base_url(request):
    return f"{request.scheme}://{request.get_host()}"


# --------------------------------------------------------------------------- #
# Double authentification
# --------------------------------------------------------------------------- #
class DeuxFacteursView(APIView):
    """GET : état ; POST {action: preparer|activer|desactiver|codes} pour gérer sa double authentification."""

    def get(self, request):
        u = request.user
        return Response({"actif": u.totp_actif, "codes_restants": len(u.codes_secours or [])})

    def post(self, request):
        u, action = request.user, request.data.get("action")
        if action == "preparer":
            if u.totp_actif:
                raise ValidationError("La double authentification est déjà active.")
            secret = securite.nouveau_secret()
            u.totp_secret = securite.chiffrer(secret)
            u.save(update_fields=["totp_secret"])
            return Response({"secret": secret, "uri": securite.uri_otpauth(secret, u.email)})
        if action == "activer":
            if not securite.verifier_totp(securite.dechiffrer(u.totp_secret), request.data.get("code")):
                raise ValidationError({"code": "Code incorrect : vérifiez l'heure de votre téléphone et réessayez."})
            codes, hashes = securite.nouveaux_codes_secours()
            u.totp_actif, u.codes_secours = True, hashes
            u.save(update_fields=["totp_actif", "codes_secours"])
            securite.journaliser(request, "2fa.activee")
            return Response({"actif": True, "codes_secours": codes})
        if action in ("desactiver", "codes"):
            if not u.check_password(request.data.get("mot_de_passe", "")):
                raise ValidationError({"mot_de_passe": "Mot de passe incorrect."})
            if not u.totp_actif or not securite.verifier_second_facteur(u, request.data.get("code")):
                raise ValidationError({"code": "Code incorrect."})
            if action == "codes":
                codes, hashes = securite.nouveaux_codes_secours()
                u.codes_secours = hashes
                u.save(update_fields=["codes_secours"])
                securite.journaliser(request, "2fa.nouveaux_codes")
                return Response({"actif": True, "codes_secours": codes})
            u.totp_actif, u.totp_secret, u.codes_secours = False, "", []
            u.save(update_fields=["totp_actif", "totp_secret", "codes_secours"])
            securite.journaliser(request, "2fa.desactivee")
            return Response({"actif": False})
        raise ValidationError("Action inconnue.")


# --------------------------------------------------------------------------- #
# Mot de passe oublié
# --------------------------------------------------------------------------- #
class MotDePasseOublieView(APIView):
    """Envoie un lien par courriel si le compte existe. Répond toujours pareil (rien n'est révélé)."""

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_scope = "connexion"

    def post(self, request):
        email = str(request.data.get("email", "")).strip().lower()
        u = Utilisateur.objects.filter(email=email, is_active=True).first()
        if u:
            lien = securite.lien_reinitialisation(u, _base_url(request))
            try:
                send_mail("NexusEcole – réinitialisation de votre mot de passe",
                          f"Bonjour {u.nom_complet},\n\nPour choisir un nouveau mot de passe, ouvrez ce lien "
                          f"(valable 24 heures, utilisable une seule fois) :\n{lien}\n\n"
                          "Si vous n'êtes pas à l'origine de cette demande, ignorez ce message.",
                          settings.DEFAULT_FROM_EMAIL, [u.email], fail_silently=False)
            except Exception:
                import logging
                logging.getLogger(__name__).exception("Envoi du courriel de réinitialisation impossible")
            securite.journaliser(request, "mot_de_passe.demande_lien", utilisateur=u)
        return Response({"message": "Si ce compte existe et reçoit des courriels, un lien vient d'être envoyé. "
                                    "Sinon, demandez à la direction un lien de réinitialisation."})


class ReinitialiserView(APIView):
    """{uid, jeton, mot_de_passe} : pose le nouveau mot de passe. Le lien devient aussitôt inutilisable."""

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_scope = "connexion"

    def post(self, request):
        try:
            u = Utilisateur.objects.get(pk=force_str(urlsafe_base64_decode(request.data.get("uid", ""))), is_active=True)
        except (Utilisateur.DoesNotExist, ValueError, TypeError, OverflowError):
            u = None
        if not u or not securite.jetons.check_token(u, request.data.get("jeton", "")):
            raise ValidationError("Ce lien n'est plus valable : demandez-en un nouveau.")
        mdp = request.data.get("mot_de_passe", "")
        try:
            validate_password(mdp, u)
        except DjangoValidationError as e:
            raise ValidationError({"mot_de_passe": list(e.messages)})
        u.set_password(mdp)
        u.save(update_fields=["password"])
        securite.journaliser(request, "mot_de_passe.reinitialise", utilisateur=u)
        return Response({"message": "Mot de passe modifié : vous pouvez vous connecter."})


class LienReinitialisationView(APIView):
    """La direction génère un lien de réinitialisation pour un compte de l'école (à transmettre en main propre)."""

    permission_classes = [permission("utilisateurs.gerer", "utilisateurs.gerer")]

    def post(self, request, pk):
        from .views import verifier_geste_sur_compte

        try:
            compte = Utilisateur.objects.get(pk=pk)
        except Utilisateur.DoesNotExist:
            raise ValidationError("Compte introuvable.")
        if compte.pk == request.user.pk:
            raise PermissionDenied("Pour votre propre compte, utilisez « Mon compte ».")
        verifier_geste_sur_compte(request.user, compte, bloquer=False)
        reinit_2fa = bool(request.data.get("desactiver_2fa"))
        if reinit_2fa:
            compte.totp_actif, compte.totp_secret, compte.codes_secours = False, "", []
            compte.save(update_fields=["totp_actif", "totp_secret", "codes_secours"])
        securite.journaliser(request, "mot_de_passe.lien_genere", objet=compte.email, desactiver_2fa=reinit_2fa)
        return Response({"lien": securite.lien_reinitialisation(compte, _base_url(request)), "valable_heures": 24})


# --------------------------------------------------------------------------- #
# Journal des actions sensibles
# --------------------------------------------------------------------------- #
class JournalActionSerializer(serializers.ModelSerializer):
    utilisateur_nom = serializers.SerializerMethodField()

    class Meta:
        model = JournalAction
        fields = ["id", "quand", "utilisateur", "utilisateur_nom", "identifiant", "action", "objet", "details", "ip"]

    def get_utilisateur_nom(self, j):
        return j.utilisateur.nom_complet if j.utilisateur_id else ""


class JournalActionsView(ListAPIView):
    serializer_class = JournalActionSerializer
    permission_classes = [permission("journal.voir", "journal.voir")]

    def get_queryset(self):
        qs = JournalAction.objects.select_related("utilisateur")
        if action := self.request.query_params.get("action"):
            qs = qs.filter(action__startswith=action)
        if q := self.request.query_params.get("q"):
            qs = qs.filter(identifiant__icontains=q) | qs.filter(objet__icontains=q)
        return qs


# --------------------------------------------------------------------------- #
# Registre des traitements (loi n° 2008-12 sur les données personnelles, CDP)
# --------------------------------------------------------------------------- #
TRAITEMENTS = [
    {"finalite": "Gestion de la scolarité (inscriptions, classes, dossiers des élèves)",
     "personnes": "Élèves", "donnees": "Identité, date et lieu de naissance, IEN, classe, photo, adresse",
     "base_legale": "Mission d'enseignement et contrat de scolarité", "destinataires": "Direction, secrétariat, enseignants de l'élève",
     "conservation": "Durée de la scolarité, puis archives administratives (registre matricule) selon la réglementation",
     "mesures": "Accès limité aux classes de chacun, adresse chiffrée (AES-256-GCM)"},
    {"finalite": "Suivi de la santé et des urgences", "personnes": "Élèves",
     "donnees": "Allergies, traitements, personne à prévenir", "base_legale": "Intérêt vital de l'élève, consentement des parents",
     "destinataires": "Direction, vie scolaire", "conservation": "Durée de la scolarité, supprimées au départ de l'élève",
     "mesures": "Donnée sensible chiffrée (AES-256-GCM, clé par école hors base)"},
    {"finalite": "Sécurité à la sortie de l'école (remise de l'enfant)", "personnes": "Élèves, parents, personnes autorisées",
     "donnees": "Identité, lien, téléphone, numéro de pièce et photo des personnes autorisées ; heure et bénéficiaire de chaque sortie",
     "base_legale": "Intérêt vital de l'élève et consentement des parents", "destinataires": "Direction, surveillants au portail, parents de l'élève",
     "conservation": "Autorisations : durée de la scolarité ; journal des sorties : l'année scolaire puis un an",
     "mesures": "Téléphone et pièce chiffrés ; codes de sortie à usage unique gardés sous forme d'empreinte HMAC, bloqués après 5 erreurs"},
    {"finalite": "Vie scolaire : incidents, sanctions et mérites", "personnes": "Élèves",
     "donnees": "Faits, gravité, sanction, date, auteur du signalement interne", "base_legale": "Mission éducative et règlement intérieur",
     "destinataires": "Direction, vie scolaire, enseignants de la classe, parents de l'élève",
     "conservation": "L'année scolaire ; effacés à la fin de l'année suivante (pas de « casier » à vie)",
     "mesures": "Description chiffrée (AES-256-GCM) ; accès limité aux classes de chacun"},
    {"finalite": "Gestion du personnel et paie", "personnes": "Enseignants, vacataires, personnel administratif et de service",
     "donnees": "Identité, fonction, contrat, salaire, heures, absences, matricule IPRES/CSS, numéro de paiement, autorisation de cumul",
     "base_legale": "Contrat de travail et obligations sociales et fiscales de l'employeur",
     "destinataires": "Direction et personnes habilitées à la paie ; IPRES, CSS, IPM et impôts pour les déclarations",
     "conservation": "Durée du contrat, puis dix ans pour les pièces de paie (obligations comptables et sociales)",
     "mesures": "Salaires visibles des seules personnes habilitées ; téléphone et numéro de paiement chiffrés (AES-256-GCM)"},
    {"finalite": "Transport scolaire : pointage des montées et descentes, position du car",
     "personnes": "Élèves transportés, chauffeurs et accompagnateurs",
     "donnees": "Ligne et arrêt de l'élève, heures de montée et de descente, dernière position du car pendant le trajet",
     "base_legale": "Sécurité des élèves confiés à l'école et exécution du service de transport souscrit",
     "destinataires": "Direction, chauffeur et accompagnateur de la ligne, parents de l'élève (leur enfant seulement)",
     "conservation": "Pointages : année scolaire en cours ; position du car : dernière position seulement, aucun historique de parcours",
     "mesures": "Le chauffeur ne voit que sa ligne ; la position n'est montrée aux parents que pendant le trajet"},
    {"finalite": "Suivi des dépenses et des fournisseurs", "personnes": "Fournisseurs, personnel qui saisit ou valide",
     "donnees": "Nom et téléphone du fournisseur, factures, auteur de la saisie et de la validation",
     "base_legale": "Obligations comptables de l'établissement", "destinataires": "Direction, comptabilité",
     "conservation": "Dix ans (pièces comptables)", "mesures": "Validation par une seconde personne au-delà d'un seuil ; journal des retraits"},
    {"finalite": "Signalement anonyme du harcèlement et des violences", "personnes": "Auteurs anonymes, personnes citées",
     "donnees": "Récit libre, lieu, personnes citées ; aucune donnée sur l'auteur (ni compte, ni adresse IP)",
     "base_legale": "Protection de l'enfance", "destinataires": "Personnes habilitées par la direction uniquement",
     "conservation": "Deux ans après la clôture, sauf procédure en cours",
     "mesures": "Contenu chiffré ; code de suivi connu du seul auteur (empreinte HMAC en base) ; consultation journalisée"},
    {"finalite": "Relation avec les familles (contacts, espace parents, messages)", "personnes": "Parents et tuteurs",
     "donnees": "Identité, téléphones, e-mail, profession, adresse, lien de parenté",
     "base_legale": "Contrat de scolarité", "destinataires": "Direction, secrétariat, caisse ; prestataire SMS/WhatsApp pour l'envoi",
     "conservation": "Durée de la scolarité du dernier enfant", "mesures": "Téléphones, profession et adresse chiffrés ; recherche par empreinte HMAC"},
    {"finalite": "Frais scolaires, reçus et porte-monnaie", "personnes": "Élèves, parents, caissiers",
     "donnees": "Échéances, paiements, références Wave / Orange Money, mouvements du porte-monnaie",
     "base_legale": "Contrat de scolarité, obligations comptables", "destinataires": "Direction, comptabilité",
     "conservation": "10 ans (pièces comptables)", "mesures": "Reçus numérotés sans trou, annulation à deux signatures, grand livre chaîné (SHA-256)"},
    {"finalite": "Notes, bulletins et certificats", "personnes": "Élèves",
     "donnees": "Notes, moyennes, rangs, appréciations, absences, décisions", "base_legale": "Mission d'enseignement",
     "destinataires": "Enseignants, direction, familles, ministère (PLANETE)",
     "conservation": "Bulletins et certificats : archives de l'établissement", "mesures": "Journal des notes chaîné, bulletins et certificats signés Ed25519"},
    {"finalite": "Contrôle d'accès à l'établissement (carte scolaire)", "personnes": "Élèves, visiteurs",
     "donnees": "Passages au portail (date, heure, autorisé ou non)", "base_legale": "Sécurité des élèves",
     "destinataires": "Vie scolaire, direction", "conservation": "1 année scolaire", "mesures": "QR codes signés, aucune biométrie"},
    {"finalite": "Comptes du personnel et sécurité", "personnes": "Personnel, enseignants, parents ayant un compte",
     "donnees": "E-mail, mot de passe haché, journal des connexions et actions sensibles",
     "base_legale": "Intérêt légitime (sécurité du système)", "destinataires": "Direction",
     "conservation": "Journal : 1 an", "mesures": "Double authentification, secrets TOTP chiffrés, journal des actions"},
]


class RegistreTraitementsView(APIView):
    """Registre des traitements de l'école, avec l'état des mesures techniques (pour la CDP et les familles)."""

    permission_classes = [AbonnementValide, permission("journal.voir")]

    def get(self, request):
        from scolarite.models import Eleve, Responsable
        from viescolaire.models import DossierSante

        ecole = request.tenant
        return Response({
            "responsable": {"nom": ecole.nom, "ville": ecole.ville, "telephone": ecole.telephone},
            "traitements": TRAITEMENTS,
            "volumes": {"eleves": Eleve.objects.count(), "parents": Responsable.objects.count(),
                        "dossiers_sante": Eleve.objects.exclude(informations_medicales="").count() + DossierSante.objects.count()},
            "hebergement": "Données hébergées hors du Sénégal (fournisseur cloud) : transfert à déclarer à la CDP.",
            "droits": ["Accès : toute personne peut obtenir copie de ses données auprès de la direction.",
                       "Rectification : les erreurs sont corrigées par le secrétariat.",
                       "Opposition et effacement : examinés par la direction, sauf obligation de conservation (comptabilité, archives).",
                       "Réclamation : Commission de Protection des Données Personnelles (CDP), Dakar."],
        })
