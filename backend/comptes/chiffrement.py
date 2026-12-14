"""
Chiffrement des données personnelles sensibles au repos (loi sénégalaise 2008-12 / CDP).

- Champs chiffrés : AES-256-GCM (chiffrement authentifié). Une clé par école, dérivée par HKDF d'une clé
  maître gardée hors de la base (variable d'environnement CLE_CHIFFREMENT_DONNEES, à défaut SECRET_KEY).
  Les données associées (AAD) lient chaque valeur à son champ : copier le chiffré d'une adresse dans le
  champ « santé » d'un autre élève ou dans une autre école fait échouer le déchiffrement.
  Format stocké : « nx1: » + base64(nonce de 12 octets ‖ chiffré ‖ étiquette de 16 octets).
- Empreintes (« blind index ») : HMAC-SHA256 du numéro normalisé (8 derniers chiffres), avec une autre clé
  dérivée. Elles permettent de retrouver un parent par son numéro exact sans stocker le numéro en clair.

Une copie de la base (sauvegarde volée, accès SQL) ne révèle ni la santé des élèves, ni les adresses, ni les
téléphones des familles. Ces champs ne se filtrent donc plus en SQL (icontains…) : on cherche par empreinte.

⚠ Changer SECRET_KEY rendrait ces données illisibles : avant toute rotation, fixer CLE_CHIFFREMENT_DONNEES
à l'ancienne valeur.
"""
import base64
import hashlib
import hmac
import logging
import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from django.conf import settings
from django.db import connection, models

PREFIXE = "nx1:"
journal = logging.getLogger(__name__)
_cache = {}


def _derivee(usage):
    schema = connection.schema_name
    cle = _cache.get((usage, schema))
    if cle is None:
        maitre = getattr(settings, "CLE_CHIFFREMENT_DONNEES", settings.SECRET_KEY).encode()
        cle = HKDF(algorithm=hashes.SHA256(), length=32, salt=f"nexusecole-{usage}-v1".encode(),
                   info=schema.encode()).derive(maitre)
        _cache[(usage, schema)] = cle
    return cle


def chiffrer(texte, contexte):
    if not texte:
        return ""
    nonce = os.urandom(12)
    chiffre = AESGCM(_derivee("donnees")).encrypt(nonce, texte.encode(), contexte.encode())
    return PREFIXE + base64.b64encode(nonce + chiffre).decode()


def dechiffrer(valeur, contexte):
    if not valeur or not valeur.startswith(PREFIXE):
        return valeur  # vide, ou ancienne valeur en clair pas encore migrée
    try:
        brut = base64.b64decode(valeur[len(PREFIXE):])
        return AESGCM(_derivee("donnees")).decrypt(brut[:12], brut[12:], contexte.encode()).decode()
    except (InvalidTag, ValueError):
        journal.error("Déchiffrement impossible (%s, école %s) : clé changée ou donnée altérée.",
                      contexte, connection.schema_name)
        return ""


def chiffres_telephone(numero):
    """Forme normalisée d'un numéro pour la recherche : ses 8 derniers chiffres (Sénégal 9, Mali/Burkina 8…)."""
    return "".join(c for c in str(numero or "") if c.isdigit())[-8:]


def empreinte_telephone(numero):
    n = chiffres_telephone(numero)
    if len(n) < 8:
        return ""
    return hmac.new(_derivee("index"), n.encode(), hashlib.sha256).hexdigest()[:32]


class ChampChiffre(models.TextField):
    """Texte chiffré en base, en clair dans le code. Pas de recherche SQL sur son contenu."""

    def _contexte(self):
        return f"{self.model._meta.label}.{self.name}"

    def from_db_value(self, value, expression, connection_):
        return dechiffrer(value, self._contexte()) if value is not None else value

    def get_prep_value(self, value):
        value = super().get_prep_value(value)
        if value is None:
            return None
        if value.startswith(PREFIXE):  # déjà chiffré (copie d'une ligne brute)
            return value
        return chiffrer(value, self._contexte())


class EmpreinteTelephone(models.CharField):
    """Empreinte HMAC d'un champ téléphone de la même ligne, recalculée à chaque enregistrement."""

    def __init__(self, *args, source=None, **kwargs):
        self.source = source
        kwargs.setdefault("max_length", 32)
        kwargs.setdefault("blank", True)
        kwargs.setdefault("default", "")
        kwargs.setdefault("editable", False)
        kwargs.setdefault("db_index", True)
        super().__init__(*args, **kwargs)

    def deconstruct(self):
        name, path, args, kwargs = super().deconstruct()
        kwargs["source"] = self.source
        return name, path, args, kwargs

    def pre_save(self, model_instance, add):
        valeur = empreinte_telephone(getattr(model_instance, self.source))
        setattr(model_instance, self.attname, valeur)
        return valeur


def q_telephone(texte, *champs_empreinte):
    """Q() qui retrouve un numéro complet saisi (≥ 8 chiffres) via ses empreintes ; None si ce n'est pas un numéro."""
    from django.db.models import Q

    e = empreinte_telephone(texte) if sum(c.isdigit() for c in texte) >= 8 else ""
    if not e:
        return None
    q = Q()
    for champ in champs_empreinte:
        q |= Q(**{champ: e})
    return q
