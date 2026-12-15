"""Règles du transport : feuille de route, pointages, position du car, alertes aux familles, clôture."""
from datetime import datetime, timedelta
from math import asin, cos, radians, sin, sqrt

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone

from messagerie.models import Message
from messagerie.services import contact, notifier
from scolarite.models import Inscription
from viescolaire.services import alerte_sante

from .models import Affectation, Arret, Pointage, ReglagesTransport, Trajet

DETOUR = 1.3  # la route est plus longue que la ligne droite
POSITION_FRAICHE = timedelta(minutes=5)
MATIN, SOIR = Trajet.Sens.MATIN, Trajet.Sens.SOIR
MONTEE, DESCENTE, ABSENT = Pointage.Type.MONTEE, Pointage.Type.DESCENTE, Pointage.Type.ABSENT


class HorsLigne(Exception):
    """L'élève n'est pas inscrit sur cette ligne : le chauffeur doit confirmer."""


class EnfantsABord(Exception):
    def __init__(self, eleves):
        self.eleves = eleves


def distance_km(lat1, lng1, lat2, lng2):
    a = sin(radians(lat2 - lat1) / 2) ** 2 + cos(radians(lat1)) * cos(radians(lat2)) * sin(radians(lng2 - lng1) / 2) ** 2
    return 2 * 6371 * asin(sqrt(a))


def _heure(instant):
    return f"{timezone.localtime(instant):%Hh%M}"


def _e(eleve):
    return "e" if eleve.sexe == "F" else ""


def affectations(ligne, sens=None):
    qs = (Affectation.objects.filter(arret__ligne=ligne, inscription__statut=Inscription.Statut.ACTIVE,
                                     inscription__annee__active=True)
          .select_related("inscription__eleve", "inscription__classe", "arret"))
    if sens:
        qs = qs.filter(sens__in=[Affectation.Sens.ALLER_RETOUR, sens])
    return qs.order_by("inscription__eleve__nom", "inscription__eleve__prenom")


def _etat(sens, p):
    if ABSENT in p:
        return "absent"
    if DESCENTE in p:
        return "arrive" if sens == MATIN else "descendu"
    if MONTEE in p:
        return "a_bord"
    return "a_prendre" if sens == MATIN else "attendu"


class Feuille:
    """Vue d'ensemble d'un trajet : arrêts dans l'ordre de passage, élèves et leur état."""

    def __init__(self, trajet):
        self.trajet = trajet
        self.pointages = {}
        for p in trajet.pointages.select_related("eleve"):
            self.pointages.setdefault(p.eleve_id, {})[p.type] = p
        self.attendus = list(affectations(trajet.ligne, trajet.sens))
        arrets = list(trajet.ligne.arrets.all())
        self.arrets = arrets if trajet.sens == MATIN else arrets[::-1]
        self.par_arret = {a.pk: [] for a in self.arrets}
        for aff in self.attendus:
            self.par_arret.setdefault(aff.arret_id, []).append(aff.inscription.eleve)

    def etat(self, eleve):
        return _etat(self.trajet.sens, self.pointages.get(eleve.pk, {}))

    def a_bord(self):
        return [p[MONTEE].eleve for p in self.pointages.values() if MONTEE in p and DESCENTE not in p]

    def restants(self, arret):
        """Élèves que le car doit encore servir à cet arrêt."""
        eleves = self.par_arret.get(arret.pk, [])
        if self.trajet.sens == MATIN:
            return [e for e in eleves if self.etat(e) == "a_prendre"]
        a_bord = [e for e in eleves if self.etat(e) == "a_bord"]
        if a_bord or any(MONTEE in p for p in self.pointages.values()):
            return a_bord
        return [e for e in eleves if self.etat(e) == "attendu"]  # car pas encore chargé : tous ceux qui sont attendus

    def desservi(self, arret):
        if str(arret.pk) in self.trajet.passages:
            return True
        eleves = self.par_arret.get(arret.pk, [])
        fini = ("a_bord", "arrive", "absent") if self.trajet.sens == MATIN else ("descendu", "absent")
        return bool(eleves) and all(self.etat(e) in fini for e in eleves)

    def prochain(self):
        for a in self.arrets:
            if not self.desservi(a) and self.restants(a):
                return a
        return None

    def minutes(self, arret):
        """Minutes estimées avant l'arrivée du car à l'arrêt (None si la position est inconnue ou trop ancienne)."""
        t = self.trajet
        if None in (t.latitude, t.longitude, arret.latitude, arret.longitude) or not t.position_le:
            return None
        if timezone.now() - t.position_le > POSITION_FRAICHE:
            return None
        vitesse = max(5, ReglagesTransport.actuels().vitesse_moyenne)
        return distance_km(t.latitude, t.longitude, arret.latitude, arret.longitude) * DETOUR / vitesse * 60

    def json(self, complet=True):
        t = self.trajet
        prochain = self.prochain() if t.statut == Trajet.Statut.EN_COURS else None

        def eleve_json(e, classe="", hors_ligne=False):
            p = self.pointages.get(e.pk, {})
            d = {"id": e.pk, "prenom": e.prenom, "nom": e.nom, "classe": classe, "etat": self.etat(e),
                 "hors_ligne": hors_ligne,
                 "pointages": {k: {"id": v.pk, "le": v.le, "manuel": v.manuel} for k, v in p.items()}}
            if complet:
                nom, tel = contact(e)
                d.update(alerte=alerte_sante(e), contact=nom or "", telephone=tel or "")
            return d

        classes = {aff.inscription.eleve_id: aff.inscription.classe.nom for aff in self.attendus}
        connus = set(classes)
        return {
            "id": t.pk, "ligne": {"id": t.ligne_id, "nom": t.ligne.nom, "vehicule": t.ligne.vehicule, "telephone": t.ligne.telephone},
            "date": t.date, "sens": t.sens, "sens_libelle": t.get_sens_display(), "statut": t.statut,
            "demarre_le": t.demarre_le, "termine_le": t.termine_le,
            "position": ({"latitude": t.latitude, "longitude": t.longitude, "le": t.position_le}
                         if t.latitude is not None else None),
            "prochain": prochain.pk if prochain else None,
            "total": len(self.attendus), "a_bord": len(self.a_bord()),
            "absents": sum(1 for p in self.pointages.values() if ABSENT in p),
            "arrets": [{"id": a.pk, "nom": a.nom, "heure": a.heure_matin if t.sens == MATIN else a.heure_soir,
                        "latitude": a.latitude, "longitude": a.longitude, "desservi": self.desservi(a),
                        "eleves": [eleve_json(e, classes.get(e.pk, "")) for e in self.par_arret.get(a.pk, [])]}
                       for a in self.arrets],
            "autres": [eleve_json(p[MONTEE].eleve if MONTEE in p else next(iter(p.values())).eleve, hors_ligne=True)
                       for pk, p in self.pointages.items() if pk not in connus],
        }


def peut_conduire(user, ligne):
    return user.a_permission("transport.gerer") or (user.a_permission("transport.conduire") and ligne.conduite_par(user))


def demarrer(ligne, sens, par):
    if sens not in Trajet.Sens.values:
        raise ValidationError("Indiquez le sens : matin ou soir.")
    if not ligne.actif:
        raise ValidationError("Cette ligne est désactivée.")
    if not ligne.arrets.exists():
        raise ValidationError("Cette ligne n'a encore aucun arrêt.")
    trajet, cree = Trajet.objects.get_or_create(ligne=ligne, date=timezone.localdate(), sens=sens, defaults={"par": par})
    return trajet, cree


def _instant(le):
    """Heure du pointage envoyée par le téléphone (saisie hors réseau) : acceptée si elle est d'aujourd'hui et passée."""
    maintenant = timezone.now()
    if not le:
        return maintenant
    try:
        instant = datetime.fromisoformat(str(le).replace("Z", "+00:00"))
    except ValueError:
        return maintenant
    if timezone.is_naive(instant):
        instant = timezone.make_aware(instant)
    return instant if maintenant - timedelta(hours=18) <= instant <= maintenant else maintenant


def _prevenir(trajet, pointage):
    r = ReglagesTransport.actuels()
    if timezone.now() - pointage.le > timedelta(minutes=20) or pointage.force:
        return  # saisie renvoyée bien après coup : l'information n'aiderait plus la famille
    e, ligne, h = pointage.eleve, trajet.ligne.nom, _heure(pointage.le)
    arret = f" à l'arrêt {pointage.arret.nom}" if pointage.arret else ""
    urgent = False
    if pointage.type == MONTEE:
        if not r.prevenir_montee:
            return
        texte = (f"{e.prenom} est monté{_e(e)} dans le car ({ligne}){arret} à {h}." if trajet.sens == MATIN
                 else f"{e.prenom} a pris le car du retour ({ligne}) à {h}.")
    elif pointage.type == DESCENTE:
        if not r.prevenir_descente:
            return
        texte = (f"{e.prenom} est bien arrivé{_e(e)} à l'école avec le car à {h}." if trajet.sens == MATIN
                 else f"{e.prenom} est descendu{_e(e)} du car{arret} à {h}.")
    elif trajet.sens == MATIN:
        texte = f"{e.prenom} n'était pas{arret} au passage du car à {h}. Le car a poursuivi sa route."
    else:
        texte, urgent = f"{e.prenom} n'a pas pris le car du retour ({ligne}) ce soir à {h}.", True
    notifier(Message.Type.TRANSPORT, e, texte, cle=f"car:{pointage.pk}", urgent=urgent, par=pointage.par)


@transaction.atomic
def pointer(trajet, eleve, par, *, type_=None, manuel=False, forcer=False, le=None):
    """Enregistre une montée, une descente ou une absence à l'arrêt. Renvoie la liste des pointages créés."""
    trajet = Trajet.objects.select_for_update().get(pk=trajet.pk)
    if trajet.statut != Trajet.Statut.EN_COURS:
        raise ValidationError("Ce trajet est terminé.")
    aff = affectations(trajet.ligne).filter(inscription__eleve=eleve).first()
    if aff is None and not forcer:
        raise HorsLigne()
    existants = {p.type: p for p in Pointage.objects.filter(trajet=trajet, eleve=eleve)}
    if type_ is None:
        if ABSENT in existants:
            existants.pop(ABSENT).delete()  # finalement présent : on efface l'absence
        type_ = MONTEE if MONTEE not in existants else DESCENTE
    if type_ not in Pointage.Type.values:
        raise ValidationError("Type de pointage inconnu.")
    if type_ in existants:
        raise ValidationError(f"{eleve.prenom} {eleve.nom} : déjà noté ({existants[type_].get_type_display().lower()} à "
                              f"{_heure(existants[type_].le)}).")
    if type_ == ABSENT and (MONTEE in existants or DESCENTE in existants):
        raise ValidationError(f"{eleve.prenom} {eleve.nom} est déjà dans le car.")
    instant = _instant(le)
    arret_eleve = aff.arret if aff else None
    communs = dict(trajet=trajet, eleve=eleve, par=par, manuel=manuel, hors_ligne=aff is None)
    crees = []
    try:
        if type_ == DESCENTE and MONTEE not in existants:  # descente sans montée lue : on reconstitue la montée
            crees.append(Pointage.objects.create(type=MONTEE, le=instant, force=True,
                                                 arret=arret_eleve if trajet.sens == MATIN else None, **communs))
        au_domicile = (type_ == MONTEE and trajet.sens == MATIN) or (type_ == DESCENTE and trajet.sens == SOIR) \
            or (type_ == ABSENT and trajet.sens == MATIN)
        crees.append(Pointage.objects.create(type=type_, le=instant, arret=arret_eleve if au_domicile else None, **communs))
    except IntegrityError:
        raise ValidationError("Ce pointage vient d'être enregistré.")
    nouveau = crees[-1]
    transaction.on_commit(lambda: _prevenir(trajet, nouveau))
    return nouveau


def annuler_pointage(pointage):
    if pointage.trajet.statut != Trajet.Statut.EN_COURS:
        raise ValidationError("Ce trajet est terminé : le pointage ne se corrige plus.")
    if pointage.type == MONTEE and Pointage.objects.filter(trajet=pointage.trajet, eleve=pointage.eleve, type=DESCENTE).exists():
        raise ValidationError("Annulez d'abord la descente.")
    pointage.delete()


def _prevenir_arret(trajet, arret, eleves, texte):
    n = 0
    for e in eleves:
        if notifier(Message.Type.TRANSPORT, e, texte, cle=f"approche:{trajet.pk}:{arret.pk}:{e.pk}"):
            n += 1
    return n


def prevenir_approche(trajet):
    """« Le car arrive dans N minutes » pour le prochain arrêt, une seule fois par famille et par trajet."""
    r = ReglagesTransport.actuels()
    if not r.prevenir_approche or trajet.statut != Trajet.Statut.EN_COURS:
        return 0
    f = Feuille(trajet)
    arret = f.prochain()
    if arret is None:
        return 0
    minutes = f.minutes(arret)
    if minutes is None or minutes > r.minutes_approche:
        return 0
    n = max(1, round(minutes))
    quoi = "arrive" if trajet.sens == MATIN else "dépose votre enfant"
    return _prevenir_arret(trajet, arret, f.restants(arret),
                           f"Le car ({trajet.ligne.nom}) {quoi} dans environ {n} minute{'s' if n > 1 else ''} à l'arrêt {arret.nom}.")


def position(trajet, latitude, longitude):
    try:
        latitude, longitude = float(latitude), float(longitude)
    except (TypeError, ValueError):
        raise ValidationError("Position illisible.")
    if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
        raise ValidationError("Position hors limites.")
    if trajet.statut != Trajet.Statut.EN_COURS:
        raise ValidationError("Ce trajet est terminé.")
    trajet.latitude, trajet.longitude, trajet.position_le = latitude, longitude, timezone.now()
    trajet.save(update_fields=["latitude", "longitude", "position_le"])
    return prevenir_approche(trajet)


def arret_desservi(trajet, arret):
    """Le car quitte l'arrêt. Si le suivant n'est pas géolocalisé, ses familles sont prévenues maintenant."""
    if trajet.statut != Trajet.Statut.EN_COURS:
        raise ValidationError("Ce trajet est terminé.")
    trajet.passages[str(arret.pk)] = timezone.now().isoformat()
    trajet.save(update_fields=["passages"])
    if not ReglagesTransport.actuels().prevenir_approche:
        return 0
    f = Feuille(trajet)
    suivant = f.prochain()
    if suivant is None or f.minutes(suivant) is not None:
        return 0  # rien à prévenir, ou la position GPS s'en chargera au bon moment
    return _prevenir_arret(trajet, suivant, f.restants(suivant),
                           f"Le car ({trajet.ligne.nom}) vient de quitter l'arrêt {arret.nom}. Prochain arrêt : {suivant.nom}.")


@transaction.atomic
def arrivee_ecole(trajet, par):
    """Le matin, tout le monde descend à l'école : une seule action au lieu de trente lectures de carte."""
    if trajet.sens != MATIN:
        raise ValidationError("Le soir, chaque descente se note à l'arrêt de l'élève.")
    if trajet.statut != Trajet.Statut.EN_COURS:
        raise ValidationError("Ce trajet est terminé.")
    maintenant = timezone.now()
    crees = [Pointage.objects.create(trajet=trajet, eleve=e, type=DESCENTE, le=maintenant, par=par, manuel=True)
             for e in Feuille(trajet).a_bord()]
    transaction.on_commit(lambda: [_prevenir(trajet, p) for p in crees])
    return len(crees)


@transaction.atomic
def terminer(trajet, par, *, car_verifie=False, forcer=False):
    trajet = Trajet.objects.select_for_update().get(pk=trajet.pk)
    if trajet.statut != Trajet.Statut.EN_COURS:
        raise ValidationError("Ce trajet est déjà terminé.")
    if not car_verifie:
        raise ValidationError("Avant de terminer, faites le tour du car jusqu'au fond et confirmez qu'il est vide.")
    a_bord = Feuille(trajet).a_bord()
    if a_bord and not forcer:
        raise EnfantsABord(a_bord)
    maintenant = timezone.now()
    for e in a_bord:
        Pointage.objects.create(trajet=trajet, eleve=e, type=DESCENTE, le=maintenant, par=par, manuel=True, force=True)
    trajet.statut, trajet.termine_le, trajet.car_verifie = Trajet.Statut.TERMINE, maintenant, True
    trajet.save(update_fields=["statut", "termine_le", "car_verifie"])
    return a_bord


def suivi(jour):
    from .models import Ligne

    trajets = {(t.ligne_id, t.sens): t for t in Trajet.objects.filter(date=jour).select_related("ligne")}
    lignes = []
    for ligne in Ligne.objects.filter(actif=True).select_related("chauffeur", "accompagnateur"):
        ligne_json = {"id": ligne.pk, "nom": ligne.nom, "vehicule": ligne.vehicule,
                      "chauffeur": ligne.chauffeur.nom_complet if ligne.chauffeur else "", "trajets": []}
        for sens in (MATIN, SOIR):
            t = trajets.get((ligne.pk, sens))
            if t is None:
                ligne_json["trajets"].append({"sens": sens, "statut": "non_demarre",
                                              "total": affectations(ligne, sens).count()})
                continue
            f = Feuille(t)
            pts = [p for ps in f.pointages.values() for p in ps.values()]
            ligne_json["trajets"].append({
                "id": t.pk, "sens": sens, "statut": t.statut, "demarre_le": t.demarre_le, "termine_le": t.termine_le,
                "total": len(f.attendus), "montes": sum(1 for p in pts if p.type == MONTEE),
                "descendus": sum(1 for p in pts if p.type == DESCENTE), "absents": sum(1 for p in pts if p.type == ABSENT),
                "a_bord": len(f.a_bord()), "forces": sum(1 for p in pts if p.force and p.type == DESCENTE),
                "hors_ligne": sum(1 for p in pts if p.hors_ligne and p.type == MONTEE),
                "position": ({"latitude": t.latitude, "longitude": t.longitude, "le": t.position_le}
                             if t.latitude is not None else None)})
        lignes.append(ligne_json)
    return lignes


def pour_famille(eleve):
    """Ce que le parent voit : la ligne et l'arrêt de son enfant, le car en route, les pointages récents."""
    aff = (Affectation.objects.filter(inscription__eleve=eleve, inscription__annee__active=True)
           .select_related("arret__ligne").first())
    if aff is None:
        return {"affectation": None}
    ligne, arret = aff.arret.ligne, aff.arret
    en_route = None
    t = Trajet.objects.filter(ligne=ligne, date=timezone.localdate(), statut=Trajet.Statut.EN_COURS).order_by("-demarre_le").first()
    if t and aff.sens in (Affectation.Sens.ALLER_RETOUR, t.sens):
        f = Feuille(t)
        prochain = f.prochain()
        minutes = f.minutes(arret) if not f.desservi(arret) else None
        fraiche = bool(t.position_le and timezone.now() - t.position_le <= POSITION_FRAICHE)
        en_route = {"sens": t.sens, "sens_libelle": t.get_sens_display(), "demarre_le": t.demarre_le,
                    "etat": f.etat(eleve), "arret_desservi": f.desservi(arret),
                    "prochain_arret": prochain.nom if prochain else "",
                    "minutes": None if minutes is None else max(1, round(minutes)),
                    "position": ({"latitude": t.latitude, "longitude": t.longitude, "le": t.position_le}
                                 if fraiche and t.latitude is not None else None)}
    recents = (Pointage.objects.filter(eleve=eleve).select_related("trajet", "arret").order_by("-le")[:12])
    return {
        "affectation": {"ligne": ligne.nom, "vehicule": ligne.vehicule, "telephone": ligne.telephone, "arret": arret.nom,
                        "sens": aff.sens, "sens_libelle": aff.get_sens_display(),
                        "heure_matin": arret.heure_matin, "heure_soir": arret.heure_soir},
        "en_route": en_route,
        "pointages": [{"id": p.pk, "le": p.le, "type": p.type, "type_libelle": p.get_type_display(), "sens": p.trajet.sens,
                       "arret": p.arret.nom if p.arret else "École"} for p in recents if not p.force],
    }
