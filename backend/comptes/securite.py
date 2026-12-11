"""
Sécurité des comptes : double authentification (TOTP), réinitialisation du mot de passe, journal des actions.

TOTP (RFC 6238) : code = HOTP(secret, ⌊t / 30⌋) sur 6 chiffres, HOTP = troncature dynamique d'un HMAC-SHA1
(RFC 4226). Compatible avec Google Authenticator, Microsoft Authenticator, Aegis, FreeOTP…
Le secret est chiffré au repos (Fernet, clé dérivée de SECRET_KEY) : une copie de la base ne suffit pas
à générer des codes. Les codes de secours sont stockés hachés (SHA-256), comme des mots de passe à usage unique.
"""
import base64
import hashlib
import hmac
import secrets
import struct
import time
from urllib.parse import quote

from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings
from django.contrib.auth.tokens import PasswordResetTokenGenerator
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

PAS = 30
CHIFFRES = 6


# --------------------------------------------------------------------------- #
# TOTP
# --------------------------------------------------------------------------- #
def nouveau_secret():
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")


def _cle_b32(secret):
    return base64.b32decode(secret + "=" * (-len(secret) % 8), casefold=True)


def hotp(secret, compteur):
    mac = hmac.new(_cle_b32(secret), struct.pack(">Q", compteur), hashlib.sha1).digest()
    decalage = mac[-1] & 0x0F
    valeur = struct.unpack(">I", mac[decalage:decalage + 4])[0] & 0x7FFFFFFF
    return str(valeur % 10 ** CHIFFRES).zfill(CHIFFRES)


def totp(secret, instant=None):
    return hotp(secret, int((instant if instant is not None else time.time()) // PAS))


def verifier_totp(secret, code, instant=None, fenetre=1):
    """Accepte le code de la période courante et des périodes voisines (décalage d'horloge du téléphone)."""
    code = "".join(c for c in str(code or "") if c.isdigit())
    if len(code) != CHIFFRES or not secret:
        return False
    t = int((instant if instant is not None else time.time()) // PAS)
    return any(hmac.compare_digest(hotp(secret, t + d), code) for d in range(-fenetre, fenetre + 1))


def uri_otpauth(secret, compte, emetteur="NexusEcole"):
    return (f"otpauth://totp/{quote(emetteur)}:{quote(compte)}?secret={secret}"
            f"&issuer={quote(emetteur)}&algorithm=SHA1&digits={CHIFFRES}&period={PAS}")


def _fernet():
    cle = hashlib.sha256(("totp:" + settings.SECRET_KEY).encode()).digest()
    return Fernet(base64.urlsafe_b64encode(cle))


def chiffrer(secret):
    return _fernet().encrypt(secret.encode()).decode()


def dechiffrer(valeur):
    try:
        return _fernet().decrypt(valeur.encode()).decode()
    except (InvalidToken, ValueError):
        return ""


def _hacher(code):
    return hashlib.sha256(code.replace("-", "").upper().encode()).hexdigest()


def nouveaux_codes_secours(n=8):
    codes = [f"{secrets.token_hex(2).upper()}-{secrets.token_hex(2).upper()}" for _ in range(n)]
    return codes, [_hacher(c) for c in codes]


def verifier_second_facteur(user, code):
    """Code TOTP ou code de secours (consommé). Renvoie True si accepté."""
    if verifier_totp(dechiffrer(user.totp_secret), code):
        return True
    h = _hacher(str(code or "").strip())
    if h in (user.codes_secours or []):
        user.codes_secours = [c for c in user.codes_secours if c != h]
        user.save(update_fields=["codes_secours"])
        return True
    return False


# --------------------------------------------------------------------------- #
# Réinitialisation du mot de passe
# --------------------------------------------------------------------------- #
class _Jetons(PasswordResetTokenGenerator):
    key_salt = "nexusecole.reinitialisation"


jetons = _Jetons()


def lien_reinitialisation(user, base_url):
    """Lien à usage unique (invalidé dès que le mot de passe change), valable PASSWORD_RESET_TIMEOUT."""
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    return f"{base_url.rstrip('/')}/reinitialiser?uid={uid}&jeton={jetons.make_token(user)}"


# --------------------------------------------------------------------------- #
# Journal des actions sensibles
# --------------------------------------------------------------------------- #
def ip_de(request):
    if request is None:
        return None
    transmis = request.META.get("HTTP_X_FORWARDED_FOR", "")
    return (transmis.split(",")[0].strip() if transmis else request.META.get("REMOTE_ADDR")) or None


def journaliser(request, action, objet="", utilisateur=None, identifiant="", **details):
    from .models import JournalAction

    # utilisateur=False : action anonyme (ex. connexion échouée), même si la requête porte un compte
    user = None if utilisateur is False else (utilisateur if utilisateur is not None else getattr(request, "user", None))
    if user is not None and not getattr(user, "is_authenticated", False):
        user = None
    try:
        JournalAction.objects.create(utilisateur=user, identifiant=identifiant or (user.email if user else ""),
                                     action=action, objet=str(objet)[:200], details=details, ip=ip_de(request))
    except Exception:  # le journal ne doit jamais empêcher l'action elle-même
        import logging
        logging.getLogger(__name__).exception("Journal des actions indisponible")
