"""Rédaction et envoi des messages aux familles. N'empêche jamais l'action d'origine (paiement, appel)."""
import logging

from django.db import connection
from django.utils import timezone

from . import fournisseurs
from .models import Message, ReglagesMessages

log = logging.getLogger(__name__)


def _ecole():
    from clients.models import Ecole
    t = getattr(connection, "tenant", None)
    return t if hasattr(t, "infos_pays") else Ecole.objects.filter(schema_name=connection.schema_name).first()


def contact(eleve):
    """(nom, téléphone) du contact principal de l'élève."""
    for lien in eleve.liens.select_related("responsable"):
        if lien.responsable.telephone:
            r = lien.responsable
            return (f"{r.prenom} {r.nom}".strip(), r.telephone)
    return ("", eleve.telephone_parent) if eleve.telephone_parent else (None, None)


def signer(texte):
    r = ReglagesMessages.actuels()
    ecole = _ecole()
    return f"{texte}\n— {r.signature or (ecole.nom if ecole else 'L’école')}"


def envoyer(type_, eleve, texte, *, telephone=None, destinataire="", par=None, cle="", canal=None):
    """Crée le message et tente l'envoi. Renvoie le Message (ou None si personne à joindre / déjà envoyé)."""
    try:
        if cle and Message.objects.filter(cle=cle).exists():
            return None
        if telephone is None:
            destinataire, telephone = contact(eleve)
        if not telephone:
            return None
        reglages = ReglagesMessages.actuels()
        canal = canal or reglages.canal
        m = Message.objects.create(type=type_, canal=canal, telephone=telephone, destinataire=destinataire or "",
                                   texte=signer(texte), eleve=eleve, cree_par=par, cle=cle)
        expedier(m)
        return m
    except Exception:  # le message ne doit jamais bloquer un encaissement ou un appel
        log.exception("Message non créé")
        return None


def expedier(m):
    ecole = _ecole()
    numero = fournisseurs.numero_international(m.telephone, ecole.infos_pays.indicatif if ecole else "221",
                                               ecole.infos_pays.chiffres if ecole else 9)
    f = fournisseurs.fournisseur(m.canal)
    if f is None:
        m.statut = Message.Statut.SIMULE
    else:
        try:
            m.reference = f.envoyer(numero, m.texte)
            m.canal, m.statut, m.envoye_le, m.erreur = f.nom, Message.Statut.ENVOYE, timezone.now(), ""
        except fournisseurs.Echec as e:
            m.statut, m.erreur = Message.Statut.ECHEC, str(e)[:300]
    m.save()
    return m


def montant(n):
    return f"{n:,}".replace(",", " ") + " FCFA"


# --------------------------------------------------------------------------- #
# Messages automatiques
# --------------------------------------------------------------------------- #
def apres_paiement(paiement):
    if not ReglagesMessages.actuels().envoi_recu:
        return
    from finances.models import Echeance
    insc = paiement.inscription
    reste = sum(e.reste for e in Echeance.objects.filter(inscription=insc).avec_soldes().filter(reste__gt=0))
    texte = (f"Bonjour, nous avons bien reçu {montant(paiement.montant)} pour {insc.eleve.prenom} {insc.eleve.nom} "
             f"({insc.classe.nom}). Reçu n° {paiement.numero_recu} du {timezone.localtime(paiement.encaisse_le):%d/%m/%Y}."
             + (f" Reste à payer sur l'année : {montant(reste)}." if reste else " Frais de l'année entièrement réglés. Merci !"))
    envoyer(Message.Type.RECU, insc.eleve, texte, cle=f"recu:{paiement.pk}")


def apres_absence(absence):
    if not ReglagesMessages.actuels().envoi_absence or absence.justifiee:
        return
    e = absence.inscription.eleve
    quoi = "en retard" if absence.type == "retard" else "absent" + ("e" if e.sexe == "F" else "")
    if absence.date == timezone.localdate():
        moment = {"matin": "ce matin", "apres_midi": "cet après-midi"}.get(absence.creneau, "aujourd'hui")
    else:
        moment = f"le {absence.date:%d/%m}" + {"matin": " au matin", "apres_midi": " l'après-midi"}.get(absence.creneau, "")
    texte = (f"Bonjour, {e.prenom} {e.nom} ({absence.inscription.classe.nom}) a été {quoi} {moment}. "
             "Merci de nous en indiquer le motif.")
    envoyer(Message.Type.ABSENCE, e, texte, cle=f"absence:{absence.pk}")


def relance(inscription, par=None):
    from finances.models import Echeance
    echues = list(Echeance.objects.filter(inscription=inscription, date_limite__lt=timezone.localdate())
                  .avec_soldes().filter(reste__gt=0))
    if not echues:
        return None
    total = sum(e.reste for e in echues)
    e = inscription.eleve
    texte = (f"Bonjour, sauf erreur de notre part, {montant(total)} restent dus pour {e.prenom} {e.nom} "
             f"({inscription.classe.nom}) : {', '.join(x.libelle for x in echues[:4])}{'…' if len(echues) > 4 else ''}. "
             "Vous pouvez régler à la caisse ou par Wave / Orange Money. Merci de votre confiance.")
    return envoyer(Message.Type.RELANCE, e, texte, par=par, cle=f"relance:{inscription.pk}:{timezone.localdate()}")
