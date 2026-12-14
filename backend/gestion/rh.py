"""Personnel : heures dues d'après l'emploi du temps, absences, remplacements, état mensuel, bulletins."""
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from comptes.models import Role, Utilisateur

from . import paie
from .models import AbsencePersonnel, BulletinPaie, Depense, Employe, JourSansCours, ReglagesPaie

FONCTIONS = {Role.DIRECTEUR: "Direction", Role.SECRETAIRE: "Secrétariat", Role.COMPTABLE: "Comptabilité",
             Role.ENSEIGNANT: "Enseignant", Role.SURVEILLANT: "Surveillant"}
MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre"]


def libelle_mois(mois):
    return f"{MOIS[mois.month - 1]} {mois.year}"


def bornes(mois):
    fin = date(mois.year + 1, 1, 1) if mois.month == 12 else date(mois.year, mois.month + 1, 1)
    return mois, fin - timedelta(days=1)


def synchroniser():
    """Crée la fiche de chaque membre du personnel qui a un compte mais pas encore de fiche (idempotent)."""
    from pedagogie.models import ProfilEnseignant

    deja = set(Employe.objects.exclude(utilisateur=None).values_list("utilisateur", flat=True))
    statuts = dict(ProfilEnseignant.objects.values_list("utilisateur", "statut"))
    for u in Utilisateur.objects.filter(role__in=FONCTIONS, is_active=True).exclude(pk__in=deja):
        Employe.objects.create(
            utilisateur=u, prenom=u.prenom, nom=u.nom or u.email.split("@")[0], telephone=u.telephone,
            fonction=FONCTIONS[u.role],
            contrat=Employe.Contrat.VACATAIRE if statuts.get(u.pk) == "vacataire" else Employe.Contrat.CDI)


def _jours_ouvres(debut, fin):
    """Jours du mois où l'école fait cours (hors vacances, fériés déclarés et hors année scolaire)."""
    from scolarite.models import AnneeScolaire

    annee = AnneeScolaire.objects.filter(active=True).first()
    if annee is None:
        return []
    debut, fin = max(debut, annee.debut), min(fin, annee.fin)
    fermes = list(JourSansCours.objects.filter(debut__lte=fin, fin__gte=debut).values_list("debut", "fin"))
    jours, j = [], debut
    while j <= fin:
        if j.isoweekday() <= 6 and not any(a <= j <= b for a, b in fermes):
            jours.append(j)
        j += timedelta(days=1)
    return jours


def _grille(utilisateurs):
    """utilisateur → {jour de la semaine: heures de cours à l'emploi du temps}."""
    from pedagogie.models import Creneau

    grille = defaultdict(lambda: defaultdict(float))
    for u, jour, debut, fin in Creneau.objects.filter(cours__enseignant__in=utilisateurs, cours__classe__annee__active=True) \
            .values_list("cours__enseignant", "jour", "debut", "fin"):
        grille[u][jour] += (fin.hour * 60 + fin.minute - debut.hour * 60 - debut.minute) / 60
    return grille


def heures_du_jour(employe, jour):
    if not employe.utilisateur_id:
        return 0
    return _grille([employe.utilisateur_id])[employe.utilisateur_id].get(jour.isoweekday(), 0)


def etat(mois, jusqu_a=None):
    """
    État mensuel du personnel : heures prévues à l'emploi du temps, absences, remplacements, heures à payer.
    `jusqu_a` : on ne compte pas les jours à venir (par défaut aujourd'hui).
    """
    from pedagogie.models import AppelFait

    debut, fin = bornes(mois)
    limite = min(fin, jusqu_a or timezone.localdate())
    jours = _jours_ouvres(debut, fin)
    passes = [j for j in jours if j <= limite]
    employes = list(Employe.objects.filter(actif=True).select_related("utilisateur"))
    grille = _grille([e.utilisateur_id for e in employes if e.utilisateur_id])
    absences, remplacements = defaultdict(list), defaultdict(float)
    for a in AbsencePersonnel.objects.filter(date__gte=debut, date__lte=fin).select_related("remplacant"):
        absences[a.employe_id].append(a)
        if a.remplacant_id:
            remplacements[a.remplacant_id] += float(a.heures_remplacees)
    appels = defaultdict(set)
    for par, jour in AppelFait.objects.filter(date__gte=debut, date__lte=limite).values_list("par", "date"):
        appels[par].add(jour)

    lignes = []
    for e in employes:
        semaine = grille.get(e.utilisateur_id, {})
        prevues_mois = sum(semaine.get(j.isoweekday(), 0) for j in jours)
        prevues = sum(semaine.get(j.isoweekday(), 0) for j in passes)
        abs_ = absences[e.pk]
        h_abs = sum(float(a.heures) for a in abs_)
        h_injust = sum(float(a.heures) for a in abs_ if not a.justifiee)
        jours_absents = {a.date for a in abs_}
        # Pointage déduit de l'appel : jours de cours passés sans appel de sa part ni absence déclarée
        sans_appel = [j for j in passes if semaine.get(j.isoweekday()) and j not in jours_absents
                      and j not in appels.get(e.utilisateur_id, ())] if semaine else []
        lignes.append({
            "employe": e.pk, "nom": str(e), "fonction": e.fonction, "contrat": e.contrat, "contrat_libelle": e.get_contrat_display(),
            "a_l_heure": e.a_l_heure, "enseigne": bool(semaine),
            "heures_prevues_mois": round(prevues_mois, 1), "heures_prevues": round(prevues, 1),
            "heures_absence": round(h_abs, 1), "heures_absence_injustifiee": round(h_injust, 1),
            "heures_remplacement": round(remplacements[e.pk], 1),
            "heures_faites": round(max(0, prevues - h_abs) + remplacements[e.pk], 1),
            "jours_sans_appel": len(sans_appel), "dernier_sans_appel": max(sans_appel) if sans_appel else None,
            "alerte_cumul": e.alerte_cumul(), "taux_horaire": e.taux_horaire,
            "a_payer": int(round((max(0, prevues - h_abs) + remplacements[e.pk]) * e.taux_horaire)) if e.a_l_heure else None,
        })
    return {"mois": mois, "libelle": libelle_mois(mois), "jours_de_cours": len(jours), "jours_passes": len(passes), "employes": lignes}


def declarer_absence(par, donnees):
    employe = Employe.objects.filter(pk=donnees.get("employe"), actif=True).first()
    if employe is None:
        raise ValidationError("Personne inconnue.")
    try:
        jour = date.fromisoformat(str(donnees.get("date")))
    except ValueError:
        raise ValidationError("Date invalide.")
    if jour > timezone.localdate() + timedelta(days=60):
        raise ValidationError("Date trop lointaine.")
    try:
        heures = Decimal(str(donnees.get("heures") or 0))
    except ArithmeticError:
        raise ValidationError("Nombre d'heures invalide.")
    if heures <= 0:  # non précisé : toutes ses heures de cours du jour
        heures = Decimal(str(heures_du_jour(employe, jour)))
    if not 0 < heures <= 12:
        raise ValidationError("Indiquez le nombre d'heures non assurées (cette personne n'a pas de cours à l'emploi du temps ce jour-là).")
    remplacant = None
    if donnees.get("remplacant"):
        remplacant = Employe.objects.filter(pk=donnees["remplacant"], actif=True).exclude(pk=employe.pk).first()
        if remplacant is None:
            raise ValidationError("Remplaçant inconnu.")
    try:
        remplacees = Decimal(str(donnees.get("heures_remplacees") or (heures if remplacant else 0)))
    except ArithmeticError:
        raise ValidationError("Nombre d'heures invalide.")
    if remplacees < 0 or remplacees > heures or (remplacees and not remplacant):
        raise ValidationError("Les heures remplacées ne peuvent pas dépasser les heures d'absence.")
    a, _ = AbsencePersonnel.objects.update_or_create(employe=employe, date=jour, defaults={
        "heures": heures, "motif": (donnees.get("motif") or "").strip()[:120], "justifiee": bool(donnees.get("justifiee")),
        "remplacant": remplacant, "heures_remplacees": remplacees if remplacant else 0, "saisie_par": par})
    return a


# --------------------------------------------------------------------------- #
# Bulletins
# --------------------------------------------------------------------------- #
def _calcul(bulletin, ligne_etat, personnalise):
    e = bulletin.employe
    r = paie.calculer(
        e, heures=bulletin.heures, heures_prevues=ligne_etat["heures_prevues_mois"] if ligne_etat else 0,
        heures_absence=ligne_etat["heures_absence_injustifiee"] if ligne_etat else 0,
        primes=bulletin.primes, retenue=bulletin.retenue, personnalise=personnalise)
    bulletin.brut, bulletin.net, bulletin.charges_patronales = r["brut"], r["net"], r["charges_patronales"]
    bulletin.detail = {"lignes": r["lignes"], "alertes": r["alertes"]}


@transaction.atomic
def preparer(mois):
    """Crée ou recalcule les bulletins encore « à vérifier » du mois ; ne touche jamais un bulletin validé."""
    if mois > timezone.localdate().replace(day=1):
        raise ValidationError("On ne prépare pas la paie d'un mois qui n'a pas commencé.")
    debut, fin = bornes(mois)
    lignes = {l["employe"]: l for l in etat(mois, jusqu_a=fin)["employes"]}
    personnalise = ReglagesPaie.actuels().bareme
    existants = {b.employe_id: b for b in BulletinPaie.objects.filter(mois=mois).select_related("employe")}
    n = 0
    for e in Employe.objects.filter(actif=True):
        b = existants.get(e.pk)
        if b is None:
            if e.date_embauche and e.date_embauche > fin:
                continue
            b = BulletinPaie(employe=e, mois=mois)
        elif b.statut != BulletinPaie.Statut.BROUILLON:
            continue
        ligne = lignes.get(e.pk)
        # Payé à l'heure et rien à payer ce mois-ci : pas de bulletin vide
        if b.pk is None and e.a_l_heure and not (ligne and (ligne["enseigne"] or ligne["heures_remplacement"])):
            continue
        # Vacataire qui enseigne : ses heures viennent de l'emploi du temps ; sinon on garde la saisie manuelle
        if e.a_l_heure and ligne and (ligne["enseigne"] or ligne["heures_remplacement"]):
            b.heures = Decimal(str(ligne["heures_faites"]))
        _calcul(b, ligne, personnalise)
        b.save()
        n += 1
    return n


def modifier(bulletin, donnees):
    if bulletin.statut != BulletinPaie.Statut.BROUILLON:
        raise ValidationError("Ce bulletin est validé : il ne se modifie plus.")
    try:
        for champ in ("primes", "retenue"):
            if champ in donnees:
                v = int(donnees[champ] or 0)
                if not 0 <= v <= 50_000_000:
                    raise ValueError
                setattr(bulletin, champ, v)
        if "heures" in donnees:
            h = Decimal(str(donnees["heures"] or 0))
            if not 0 <= h <= 400:
                raise ValueError
            bulletin.heures = h
    except (ValueError, ArithmeticError):
        raise ValidationError("Montant ou nombre d'heures invalide.")
    if "note" in donnees:
        bulletin.note = (donnees["note"] or "").strip()[:200]
    ligne = next((l for l in etat(bulletin.mois, jusqu_a=bornes(bulletin.mois)[1])["employes"] if l["employe"] == bulletin.employe_id), None)
    _calcul(bulletin, ligne, ReglagesPaie.actuels().bareme)
    bulletin.save()
    return bulletin


def valider(bulletin, par):
    if bulletin.statut != BulletinPaie.Statut.BROUILLON:
        raise ValidationError("Ce bulletin est déjà validé.")
    if bulletin.net <= 0:
        raise ValidationError("Le net à payer est nul : complétez la fiche de la personne (salaire ou taux horaire, heures).")
    bulletin.statut, bulletin.valide_par, bulletin.valide_le = BulletinPaie.Statut.VALIDE, par, timezone.now()
    bulletin.save(update_fields=["statut", "valide_par", "valide_le"])
    return bulletin


@transaction.atomic
def payer(bulletin, par, moyen, reference=""):
    """Marque le bulletin payé et inscrit la sortie d'argent dans les dépenses (le promoteur la voit en trésorerie)."""
    bulletin = BulletinPaie.objects.select_for_update().select_related("employe").get(pk=bulletin.pk)
    if bulletin.statut != BulletinPaie.Statut.VALIDE:
        raise ValidationError("Seul un bulletin validé et non encore payé peut être réglé.")
    if moyen not in Depense.Moyen.values or moyen == Depense.Moyen.PETITE_CAISSE:
        raise ValidationError("Moyen de paiement inconnu.")
    reference = (reference or "").strip()[:80]
    if moyen in (Depense.Moyen.WAVE, Depense.Moyen.ORANGE_MONEY, Depense.Moyen.VIREMENT, Depense.Moyen.CHEQUE) and not reference:
        raise ValidationError("Indiquez la référence du versement (transaction, virement ou chèque).")
    bulletin.depense = Depense.objects.create(
        libelle=f"{'Vacations' if bulletin.employe.a_l_heure else 'Salaire'} {libelle_mois(bulletin.mois)} – {bulletin.employe}"[:160],
        categorie=Depense.Categorie.SALAIRES, montant=bulletin.net, moyen=moyen, reference=reference, saisie_par=par,
        statut=Depense.Statut.VALIDEE, decidee_par=bulletin.valide_par or par, decidee_le=timezone.now())
    bulletin.statut, bulletin.paye_le, bulletin.moyen, bulletin.reference = BulletinPaie.Statut.PAYE, timezone.now(), moyen, reference
    bulletin.save(update_fields=["statut", "paye_le", "moyen", "reference", "depense"])
    return bulletin
