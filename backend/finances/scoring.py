"""
Recouvrement : à qui parler d'abord, comment, et quand.

Pas de boîte noire : la note de risque (0 à 100) s'explique par quatre signaux, tirés du seul historique
de paiement de la famille dans l'école. Elle sert à ordonner le travail, jamais à sanctionner un élève.
"""
from collections import defaultdict

from django.utils import timezone

from scolarite.models import Inscription

from .calendrier import fenetre
from .models import Echeance, Imputation


def _habitudes(inscriptions):
    """Par inscription : (échéances soldées, dont soldées en retard, retard moyen en jours)."""
    derniere = {}  # échéance → date du paiement qui l'a soldée
    for echeance_id, le in (Imputation.objects.filter(paiement__annule=False, echeance__inscription__in=inscriptions)
                            .order_by("paiement__encaisse_le").values_list("echeance", "paiement__encaisse_le")):
        derniere[echeance_id] = timezone.localtime(le).date()
    bilan = defaultdict(lambda: [0, 0, 0])
    for e in Echeance.objects.filter(inscription__in=inscriptions).avec_soldes().filter(reste__lte=0):
        if e.pk not in derniere:
            continue
        b = bilan[e.inscription_id]
        b[0] += 1
        retard = (derniere[e.pk] - e.date_limite).days
        if retard > 7:
            b[1] += 1
            b[2] += retard
    return {i: (n, tard, round(jours / tard) if tard else 0) for i, (n, tard, jours) in bilan.items()}


def _relances(inscriptions):
    from messagerie.models import Message

    eleves = {i.eleve_id: i.pk for i in inscriptions}
    bilan = defaultdict(lambda: [0, None])
    for eleve, le in Message.objects.filter(type=Message.Type.RELANCE, eleve__in=eleves).order_by("cree_le") \
            .values_list("eleve", "cree_le"):
        b = bilan[eleves[eleve]]
        b[0] += 1
        b[1] = timezone.localtime(le).date()
    return bilan


def classement(classe=None):
    jour = timezone.localdate()
    echues = (Echeance.objects.filter(date_limite__lt=jour, inscription__statut=Inscription.Statut.ACTIVE)
              .avec_soldes().filter(reste__gt=0)
              .select_related("inscription__eleve", "inscription__classe")
              .prefetch_related("inscription__eleve__liens__responsable"))
    if classe:
        echues = echues.filter(inscription__classe=classe)
    dossiers = {}
    for e in echues:
        d = dossiers.setdefault(e.inscription_id, {"inscription": e.inscription, "montant": 0, "echeances": 0, "depuis": e.date_limite})
        d["montant"] += e.reste
        d["echeances"] += 1
        d["depuis"] = min(d["depuis"], e.date_limite)
    inscriptions = [d["inscription"] for d in dossiers.values()]
    habitudes, relances, moment = _habitudes(inscriptions), _relances(inscriptions), fenetre(jour)

    lignes = []
    for pk, d in dossiers.items():
        insc = d["inscription"]
        soldees, tard, retard_moyen = habitudes.get(pk, (0, 0, 0))
        nb_relances, derniere_relance = relances[pk]
        anciennete = (jour - d["depuis"]).days
        signaux = []
        # 1. Ancienneté du retard : jusqu'à 40 points (plafonné à 90 jours)
        score = min(40, round(40 * anciennete / 90))
        signaux.append(f"en retard depuis {anciennete} jour{'s' if anciennete > 1 else ''}")
        # 2. Nombre d'échéances empilées : jusqu'à 25 points
        score += min(25, 8 * (d["echeances"] - 1) + 1)
        if d["echeances"] > 1:
            signaux.append(f"{d['echeances']} échéances cumulées")
        # 3. Habitudes : une famille qui a toujours fini par payer rassure ; une famille qui n'a jamais rien soldé inquiète
        if soldees == 0:
            score += 20
            signaux.append("aucune échéance soldée cette année")
        elif tard / soldees >= 0.5:
            score += 8
            signaux.append(f"paie souvent en retard (≈ {retard_moyen} j) mais finit par régler")
        else:
            signaux.append("paie d'habitude à l'heure")
        # 4. Relances restées sans effet : jusqu'à 15 points
        if nb_relances:
            score += min(15, 5 * nb_relances)
            signaux.append(f"{nb_relances} relance{'s' if nb_relances > 1 else ''} sans effet")
        score = min(100, score)

        if score >= 70:
            niveau, action = "eleve", "Convoquer les parents et proposer un échéancier écrit"
        elif score >= 40:
            niveau, action = "moyen", "Appeler le parent, puis confirmer par message"
        else:
            niveau, action = "faible", "Un rappel courtois par WhatsApp suffit"
        deja_aujourdhui = derniere_relance == jour
        recente = derniere_relance is not None and (jour - derniere_relance).days < 7
        lignes.append({
            "inscription": pk, "eleve_id": insc.eleve_id, "eleve": str(insc.eleve), "classe": insc.classe.nom,
            "telephone_parent": insc.eleve.telephone_contact, "montant": d["montant"], "echeances": d["echeances"],
            "depuis": d["depuis"], "score": score, "niveau": niveau, "signaux": signaux, "action": action,
            "relances": nb_relances, "derniere_relance": derniere_relance,
            # On relance aujourd'hui si le moment est bon et que la famille n'a pas déjà été sollicitée cette semaine ;
            # les dossiers à risque élevé ne s'attendent pas : ils se traitent de vive voix.
            "relancer_maintenant": (moment["favorable"] or niveau == "eleve") and not recente and not deja_aujourdhui,
        })
    lignes.sort(key=lambda l: (-l["score"], -l["montant"]))
    return {
        "total": sum(l["montant"] for l in lignes), "eleves": lignes, "moment": moment,
        "repartition": {n: {"nombre": sum(1 for l in lignes if l["niveau"] == n),
                            "montant": sum(l["montant"] for l in lignes if l["niveau"] == n)} for n in ("eleve", "moyen", "faible")},
        "a_relancer": [l["inscription"] for l in lignes if l["relancer_maintenant"]],
    }
