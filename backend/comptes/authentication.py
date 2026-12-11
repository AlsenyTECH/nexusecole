"""
Authentification JWT liée à l'école.

Risque traité : chaque schéma a sa propre table d'utilisateurs, donc l'utilisateur
id=1 existe dans TOUTES les écoles. Un JWT standard (qui ne contient que user_id)
émis par l'école A serait accepté par l'école B et y authentifierait… l'utilisateur
id=1 de B. On ajoute donc la claim `schema` à chaque jeton et on la vérifie
à chaque requête et à chaque rafraîchissement.
"""
from django.db import connection
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import InvalidToken
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer, TokenRefreshSerializer
from rest_framework_simplejwt.tokens import RefreshToken

SCHEMA_CLAIM = "schema"


def verifier_schema(token):
    if token.get(SCHEMA_CLAIM) != connection.schema_name:
        raise InvalidToken("Jeton émis pour un autre établissement")


class TenantJWTAuthentication(JWTAuthentication):
    def get_validated_token(self, raw_token):
        token = super().get_validated_token(raw_token)
        verifier_schema(token)
        return token


class ConnexionSerializer(TokenObtainPairSerializer):
    def validate(self, attrs):
        # Compte bloqué : on le dit (seulement à qui connaît le bon mot de passe, rien n'est révélé aux autres)
        from rest_framework.exceptions import AuthenticationFailed

        from .models import Utilisateur

        from .securite import journaliser, verifier_second_facteur

        request = self.context.get("request")
        identifiant = str(attrs.get(self.username_field, "")).lower()
        u = Utilisateur.objects.filter(email=identifiant, is_active=False).first()
        if u and u.check_password(attrs.get("password", "")):
            journaliser(request, "connexion.refusee_compte_bloque", utilisateur=u)
            raise AuthenticationFailed("Votre accès a été bloqué par l'établissement. Contactez la direction.", code="compte_bloque")
        try:
            data = super().validate(attrs)
        except AuthenticationFailed:
            journaliser(request, "connexion.echec", identifiant=identifiant[:254], utilisateur=False)
            raise
        if self.user.totp_actif:
            code = self.initial_data.get("code") if hasattr(self, "initial_data") else None
            if not code:
                raise AuthenticationFailed({"detail": "Saisissez le code à 6 chiffres de votre application d'authentification.",
                                            "code": "code_2fa_requis"})
            if not verifier_second_facteur(self.user, code):
                journaliser(request, "connexion.echec_2fa", utilisateur=self.user)
                raise AuthenticationFailed({"detail": "Code de vérification incorrect.", "code": "code_2fa_invalide"})
        journaliser(request, "connexion.reussie", utilisateur=self.user)
        return data

    @classmethod
    def get_token(cls, user):
        token = super().get_token(user)
        token[SCHEMA_CLAIM] = connection.schema_name
        token["role"] = user.role
        return token


class RafraichissementSerializer(TokenRefreshSerializer):
    def validate(self, attrs):
        jeton = RefreshToken(attrs["refresh"])
        verifier_schema(jeton)
        # Compte bloqué entre-temps : plus de nouveau jeton (les jetons d'accès sont déjà refusés à chaque requête)
        from .models import Utilisateur

        if not Utilisateur.objects.filter(pk=jeton.get("user_id"), is_active=True).exists():
            raise InvalidToken("Compte bloqué")
        return super().validate(attrs)
