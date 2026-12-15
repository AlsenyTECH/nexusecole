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
    """Envoi par téléphone : le canal de l'école d'abord ; s'il échoue, l'autre canal configuré (WhatsApp → SMS)."""
    ecole = _ecole()
    numero = fournisseurs.numero_international(m.telephone, ecole.infos_pays.indicatif if ecole else "221",
                                               ecole.infos_pays.chiffres if ecole else 9)
    canal = m.canal if m.canal in fournisseurs.FOURNISSEURS else ReglagesMessages.actuels().canal
    premier = fournisseurs.fournisseur(canal)
    if premier is None:
        m.canal, m.statut = canal, Message.Statut.SIMULE
    else:
        secours = [f for f in fournisseurs.FOURNISSEURS.values() if f is not premier and f.disponible()]
        for f in [premier, *secours]:
            try:
                m.reference = f.envoyer(numero, m.texte)
                m.canal, m.statut, m.envoye_le, m.erreur = f.nom, Message.Statut.ENVOYE, timezone.now(), ""
                break
            except fournisseurs.Echec as e:
                m.canal, m.statut, m.erreur = f.nom, Message.Statut.ECHEC, str(e)[:300]
    m.save()
    return m


# --------------------------------------------------------------------------- #
# Cascade : application (gratuit) → WhatsApp → SMS
# --------------------------------------------------------------------------- #
TITRES = {"recu": "Paiement reçu", "absence": "Absence", "relance": "Scolarité", "evaluation": "Évaluation",
          "annonce": "Message de l'école", "sortie": "Sortie de l'école", "sante": "Infirmerie", "discipline": "Vie scolaire", "transport": "Transport scolaire"}
CANAL_APP = "app"


def comptes_des_parents(eleve):
    from comptes.models import Utilisateur
    return list(Utilisateur.objects.filter(is_active=True, responsable__liens__eleve=eleve,
                                           responsable__liens__acces_app=True).distinct())


def notifier(type_, eleve, texte, *, cle="", urgent=False, par=None):
    """
    Prévient la famille par le canal le moins cher qui marche :
    1. notification de l'application, si un parent l'a activée sur son téléphone ;
    2. sinon, ou si le message est urgent, WhatsApp ou SMS tout de suite (expedier gère le repli entre les deux) ;
    3. une notification restée non lue passe par le téléphone après le délai réglé par l'école (voir escalader).
    Renvoie le Message, ou None si personne n'est joignable. Ne bloque jamais l'action d'origine.
    """
    try:
        if cle and Message.objects.filter(cle=cle).exists():
            return None
        from . import push

        destinataire, telephone = contact(eleve)
        comptes = comptes_des_parents(eleve)
        if not telephone and not comptes:
            return None
        m = Message.objects.create(type=type_, canal=CANAL_APP if comptes else ReglagesMessages.actuels().canal,
                                   telephone=telephone or "", destinataire=destinataire or "", texte=signer(texte),
                                   eleve=eleve, cree_par=par, cle=cle, urgent=urgent)
        servis = push.envoyer_a(comptes, TITRES.get(type_, "Message de l'école"), texte) if comptes else 0
        if servis:
            m.canal, m.statut, m.pousse_le = CANAL_APP, Message.Statut.ENVOYE, timezone.now()
            m.envoye_le = m.pousse_le
            m.save()
        if telephone and (urgent or not servis):
            expedier(m)
        elif not servis:  # un compte mais ni téléphone ni appareil abonné : le message attend dans l'application
            m.statut = Message.Statut.ENVOYE
            m.save(update_fields=["statut"])
        return m
    except Exception:
        log.exception("Notification non créée")
        return None


def escalader():
    """Notifications de l'application restées non lues au-delà du délai : on passe par le téléphone."""
    from datetime import timedelta

    maintenant = timezone.now()
    limite = maintenant - timedelta(minutes=ReglagesMessages.actuels().delai_escalade)
    n = 0
    for m in (Message.objects.filter(canal=CANAL_APP, lu_le__isnull=True, pousse_le__isnull=False, cree_le__lt=limite,
                                     cree_le__gt=maintenant - timedelta(days=2)).exclude(telephone="")[:50]):
        expedier(m)
        n += 1
    return n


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
    notifier(Message.Type.RECU, insc.eleve, texte, cle=f"recu:{paiement.pk}")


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
    notifier(Message.Type.ABSENCE, e, texte, cle=f"absence:{absence.pk}")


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
