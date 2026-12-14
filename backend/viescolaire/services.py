"""Règles métier de la vie scolaire : sorties, santé, discipline, signalements."""
import base64
import hashlib
import hmac
import secrets
from datetime import timedelta

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from comptes.chiffrement import _derivee
from messagerie import services as messages
from messagerie.models import Message, ReglagesMessages

from .models import CodeSortie, DossierSante, EchangeSignalement, Fait, PersonneAutorisee, Remise, Signalement, TentativeCode

ESSAIS_MAX = 5          # codes erronés tolérés par élève et par jour
CODES_PAR_JOUR = 3      # codes valables en même temps pour un élève
JOURS_D_AVANCE = 7


def _heure(instant):
    return f"{timezone.localtime(instant):%H h %M}"


def _classe(eleve):
    return f" ({eleve.classe.nom})" if eleve.classe_id else ""


# --------------------------------------------------------------------------- #
# Santé : la consigne courte, seule information montrée hors du dossier
# --------------------------------------------------------------------------- #
def alerte_sante(eleve):
    try:
        d = eleve.sante
    except DossierSante.DoesNotExist:
        return None
    if d.niveau == DossierSante.Niveau.AUCUN:
        return None
    return {"niveau": d.niveau, "texte": d.alerte or d.get_niveau_display()}


# --------------------------------------------------------------------------- #
# Sorties
# --------------------------------------------------------------------------- #
def empreinte_code(eleve_id, jour, code):
    """HMAC-SHA256(clé de l'école, « élève:jour:code ») : le code n'est valable que pour cet élève, ce jour-là."""
    return hmac.new(_derivee("code-sortie"), f"{eleve_id}:{jour.isoformat()}:{code}".encode(), hashlib.sha256).hexdigest()


def creer_code(eleve, porteur, lien, jour, par):
    """Renvoie (CodeSortie, code en clair). Le code n'est montré qu'une fois, à celui qui le crée."""
    porteur = (porteur or "").strip()
    if not porteur:
        raise ValidationError("Indiquez le nom de la personne qui viendra chercher l'enfant.")
    aujourd_hui = timezone.localdate()
    if not (aujourd_hui <= jour <= aujourd_hui + timedelta(days=JOURS_D_AVANCE)):
        raise ValidationError(f"Le code se crée pour aujourd'hui ou l'un des {JOURS_D_AVANCE} prochains jours.")
    actifs = CodeSortie.objects.filter(eleve=eleve, jour=jour, utilise_le__isnull=True, annule_le__isnull=True)
    if actifs.count() >= CODES_PAR_JOUR:
        raise ValidationError("Plusieurs codes sont déjà en attente pour ce jour : annulez-en un d'abord.")
    code = f"{secrets.randbelow(10**6):06d}"
    c = CodeSortie.objects.create(eleve=eleve, porteur=porteur[:120], lien=(lien or "").strip()[:40], jour=jour,
                                  empreinte=empreinte_code(eleve.pk, jour, code), cree_par=par)
    return c, code


def _verifier_code(eleve, code, par):
    aujourd_hui = timezone.localdate()
    debut = timezone.now() - timedelta(hours=18)
    if TentativeCode.objects.filter(eleve=eleve, le__gte=debut).count() >= ESSAIS_MAX:
        raise ValidationError("Trop de codes erronés pour cet élève aujourd'hui : les codes sont bloqués. Appelez un parent.")
    code = "".join(c for c in str(code or "") if c.isdigit())
    c = CodeSortie.objects.filter(eleve=eleve, jour=aujourd_hui, utilise_le__isnull=True, annule_le__isnull=True,
                                  empreinte=empreinte_code(eleve.pk, aujourd_hui, code)).first() if len(code) == 6 else None
    if c is None:
        TentativeCode.objects.create(eleve=eleve, par=par)
        raise ValidationError("Code incorrect, déjà utilisé ou prévu pour un autre jour. Ne remettez pas l'enfant.")
    return c


def remettre(eleve, par, mode, *, responsable=None, personne=None, code=None, remis_a="", lien="", observation=""):
    """Enregistre la sortie après avoir vérifié le droit de la personne, puis prévient les parents."""
    observation = (observation or "").strip()[:200]
    donnees = {"eleve": eleve, "mode": mode, "par": par, "observation": observation}
    if mode == Remise.Mode.RESPONSABLE:
        l = eleve.liens.select_related("responsable").filter(responsable_id=responsable).first()
        if l is None:
            raise ValidationError("Cette personne n'est pas un responsable de l'élève.")
        if not l.peut_recuperer:
            raise ValidationError(f"{l.responsable} n'est PAS autorisé(e) à récupérer l'élève. Prévenez la direction.")
        donnees.update(responsable=l.responsable, remis_a=str(l.responsable), lien=l.get_lien_display())
    elif mode == Remise.Mode.PERSONNE:
        p = PersonneAutorisee.objects.filter(eleve=eleve, pk=personne).first()
        if p is None or not p.valable:
            raise ValidationError("Cette autorisation n'existe pas ou n'est plus valable.")
        donnees.update(personne=p, remis_a=p.nom, lien=p.lien)
    elif mode == Remise.Mode.CODE:
        c = _verifier_code(eleve, code, par)
        donnees.update(code=c, remis_a=c.porteur, lien=c.lien)
    elif mode == Remise.Mode.SEUL:
        if not eleve.sortie_autonome:
            raise ValidationError("Cet élève n'est pas autorisé à sortir seul.")
    elif mode == Remise.Mode.EXCEPTION:
        remis_a = (remis_a or "").strip()
        if not remis_a or len(observation) < 5:
            raise ValidationError("Indiquez à qui l'enfant est remis et quel parent a donné son accord (nom, heure de l'appel).")
        donnees.update(remis_a=remis_a[:120], lien=(lien or "").strip()[:40])
    else:
        raise ValidationError("Mode de sortie inconnu.")

    with transaction.atomic():
        r = Remise.objects.create(**donnees)
        if r.code_id:
            CodeSortie.objects.filter(pk=r.code_id).update(utilise_le=r.le)
    if ReglagesMessages.actuels().envoi_sortie:
        if mode == Remise.Mode.SEUL:
            quoi = f"a quitté l'école à {_heure(r.le)} (sortie autonome)"
        else:
            quoi = f"a été remis{'e' if eleve.sexe == 'F' else ''} à {r.remis_a}{f' ({r.lien.lower()})' if r.lien else ''} à {_heure(r.le)}"
        suite = " Sortie exceptionnelle : si vous n'avez pas donné votre accord, appelez l'école tout de suite." \
            if mode == Remise.Mode.EXCEPTION else ""
        messages.notifier(Message.Type.SORTIE, eleve, f"{eleve.prenom} {eleve.nom}{_classe(eleve)} {quoi}.{suite}",
                          cle=f"sortie:{r.pk}", urgent=mode == Remise.Mode.EXCEPTION, par=par)
    return r


# --------------------------------------------------------------------------- #
# Infirmerie
# --------------------------------------------------------------------------- #
def apres_visite(visite, par):
    if not ReglagesMessages.actuels().envoi_infirmerie:
        return
    e = visite.eleve
    suites = {"classe": "Il a pu retourner en classe.", "repos": "Il reste au repos à l'école.",
              "parents": "Merci de venir le chercher.", "evacue": "Il a été conduit vers une structure de santé : appelez l'école."}
    suite = suites[visite.suite]
    if e.sexe == "F":
        suite = suite.replace("Il ", "Elle ").replace("le chercher", "la chercher").replace("conduit", "conduite")
    grave = visite.suite in ("parents", "evacue")
    # Le motif médical n'est pas écrit dans le message : il passe par des prestataires (SMS, WhatsApp)
    m = messages.notifier(Message.Type.SANTE, e, f"{e.prenom} {e.nom}{_classe(e)} est passé{'e' if e.sexe == 'F' else ''} à "
                          f"l'infirmerie à {_heure(visite.le)}. {suite}", cle=f"infirmerie:{visite.pk}", urgent=grave, par=par)
    if m and not visite.parents_prevenus:
        visite.parents_prevenus = True
        visite.save(update_fields=["parents_prevenus"])


# --------------------------------------------------------------------------- #
# Discipline et mérites
# --------------------------------------------------------------------------- #
INCIDENTS = {
    "retards": "Retards répétés", "travail": "Travail non fait", "insolence": "Insolence", "bavardage": "Perturbation du cours",
    "tricherie": "Tricherie", "telephone": "Téléphone en classe", "tenue": "Tenue non conforme", "bagarre": "Bagarre",
    "degradation": "Dégradation du matériel", "harcelement": "Harcèlement ou moqueries", "vol": "Vol", "autre": "Autre",
}
MERITES = {
    "travail": "Travail remarquable", "progres": "Progrès notables", "entraide": "Entraide", "civisme": "Civisme",
    "participation": "Participation en classe", "sport": "Sport et culture", "autre": "Autre",
}
BAREME = {1: 1, 2: 3, 3: 6}  # points retirés selon la gravité ; un mérite en rapporte autant


def enregistrer_fait(inscription, par, donnees, informer=True):
    nature = donnees.get("nature")
    catalogue = INCIDENTS if nature == Fait.Nature.INCIDENT else MERITES if nature == Fait.Nature.MERITE else None
    if catalogue is None or donnees.get("categorie") not in catalogue:
        raise ValidationError("Nature ou catégorie inconnue.")
    try:
        gravite = int(donnees.get("gravite") or 1)
    except (TypeError, ValueError):
        gravite = 0
    if gravite not in BAREME:
        raise ValidationError("La gravité va de 1 à 3.")
    sanction = donnees.get("sanction") or ""
    if sanction not in Fait.Sanction.values or (nature == Fait.Nature.MERITE and sanction):
        raise ValidationError("Sanction inconnue.")
    description = (donnees.get("description") or "").strip()
    if nature == Fait.Nature.INCIDENT and gravite >= 2 and len(description) < 10:
        raise ValidationError("Décrivez les faits : un incident sérieux doit pouvoir être expliqué aux parents.")
    f = Fait.objects.create(inscription=inscription, nature=nature, categorie=donnees["categorie"], gravite=gravite,
                            points=BAREME[gravite] * (1 if nature == Fait.Nature.MERITE else -1), description=description,
                            sanction=sanction, date=donnees.get("date") or timezone.localdate(), par=par)
    if informer and ReglagesMessages.actuels().envoi_discipline:
        e = inscription.eleve
        if nature == Fait.Nature.MERITE:
            texte = f"Bonne nouvelle : {e.prenom} {e.nom} ({inscription.classe.nom}) a reçu un mérite — {catalogue[f.categorie].lower()}. Félicitations !"
        else:
            texte = (f"{e.prenom} {e.nom} ({inscription.classe.nom}) : un incident a été relevé le {f.date:%d/%m} — "
                     f"{catalogue[f.categorie].lower()}."
                     + (f" Sanction : {f.get_sanction_display().lower()}." if sanction else "")
                     + (" Merci de prendre contact avec l'école." if gravite == 3 or sanction in ("convocation", "exclusion", "conseil") else ""))
        if messages.notifier(Message.Type.DISCIPLINE, e, texte, cle=f"fait:{f.pk}", urgent=gravite == 3, par=par):
            f.parents_informes = True
            f.save(update_fields=["parents_informes"])
    return f


def bilan(inscription):
    faits = list(inscription.faits.all())
    return {"points": sum(f.points for f in faits),
            "incidents": sum(1 for f in faits if f.nature == Fait.Nature.INCIDENT),
            "merites": sum(1 for f in faits if f.nature == Fait.Nature.MERITE)}


# --------------------------------------------------------------------------- #
# Signalements anonymes
# --------------------------------------------------------------------------- #
CATEGORIES_SIGNALEMENT = {
    "harcelement": "Harcèlement, moqueries, exclusion", "violence": "Violence physique", "racket": "Racket ou vol",
    "adulte": "Comportement déplacé d'un adulte", "en_ligne": "Harcèlement en ligne (WhatsApp, réseaux)",
    "danger": "Élève en danger", "autre": "Autre",
}


def empreinte_suivi(code):
    propre = "".join(c for c in str(code or "").upper() if c.isalnum())
    return hmac.new(_derivee("suivi-signalement"), propre.encode(), hashlib.sha256).hexdigest()


def deposer_signalement(donnees):
    texte = (donnees.get("texte") or "").strip()
    if donnees.get("categorie") not in CATEGORIES_SIGNALEMENT:
        raise ValidationError("Choisissez ce que vous voulez signaler.")
    if len(texte) < 20:
        raise ValidationError("Expliquez ce qui se passe en quelques phrases (au moins 20 caractères).")
    # 80 bits d'aléa, en base32 sans caractères ambigus : impossible à deviner, facile à recopier
    brut = base64.b32encode(secrets.token_bytes(10)).decode()
    code = "-".join(brut[i:i + 4] for i in range(0, 16, 4))
    s = Signalement.objects.create(empreinte=empreinte_suivi(code), categorie=donnees["categorie"], texte=texte[:4000],
                                   lieu=(donnees.get("lieu") or "").strip()[:200],
                                   personnes=(donnees.get("personnes") or "").strip()[:300])
    return s, code


def signalement_par_code(code):
    return Signalement.objects.filter(empreinte=empreinte_suivi(code)).first()


def repondre(signalement, texte, *, par=None, interne=False):
    texte = (texte or "").strip()
    if len(texte) < 2:
        raise ValidationError("Le message est vide.")
    if signalement.statut == Signalement.Statut.CLOS and par is None:
        raise ValidationError("Ce signalement est clos. Vous pouvez en déposer un nouveau.")
    e = EchangeSignalement.objects.create(signalement=signalement, de_l_ecole=par is not None, interne=bool(interne and par),
                                          texte=texte[:4000], par=par)
    if par is not None and signalement.statut == Signalement.Statut.NOUVEAU:
        signalement.statut = Signalement.Statut.EN_COURS
        signalement.save(update_fields=["statut"])
    return e
