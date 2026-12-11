"""
Paiement en ligne par mobile money (Wave, Orange Money, Free Money…) :
recharge du porte-monnaie de la carte ET règlement direct d'une échéance de frais scolaires.

Parcours : le parent demande → l'opérateur encaisse → l'opérateur confirme (notification serveur
à serveur, signée) → le porte-monnaie est crédité ou le reçu est émis, une seule fois.

Opérateurs :
- Wave Checkout : actif dès que l'école a saisi la clé d'API et le secret de webhook de SON compte
  Wave Business (Établissement → Paiement mobile). L'argent va directement sur le compte de l'école.
- Simulation : démonstration du parcours complet sans argent réel.
- Orange Money / Free Money : en attendant leurs API marchandes, les paiements reçus sur le compte
  de l'école se rapprochent automatiquement depuis le relevé (finances.rapprochement).

⚠️ Le simulateur crédite sans argent réel : il ne doit JAMAIS être actif pour une vraie école
(PAIEMENT_MOBILE_SIMULATION vide par défaut ; « lycee_demo » le limite à l'école de démonstration).
"""
import hashlib
import hmac
import json
import secrets
import time
import urllib.error
import urllib.request

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import connection, transaction
from django.utils import timezone

from comptes.securite import chiffrer, dechiffrer

from .models import DemandeRecharge, Mouvement, ReglagesPaiementMobile
from .services import crediter, portefeuille_de

OPERATEURS = {"wave": "Wave", "orange_money": "Orange Money", "free_money": "Free Money"}
MONTANT_MIN, MONTANT_MAX = 100, 500_000
TOLERANCE_SIGNATURE = 300  # secondes


class PaiementMobileIndisponible(Exception):
    pass


def simulation_active():
    """Simulation pour toutes les écoles (« true », développement) ou seulement celles listées (ex. l'école de démo)."""
    valeur = getattr(settings, "PAIEMENT_MOBILE_SIMULATION", "")
    if valeur is True or str(valeur).strip().lower() in ("true", "1", "oui"):
        return True
    return connection.schema_name in {s.strip() for s in str(valeur or "").split(",") if s.strip()}


# --------------------------------------------------------------------------- #
# Wave Checkout
# --------------------------------------------------------------------------- #
class Wave:
    API = "https://api.wave.com/v1/checkout/sessions"

    def __init__(self, reglages):
        self.cle = dechiffrer(reglages.wave_cle_api)
        self.secret = dechiffrer(reglages.wave_secret_webhook)

    @staticmethod
    def pour_ecole():
        r = ReglagesPaiementMobile.actuels()
        return Wave(r) if r.wave_actif and r.wave_cle_api and r.wave_secret_webhook else None

    def creer_session(self, demande, url_retour):
        corps = json.dumps({"amount": str(demande.montant), "currency": "XOF", "client_reference": demande.reference,
                            "success_url": url_retour + "?paiement=ok", "error_url": url_retour + "?paiement=echec"}).encode()
        req = urllib.request.Request(self.API, data=corps, method="POST", headers={
            "Authorization": f"Bearer {self.cle}", "Content-Type": "application/json",
            "Idempotency-Key": demande.reference})
        try:
            with urllib.request.urlopen(req, timeout=15) as r:
                rep = json.loads(r.read())
        except (urllib.error.URLError, TimeoutError, ValueError) as e:
            raise PaiementMobileIndisponible(f"Wave ne répond pas ({e}). Réessayez dans un instant ou payez à la caisse.")
        return rep["id"], rep["wave_launch_url"]

    def signature_valide(self, corps: bytes, entete: str, maintenant=None):
        """En-tête « Wave-Signature: t=<horodatage>,v1=<hmac>[,v1=…] » ; HMAC-SHA256(secret, t + corps)."""
        parts = [p.split("=", 1) for p in (entete or "").split(",") if "=" in p]
        t = next((v for k, v in parts if k.strip() == "t"), "")
        signatures = [v.strip() for k, v in parts if k.strip() == "v1"]
        if not t.isdigit() or not signatures:
            return False
        if abs((maintenant or time.time()) - int(t)) > TOLERANCE_SIGNATURE:  # rejeu d'une vieille notification
            return False
        attendu = hmac.new(self.secret.encode(), t.encode() + corps, hashlib.sha256).hexdigest()
        return any(hmac.compare_digest(attendu, s) for s in signatures)


def enregistrer_wave(cle_api=None, secret_webhook=None, actif=None):
    r = ReglagesPaiementMobile.actuels()
    if cle_api:
        r.wave_cle_api = chiffrer(cle_api.strip())
    if secret_webhook:
        r.wave_secret_webhook = chiffrer(secret_webhook.strip())
    if actif is not None:
        r.wave_actif = bool(actif) and bool(r.wave_cle_api and r.wave_secret_webhook)
    r.save()
    return r


def etat():
    r = ReglagesPaiementMobile.actuels()
    return {"wave": {"actif": r.wave_actif, "cle_saisie": bool(r.wave_cle_api), "secret_saisi": bool(r.wave_secret_webhook)},
            "simulation": simulation_active()}


# --------------------------------------------------------------------------- #
# Demandes
# --------------------------------------------------------------------------- #
def _ouvrir(demande, url_retour):
    """Renvoie l'adresse de paiement : page Wave, ou simulateur."""
    wave = Wave.pour_ecole() if demande.operateur == "wave" else None
    if wave:
        demande.session_operateur, url = wave.creer_session(demande, url_retour)
        demande.save(update_fields=["session_operateur"])
        return url
    if simulation_active():
        return f"/paiement-simule/{demande.reference}"
    raise PaiementMobileIndisponible(
        f"Le paiement par {OPERATEURS[demande.operateur]} n'est pas encore activé pour cette école : payez à la caisse.")


def operateurs_disponibles():
    if simulation_active():
        return list(OPERATEURS)
    return ["wave"] if Wave.pour_ecole() else []


@transaction.atomic
def demander_recharge(eleve, montant, operateur, par, url_retour=""):
    """Crée la demande et renvoie l'adresse de paiement à ouvrir (page de l'opérateur ou simulateur)."""
    if operateur not in OPERATEURS:
        raise ValidationError("Opérateur inconnu.")
    if not MONTANT_MIN <= montant <= MONTANT_MAX:
        raise ValidationError(f"Montant entre {MONTANT_MIN} et {MONTANT_MAX}.")
    if operateur not in operateurs_disponibles():
        raise PaiementMobileIndisponible(
            f"La recharge par {OPERATEURS[operateur]} n'est pas encore activée pour cette école : rechargez à la caisse.")
    demande = DemandeRecharge.objects.create(portefeuille=portefeuille_de(eleve), montant=montant, operateur=operateur,
                                             reference=secrets.token_urlsafe(18), demandee_par=par)
    return demande, _ouvrir(demande, url_retour)


@transaction.atomic
def demander_paiement_echeance(echeance, operateur, par, url_retour=""):
    """Le parent règle directement le reste d'une échéance (sans passer par le porte-monnaie)."""
    from finances.models import Echeance
    if operateur not in OPERATEURS:
        raise ValidationError("Opérateur inconnu.")
    e = Echeance.objects.avec_soldes().get(pk=echeance.pk)
    if e.reste <= 0:
        raise ValidationError("Cette échéance est déjà réglée.")
    if operateur not in operateurs_disponibles():
        raise PaiementMobileIndisponible(
            f"Le paiement par {OPERATEURS[operateur]} n'est pas encore activé pour cette école : payez à la caisse.")
    demande = DemandeRecharge.objects.create(echeance=e, montant=e.reste, operateur=operateur,
                                             reference=secrets.token_urlsafe(18), demandee_par=par)
    return demande, _ouvrir(demande, url_retour)


def libelle(demande):
    if demande.echeance_id:
        insc = demande.echeance.inscription
        return f"{demande.echeance.libelle} – {insc.eleve.prenom} {insc.eleve.nom}"
    return f"Recharge de la carte – {demande.portefeuille.eleve.prenom}"


@transaction.atomic
def traiter_resultat(reference, succes, reference_operateur=""):
    """
    Point unique de traitement d'une confirmation d'opérateur. Idempotent : une notification
    rejouée (ou reçue deux fois) ne crédite jamais deux fois.
    """
    demande = (DemandeRecharge.objects.select_for_update(of=("self",))
               .select_related("portefeuille__eleve", "echeance__inscription").filter(reference=reference).first())
    if demande is None:
        raise ValidationError("Demande de paiement inconnue.")
    if demande.statut != DemandeRecharge.Statut.EN_ATTENTE:
        return demande
    demande.traitee_le = timezone.now()
    demande.reference_operateur = reference_operateur
    if not succes:
        demande.statut = DemandeRecharge.Statut.ECHOUEE
    elif demande.echeance_id:
        from finances.services import encaisser
        from finances.models import Echeance
        e = Echeance.objects.avec_soldes().get(pk=demande.echeance_id)
        if e.reste <= 0:
            # Réglée entre-temps (à la caisse) : l'argent reçu va sur le porte-monnaie plutôt que d'être perdu
            demande.mouvement = crediter(e.inscription.eleve, demande.montant, type_=Mouvement.Type.RECHARGE,
                                         libelle=f"Trop-perçu {OPERATEURS[demande.operateur]} – {e.libelle}",
                                         reference=reference_operateur or reference, par=demande.demandee_par,
                                         moyen=demande.operateur)
        else:
            montant = min(demande.montant, e.reste)
            demande.paiement = encaisser(e.inscription, montant=montant, moyen=demande.operateur,
                                         encaisse_par=demande.demandee_par, echeances=[e.pk],
                                         reference=reference_operateur or reference,
                                         observation=f"Payé en ligne par {OPERATEURS[demande.operateur]}")
            if demande.montant > montant:
                crediter(e.inscription.eleve, demande.montant - montant, type_=Mouvement.Type.RECHARGE,
                         libelle=f"Trop-perçu {OPERATEURS[demande.operateur]}", reference=reference_operateur or reference,
                         par=demande.demandee_par, moyen=demande.operateur)
        demande.statut = DemandeRecharge.Statut.PAYEE
    else:
        demande.mouvement = crediter(demande.portefeuille.eleve, demande.montant, type_=Mouvement.Type.RECHARGE,
                                     libelle=f"Recharge {OPERATEURS[demande.operateur]}", reference=reference_operateur or reference,
                                     par=demande.demandee_par, moyen=demande.operateur)
        demande.statut = DemandeRecharge.Statut.PAYEE
    demande.save()
    return demande
