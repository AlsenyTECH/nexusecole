"""
Planification des évaluations.

1. Règles de conflit d'une évaluation (par classe) :
   - bloquant : chevauchement horaire avec une autre évaluation de la classe, plus de `max_evaluations_jour`
     évaluations le même jour, date hors de la période, dimanche ;
   - alerte : plus de `max_devoirs_semaine` devoirs dans la semaine, devoir annoncé moins de `delai_annonce_jours`
     jours à l'avance, devoir le jour d'une composition, horaire hors des cours de la matière.
2. Suggestions : prochaines séances de la matière dans l'emploi du temps, sans conflit bloquant.
3. Planificateur des compositions (CP-SAT) : place chaque épreuve (une par matière et par classe, ou commune à tout
   un niveau) sur un jour et une plage horaire, en respectant :
   - une épreuve au plus par classe et par plage, `max_par_jour` épreuves au plus par classe et par jour ;
   - la durée de l'épreuve tient dans la plage ;
   - pas de chevauchement avec une évaluation déjà prévue ;
   - `simultanees_max` classes au plus en composition en même temps (surveillants, salles) ;
   et en privilégiant : les matières lourdes le matin, pas deux matières lourdes le même jour pour une classe,
   une charge répartie sur les jours.
"""
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta

from django.db import transaction
from django.utils import timezone

from .models import Cours, Creneau, Evaluation, Parametres, Periode


def _t(v):
    if v in (None, ""):
        return None
    if isinstance(v, time):
        return v
    return datetime.strptime(str(v)[:5], "%H:%M").time()


def _chevauche(a1, a2, b1, b2):
    """Deux plages horaires se chevauchent ; une évaluation sans horaire occupe toute la journée."""
    if not (a1 and a2 and b1 and b2):
        return True
    return a1 < b2 and b1 < a2


def _hm(t):
    return t.strftime("%H:%M") if t else ""


# --------------------------------------------------------------------------- #
# Règles de conflit
# --------------------------------------------------------------------------- #
def verifier(cours, jour, debut=None, fin=None, type_=Evaluation.Type.DEVOIR, periode=None, exclure=None, aujourd_hui=None):
    """Renvoie {"bloquants": [...], "alertes": [...]} pour une évaluation proposée."""
    p = Parametres.actuels()
    debut, fin = _t(debut), _t(fin)
    aujourd_hui = aujourd_hui or timezone.localdate()
    bloquants, alertes = [], []
    # Une évaluation déjà passée (notes saisies après coup) n'est plus « planifiée » : règles de calendrier en alerte
    calendrier = bloquants if jour > aujourd_hui else alertes
    classe = cours.classe

    if jour.weekday() == 6:
        calendrier.append("Le dimanche n'est pas un jour de classe.")
    if est_ferie(jour):
        calendrier.append("C'est un jour férié.")
    if debut and fin and fin <= debut:
        bloquants.append("L'heure de fin doit être après l'heure de début.")
    if periode and not (periode.debut <= jour <= periode.fin):
        bloquants.append(f"La date est hors du {periode.nom} ({periode.debut:%d/%m} – {periode.fin:%d/%m}).")

    autres = Evaluation.objects.filter(cours__classe=classe).select_related("cours__matiere")
    if exclure:
        autres = autres.exclude(pk=exclure)
    du_jour = [e for e in autres if e.date == jour]
    for e in du_jour:
        if _chevauche(debut, fin, e.heure_debut, e.heure_fin):
            horaire = f" ({_hm(e.heure_debut)}–{_hm(e.heure_fin)})" if e.heure_debut else ""
            calendrier.append(f"Chevauche « {e.titre} » en {e.cours.matiere.nom}{horaire}.")
    if len(du_jour) + 1 > p.max_evaluations_jour:
        calendrier.append(f"{classe.nom} a déjà {len(du_jour)} évaluation(s) ce jour-là "
                         f"(maximum {p.max_evaluations_jour} par jour).")

    if type_ == Evaluation.Type.DEVOIR:
        lundi = jour - timedelta(days=jour.weekday())
        semaine = [e for e in autres if lundi <= e.date < lundi + timedelta(days=7) and e.type == Evaluation.Type.DEVOIR]
        if len(semaine) + 1 > p.max_devoirs_semaine:
            alertes.append(f"{len(semaine) + 1} devoirs cette semaine pour {classe.nom} (repère : {p.max_devoirs_semaine} au plus).")
        if (jour - aujourd_hui).days < p.delai_annonce_jours and jour >= aujourd_hui:
            alertes.append(f"Devoir annoncé moins de {p.delai_annonce_jours} jours à l'avance.")
        if any(e.type == Evaluation.Type.COMPOSITION for e in du_jour):
            alertes.append("Une composition a lieu le même jour.")
        if debut and fin:
            seances = Creneau.objects.filter(cours=cours, jour=jour.isoweekday())
            if seances.exists() and not any(s.debut <= debut and fin <= s.fin for s in seances):
                alertes.append(f"L'horaire ne correspond pas à une séance de {cours.matiere.nom} ce jour-là.")
            elif not seances.exists() and Creneau.objects.filter(cours__classe=classe).exists():
                alertes.append(f"Pas de cours de {cours.matiere.nom} ce jour-là dans l'emploi du temps.")
    return {"bloquants": bloquants, "alertes": alertes}


def suggestions(cours, a_partir=None, semaines=5, nombre=6):
    """Prochaines séances de la matière (emploi du temps) où un devoir peut être placé sans conflit bloquant."""
    a_partir = a_partir or timezone.localdate()
    p = Parametres.actuels()
    a_partir = max(a_partir, timezone.localdate() + timedelta(days=p.delai_annonce_jours))
    seances = list(Creneau.objects.filter(cours=cours).order_by("jour", "debut"))
    periodes = list(Periode.objects.filter(annee=cours.classe.annee))
    res = []
    for d in range(semaines * 7):
        jour = a_partir + timedelta(days=d)
        for s in seances:
            if s.jour != jour.isoweekday():
                continue
            periode = next((x for x in periodes if x.debut <= jour <= x.fin), None)
            v = verifier(cours, jour, s.debut, s.fin, periode=periode)
            if not v["bloquants"]:
                res.append({"date": jour, "heure_debut": _hm(s.debut), "heure_fin": _hm(s.fin), "salle": s.salle,
                            "periode": periode.pk if periode else None, "alertes": v["alertes"]})
            if len(res) >= nombre:
                return res
    return res


# --------------------------------------------------------------------------- #
# Planificateur des compositions
# --------------------------------------------------------------------------- #
@dataclass
class Epreuve:
    matiere: str
    matiere_id: int
    niveau: str
    cours: list  # [(cours_id, classe_id, classe_nom)]
    duree: int   # minutes
    lourde: bool

    @property
    def classes(self):
        return [c[1] for c in self.cours]


@dataclass
class Demande:
    periode: Periode
    classes: list
    debut: date
    fin: date
    plages: list  # [(time, time)]
    max_par_jour: int = 2
    communes: bool = True
    samedi: bool = False
    simultanees_max: int | None = None
    durees: dict = field(default_factory=dict)  # matiere_id → minutes
    jours_exclus: list = field(default_factory=list)


def _minutes(a, b):
    return (b.hour * 60 + b.minute) - (a.hour * 60 + a.minute)


def duree_par_defaut(cours):
    """2 h ; 3 h pour les matières à fort coefficient (≥ 4) ; 1 h pour l'EPS."""
    nom = cours.matiere.nom.lower()
    if ("physique" in nom and "éducation" in nom) or nom.startswith("eps"):
        return 60
    return 180 if cours.coefficient >= 4 else 120


def _est_lourde(c, coef_max):
    """Matière lourde : marquée comme telle, ou parmi les plus forts coefficients de sa classe (≥ 75 % du maximum)."""
    if c.lourde is not None:
        return c.lourde and float(c.coefficient) >= 0.5 * float(coef_max[c.classe_id])
    return float(c.coefficient) >= max(3.0, 0.75 * float(coef_max[c.classe_id]))


def epreuves(demande):
    cours = (Cours.objects.filter(classe__in=demande.classes).select_related("classe", "matiere")
             .order_by("classe__niveau", "matiere__nom", "classe__nom"))
    groupes = defaultdict(list)
    coef_max = defaultdict(int)
    for c in cours:
        coef_max[c.classe_id] = max(coef_max[c.classe_id], c.coefficient)
    for c in cours:
        cle = (c.classe.niveau or c.classe.nom, c.matiere_id) if demande.communes else (c.classe_id, c.matiere_id)
        groupes[cle].append(c)
    res = []
    for liste in groupes.values():
        c0 = liste[0]
        duree = int(demande.durees.get(str(c0.matiere_id)) or demande.durees.get(c0.matiere_id) or
                    max(duree_par_defaut(c) for c in liste))
        lourde = any(_est_lourde(c, coef_max) for c in liste)
        res.append(Epreuve(c0.matiere.nom, c0.matiere_id, c0.classe.niveau or c0.classe.nom,
                           [(c.pk, c.classe_id, c.classe.nom) for c in liste], duree, lourde))
    return res


# Jours fériés à date fixe (Sénégal et voisins) ; les fêtes religieuses mobiles s'ajoutent via « jours_exclus »
FERIES_FIXES = {(1, 1), (4, 4), (5, 1), (8, 15), (11, 1), (12, 25)}


def est_ferie(j):
    return (j.month, j.day) in FERIES_FIXES


def jours_ouvres(demande):
    exclus = {_d(x) for x in demande.jours_exclus}
    jours, j = [], demande.debut
    while j <= demande.fin:
        if j.weekday() < 5 or (j.weekday() == 5 and demande.samedi):
            if j not in exclus and not est_ferie(j) and demande.periode.debut <= j <= demande.periode.fin:
                jours.append(j)
        j += timedelta(days=1)
    return jours


def _d(v):
    return v if isinstance(v, date) else date.fromisoformat(str(v))


def planifier(demande, limite=15.0):
    """Renvoie {"ok", "epreuves": [...], "diagnostic": [...], "par_classe": {...}}."""
    from ortools.sat.python import cp_model

    eps = epreuves(demande)
    jours = jours_ouvres(demande)
    plages = demande.plages
    diag = []
    if not eps:
        return {"ok": False, "epreuves": [], "diagnostic": ["Aucune matière à composer pour ces classes."]}
    if not jours:
        return {"ok": False, "epreuves": [], "diagnostic": ["Aucun jour de composition dans l'intervalle et la période."]}

    # Créneaux déjà pris par d'autres évaluations
    occupe = set()
    for e in (Evaluation.objects.filter(cours__classe__in=demande.classes, date__in=jours)
              .exclude(type=Evaluation.Type.COMPOSITION, notes__isnull=True)):
        for p, (a, b) in enumerate(plages):
            if _chevauche(a, b, e.heure_debut, e.heure_fin):
                occupe.add((e.cours.classe_id, e.date, p))

    par_classe = defaultdict(list)
    for i, e in enumerate(eps):
        for c in e.classes:
            par_classe[c].append(i)
    capacite = len(jours) * min(len(plages), demande.max_par_jour)
    noms = {c[1]: c[2] for e in eps for c in e.cours}
    for c, liste in par_classe.items():
        if len(liste) > capacite:
            diag.append(f"{noms[c]} : {len(liste)} épreuves pour {capacite} places "
                        f"({len(jours)} jours × {min(len(plages), demande.max_par_jour)} par jour). Allongez la période ou "
                        f"augmentez le nombre d'épreuves par jour.")
    for e in eps:
        if not any(_minutes(a, b) >= e.duree for a, b in plages):
            diag.append(f"{e.matiere} ({e.niveau}) dure {e.duree // 60} h {e.duree % 60:02d} : aucune plage n'est assez longue.")
    if diag:
        return {"ok": False, "epreuves": [], "diagnostic": diag}

    m = cp_model.CpModel()
    x = {}
    for i, e in enumerate(eps):
        for j, jour in enumerate(jours):
            for p, (a, b) in enumerate(plages):
                if _minutes(a, b) < e.duree:
                    continue
                if any((c, jour, p) in occupe for c in e.classes):
                    continue
                x[i, j, p] = m.NewBoolVar(f"x{i}_{j}_{p}")
        m.AddExactlyOne([v for (i2, _, _), v in x.items() if i2 == i])

    penalites = []
    for c, liste in par_classe.items():
        for j in range(len(jours)):
            du_jour = [x[i, j, p] for i in liste for p in range(len(plages)) if (i, j, p) in x]
            if not du_jour:
                continue
            for p in range(len(plages)):
                vs = [x[i, j, p] for i in liste if (i, j, p) in x]
                if len(vs) > 1:
                    m.AddAtMostOne(vs)
            m.Add(sum(du_jour) <= demande.max_par_jour)
            # Charge répartie : pénalise la 2e épreuve du jour
            deux = m.NewBoolVar("")
            m.Add(sum(du_jour) <= 1 + len(du_jour) * deux)
            penalites.append(3 * deux)
            # Deux matières lourdes le même jour
            lourdes = [x[i, j, p] for i in liste if eps[i].lourde for p in range(len(plages)) if (i, j, p) in x]
            if len(lourdes) > 1:
                double = m.NewBoolVar("")
                m.Add(sum(lourdes) <= 1 + len(lourdes) * double)
                penalites.append(10 * double)
    # Matières lourdes l'après-midi
    for (i, j, p), v in x.items():
        if eps[i].lourde and plages[p][0] >= time(12, 0):
            penalites.append(4 * v)
    if demande.simultanees_max:
        for j in range(len(jours)):
            for p in range(len(plages)):
                termes = [len(eps[i].classes) * v for (i, j2, p2), v in x.items() if j2 == j and p2 == p]
                if termes:
                    m.Add(sum(termes) <= demande.simultanees_max)
    m.Minimize(sum(penalites) if penalites else 0)

    solveur = cp_model.CpSolver()
    solveur.parameters.max_time_in_seconds = limite
    solveur.parameters.num_workers = 4
    statut = solveur.Solve(m)
    if statut not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return {"ok": False, "epreuves": [], "diagnostic": [
            "Aucun calendrier ne respecte toutes les règles : ajoutez des jours ou des plages, augmentez le nombre "
            "d'épreuves par jour ou la limite de classes simultanées."]}

    res = []
    for (i, j, p), v in x.items():
        if solveur.Value(v):
            e, (a, b) = eps[i], plages[p]
            fin = (datetime.combine(jours[j], a) + timedelta(minutes=e.duree)).time()
            res.append({"date": jours[j].isoformat(), "heure_debut": _hm(a), "heure_fin": _hm(fin), "matiere": e.matiere,
                        "matiere_id": e.matiere_id, "niveau": e.niveau, "lourde": e.lourde, "duree": e.duree,
                        "cours": [{"id": c[0], "classe": c[1], "classe_nom": c[2]} for c in e.cours]})
    res.sort(key=lambda r: (r["date"], r["heure_debut"], r["niveau"], r["matiere"]))
    return {"ok": True, "optimal": statut == cp_model.OPTIMAL, "score": int(solveur.ObjectiveValue()), "epreuves": res,
            "jours": [j.isoformat() for j in jours], "plages": [[_hm(a), _hm(b)] for a, b in plages], "diagnostic": []}


@transaction.atomic
def appliquer(periode, epreuves_planifiees, auteur, titre=None):
    """Crée les compositions ; remplace les compositions de la période encore sans notes pour ces cours."""
    ids = [c["id"] for e in epreuves_planifiees for c in e["cours"]]
    Evaluation.objects.filter(periode=periode, cours_id__in=ids, type=Evaluation.Type.COMPOSITION, notes__isnull=True).delete()
    titre = titre or f"Composition du {periode.nom}"
    cours = {c.pk: c for c in Cours.objects.filter(pk__in=ids).select_related("classe")}
    crees = []
    for e in epreuves_planifiees:
        for c in e["cours"]:
            co = cours.get(c["id"])
            if not co:
                continue
            crees.append(Evaluation(cours=co, periode=periode, type=Evaluation.Type.COMPOSITION, titre=titre,
                                    date=_d(e["date"]), heure_debut=_t(e["heure_debut"]), heure_fin=_t(e["heure_fin"]),
                                    salle=e.get("salle", ""), sur=20, creee_par=auteur))
    Evaluation.objects.bulk_create(crees)
    return len(crees)
