"""
Notifications de l'application (Web Push, RFC 8030) : gratuites, elles passent avant WhatsApp et le SMS.

- Le contenu est chiffré de bout en bout pour le navigateur du parent (RFC 8291 : ECDH P-256 + HKDF + AES-128-GCM) :
  le service de notification de Google, Mozilla ou Apple qui le transporte ne peut pas le lire.
- Le serveur s'identifie par une signature VAPID (RFC 8292, ES256). Sa clé privée P-256 est dérivée par HKDF de la clé
  maître de la plateforme : rien à configurer, rien à stocker, et la même clé à chaque redémarrage.
"""
import base64
import json
import logging

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from django.conf import settings

from .models import AbonnementPush

journal = logging.getLogger(__name__)
ORDRE_P256 = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551
_cle = None


def _b64(octets):
    return base64.urlsafe_b64encode(octets).rstrip(b"=").decode()


def _cle_privee():
    global _cle
    if _cle is None:
        maitre = getattr(settings, "CLE_CHIFFREMENT_DONNEES", settings.SECRET_KEY).encode()
        # 48 octets réduits modulo n − 1 : biais négligeable (2⁻¹²⁸), scalaire toujours dans [1, n − 1]
        graine = HKDF(algorithm=hashes.SHA256(), length=48, salt=b"nexusecole-vapid-v1", info=b"web-push").derive(maitre)
        _cle = ec.derive_private_key(int.from_bytes(graine, "big") % (ORDRE_P256 - 1) + 1, ec.SECP256R1())
    return _cle


def cle_publique():
    """Clé publique du serveur (point non compressé, base64url) : le navigateur y lie son abonnement."""
    return _b64(_cle_privee().public_key().public_bytes(serialization.Encoding.X962,
                                                        serialization.PublicFormat.UncompressedPoint))


def _vapid():
    from py_vapid import Vapid
    return Vapid.from_raw(_b64(_cle_privee().private_numbers().private_value.to_bytes(32, "big")).encode())


def envoyer_a(utilisateurs, titre, texte, url="/"):
    """Envoie à tous les appareils de ces comptes ; renvoie le nombre d'appareils servis. N'échoue jamais."""
    abonnements = list(AbonnementPush.objects.filter(utilisateur__in=utilisateurs, utilisateur__is_active=True))
    if not abonnements:
        return 0
    try:
        from pywebpush import WebPushException, webpush
    except ImportError:  # bibliothèque absente : on passera par le téléphone
        return 0
    contact = getattr(settings, "CONTACT_PUSH", "mailto:contact@nexusecole.sn")
    charge = json.dumps({"titre": titre[:80], "texte": texte[:300], "url": url})
    servis = 0
    for a in abonnements:
        try:
            webpush(subscription_info={"endpoint": a.point, "keys": {"p256dh": a.p256dh, "auth": a.auth}}, data=charge,
                    vapid_private_key=_vapid(), vapid_claims={"sub": contact}, ttl=6 * 3600, timeout=8)
            servis += 1
            if a.echecs:
                AbonnementPush.objects.filter(pk=a.pk).update(echecs=0)
        except WebPushException as e:
            code = getattr(e.response, "status_code", None)
            if code in (404, 410) or a.echecs >= 4:  # abonnement révoqué par le navigateur
                a.delete()
            else:
                AbonnementPush.objects.filter(pk=a.pk).update(echecs=a.echecs + 1)
        except Exception:
            journal.exception("Notification de l'application non envoyée")
    return servis
