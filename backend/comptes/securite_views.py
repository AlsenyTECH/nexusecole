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
from .permissions import permission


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
