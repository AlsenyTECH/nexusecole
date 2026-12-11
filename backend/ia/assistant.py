"""
Assistant du directeur : répond à une question sur l'école à partir d'un tableau de bord chiffré,
agrégé et anonyme (aucun nom d'élève, de parent ni de téléphone n'est envoyé).
"""
import json
from collections import defaultdict

from django.db.models import Count, Q, Sum
from django.utils import timezone

from scolarite.models import AnneeScolaire, Classe, Inscription

from . import analyses, claude


def instantane(user):
    from finances.models import Echeance
    from pedagogie.models import Absence, Evaluation, Note

    aujourd_hui = timezone.localdate()
    annee = AnneeScolaire.objects.filter(active=True).first()
    if not annee:
        return {"annee": None}
    actives = Inscription.objects.filter(annee=annee, statut=Inscription.Statut.ACTIVE)
    classes = {}
    for c in Classe.objects.filter(annee=annee).annotate(
            effectif=Count("inscriptions", filter=Q(inscriptions__statut="active")),
            filles=Count("inscriptions", filter=Q(inscriptions__statut="active", inscriptions__eleve__sexe="F"))):
        classes[c.pk] = {"classe": c.nom, "niveau": c.niveau, "effectif": c.effectif, "filles": c.filles}

    sommes = defaultdict(lambda: [0.0, 0])
    par_matiere = defaultdict(lambda: [0.0, 0])
    for n in Note.objects.filter(inscription__in=actives, absent=False, valeur__isnull=False, statut="validee").values(
            "valeur", "evaluation__sur", "inscription__classe", "evaluation__cours__matiere__nom"):
        v = float(n["valeur"]) / n["evaluation__sur"] * 20
        s = sommes[n["inscription__classe"]]
        s[0] += v
        s[1] += 1
        m = par_matiere[n["evaluation__cours__matiere__nom"]]
        m[0] += v
        m[1] += 1
    for pk, (t, k) in sommes.items():
        if pk in classes:
            classes[pk]["moyenne_des_notes_sur_20"] = round(t / k, 2)

    debut_mois = aujourd_hui - timezone.timedelta(days=30)
    for r in Absence.objects.filter(inscription__in=actives, date__gte=debut_mois).values("inscription__classe").annotate(
            n=Count("id", filter=Q(type="absence")), nj=Count("id", filter=Q(type="absence", justifiee=False))):
        if r["inscription__classe"] in classes:
            classes[r["inscription__classe"]].update(absences_30j=r["n"], non_justifiees_30j=r["nj"])

    impayes = defaultdict(int)
    for e in Echeance.objects.filter(inscription__in=actives, date_limite__lt=aujourd_hui).avec_soldes().filter(reste__gt=0).values(
            "inscription__classe", "reste"):
        impayes[e["inscription__classe"]] += e["reste"]
    for pk, v in impayes.items():
        if pk in classes:
            classes[pk]["impayes_echus_fcfa"] = v

    alertes = analyses.decrochage(user)
    return {
        "date_du_jour": str(aujourd_hui), "annee": str(annee), "effectif_total": actives.count(),
        "classes": list(classes.values()),
        "moyennes_par_matiere_sur_20": {k: round(t / n, 2) for k, (t, n) in par_matiere.items() if n},
        "eleves_en_risque_de_decrochage": {"nombre": len(alertes),
                                          "par_classe": dict(_par_classe(alertes))},
        "tresorerie": analyses.tresorerie(),
        "evaluations_a_venir_14j": Evaluation.objects.filter(date__gte=aujourd_hui, date__lte=aujourd_hui + timezone.timedelta(days=14)).count(),
        "total_echeances_annee_fcfa": Echeance.objects.filter(inscription__in=actives).aggregate(t=Sum("montant"))["t"] or 0,
    }


def _par_classe(alertes):
    c = defaultdict(int)
    for a in alertes:
        c[a["classe"]] += 1
    return c


SYSTEME = (
    "Tu es l'assistant du directeur d'un établissement scolaire (Afrique de l'Ouest francophone, montants en FCFA). "
    "Tu réponds à sa question en français, de façon brève et concrète (5 à 8 lignes au plus), uniquement à partir "
    "des données chiffrées fournies. Si les données ne permettent pas de répondre, dis-le et indique quelle page de "
    "l'application consulter (Impayés, Résultats, Appel, Calendrier des évaluations, Recettes). Termine par au plus "
    "3 actions recommandées, courtes et réalistes."
)
SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["reponse", "actions"],
    "properties": {"reponse": {"type": "string"}, "actions": {"type": "array", "items": {"type": "string"}}},
}


def repondre(question, user):
    question = (question or "").strip()[:500]
    if len(question) < 4:
        raise claude.IAIndisponible("Posez une question un peu plus précise.")
    donnees = instantane(user)
    contenu = f"Données de l'école :\n{json.dumps(donnees, ensure_ascii=False, default=str)}\n\nQuestion du directeur : {question}"
    return claude.generer_json("assistant", systeme=SYSTEME, contenu=contenu, schema=SCHEMA, effort="medium", utilisateur=user)
