"""Émission, vérification et annulation des certificats signés (scolarité, radiation, exeat)."""
import base64
import hashlib
import secrets

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from pedagogie.services import _cle_privee, canonique, cle_publique_b64

from .models import AnneeScolaire, Certificat, Inscription

PREFIXES = {Certificat.Type.SCOLARITE: "CS", Certificat.Type.RADIATION: "CR", Certificat.Type.EXEAT: "EX"}


@transaction.atomic
def emettre(eleve, type_, *, par, ecole, motif="", destination="", date_sortie=None):
    if type_ not in Certificat.Type.values:
        raise ValidationError("Type de certificat inconnu (scolarité, radiation ou exeat).")
    annee = AnneeScolaire.objects.filter(statut=AnneeScolaire.Statut.ACTIVE).first()
    inscription = (Inscription.objects.filter(eleve=eleve, annee=annee).select_related("classe").first() if annee else None)
    if type_ == Certificat.Type.SCOLARITE and not (inscription and inscription.statut == Inscription.Statut.ACTIVE):
        raise ValidationError("L'élève n'est pas inscrit cette année : impossible d'attester sa scolarité.")
    if type_ != Certificat.Type.SCOLARITE and not (motif or "").strip():
        raise ValidationError("Le motif du départ est obligatoire.")
    an = timezone.localdate().year
    prefixe = f"{PREFIXES[type_]}-{an}-"
    n = Certificat.objects.select_for_update().filter(numero__startswith=prefixe).count() + 1
    contenu = {
        "nature": "certificat", "type": type_, "titre": Certificat.Type(type_).label, "numero": f"{prefixe}{n:04d}",
        "ecole": ecole.nom, "ville": ecole.ville,
        "eleve": f"{eleve.prenom} {eleve.nom}", "matricule": eleve.matricule, "ien": eleve.ien, "sexe": eleve.sexe,
        "date_naissance": eleve.date_naissance.isoformat() if eleve.date_naissance else "",
        "lieu_naissance": eleve.lieu_naissance,
        "classe": inscription.classe.nom if inscription else (eleve.classe.nom if eleve.classe else ""),
        "annee": annee.libelle if annee else "",
        "date_entree": eleve.date_entree.isoformat() if eleve.date_entree else "",
        "motif": (motif or "").strip()[:200], "destination": (destination or "").strip()[:120],
        "date_sortie": (date_sortie or timezone.localdate()).isoformat() if type_ != Certificat.Type.SCOLARITE else "",
        "signataire": par.nom_complet, "date": timezone.localdate().isoformat(),
    }
    octets = canonique(contenu)
    return Certificat.objects.create(
        type=type_, eleve=eleve, numero=contenu["numero"], contenu=contenu,
        empreinte=hashlib.sha256(octets).hexdigest(), signature=base64.b64encode(_cle_privee().sign(octets)).decode(),
        code=secrets.token_urlsafe(12)[:16], emis_par=par)


def signature_valide(certificat):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    octets = canonique(certificat.contenu)
    if hashlib.sha256(octets).hexdigest() != certificat.empreinte:
        return False
    try:
        Ed25519PublicKey.from_public_bytes(base64.b64decode(cle_publique_b64())).verify(
            base64.b64decode(certificat.signature), octets)
        return True
    except Exception:
        return False


def annuler(certificat, *, motif):
    if certificat.annule_le:
        raise ValidationError("Ce certificat est déjà annulé.")
    if not (motif or "").strip():
        raise ValidationError("Le motif d'annulation est obligatoire.")
    certificat.annule_le = timezone.now()
    certificat.motif_annulation = motif.strip()[:200]
    certificat.save(update_fields=["annule_le", "motif_annulation"])
    return certificat
