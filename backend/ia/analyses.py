"""
Analyses sans IA générative (statistiques explicables, toujours disponibles) :
- alerte de décrochage : élèves dont les signaux (absences, chute des notes, moyenne basse) se cumulent ;
- prévision de trésorerie : encaissements attendus par mois selon le taux de recouvrement constaté.
"""
from collections import defaultdict
from datetime import timedelta

from django.db.models import Count, Q, Sum
from django.utils import timezone

from scolarite.models import AnneeScolaire, Inscription
from scolarite.perimetre import filtrer


def decrochage(user, seuil=40):
    from pedagogie.models import Absence, Note

    aujourd_hui = timezone.localdate()
    recent = aujourd_hui - timedelta(days=30)
    annee = AnneeScolaire.objects.filter(active=True).first()
    if not annee:
        return []
    inscriptions = filtrer(Inscription.objects.filter(annee=annee, statut=Inscription.Statut.ACTIVE), user)
    inscriptions = {i.pk: i for i in inscriptions.select_related("eleve", "classe")}
    if not inscriptions:
        return []
    absences = {r["inscription"]: r for r in Absence.objects.filter(inscription__in=inscriptions, date__gte=recent)
                .values("inscription").annotate(
                    nj=Count("id", filter=Q(type="absence", justifiee=False)),
                    retards=Count("id", filter=Q(type="retard")))}
    notes = defaultdict(lambda: {"avant": [], "recent": []})
    for n in (Note.objects.filter(inscription__in=inscriptions, absent=False, valeur__isnull=False,
                                  evaluation__periode__annee=annee, statut="validee")
              .values("inscription", "valeur", "evaluation__sur", "evaluation__date")):
        sur20 = float(n["valeur"]) / n["evaluation__sur"] * 20
        notes[n["inscription"]]["recent" if n["evaluation__date"] >= recent else "avant"].append(sur20)

    alertes = []
    for pk, insc in inscriptions.items():
        score, raisons = 0, []
        a = absences.get(pk, {})
        if a.get("nj", 0) >= 2:
            score += min(40, a["nj"] * 8)
            raisons.append(f"{a['nj']} absences non justifiées en 30 jours")
        if a.get("retards", 0) >= 4:
            score += 10
            raisons.append(f"{a['retards']} retards en 30 jours")
        n = notes.get(pk)
        if n and n["recent"]:
            moy_r = sum(n["recent"]) / len(n["recent"])
            if n["avant"]:
                moy_a = sum(n["avant"]) / len(n["avant"])
                if moy_a - moy_r >= 2:
                    score += min(35, int((moy_a - moy_r) * 8))
                    raisons.append(f"notes en baisse : {moy_a:.1f} → {moy_r:.1f} /20")
            if moy_r < 8:
                score += 25
                raisons.append(f"moyenne récente faible : {moy_r:.1f} /20")
        if score >= seuil:
            alertes.append({"inscription": pk, "eleve_id": insc.eleve_id, "eleve": f"{insc.eleve.prenom} {insc.eleve.nom}",
                            "classe": insc.classe.nom, "score": min(score, 100), "raisons": raisons,
                            "niveau": "eleve" if score >= 70 else "moyen"})
    return sorted(alertes, key=lambda x: -x["score"])


def tresorerie(mois=6):
    """Encaissements des 6 derniers mois et prévision des 6 prochains (reste dû × taux de recouvrement)."""
    from finances.models import Echeance, Paiement

    aujourd_hui = timezone.localdate()
    debut_mois = aujourd_hui.replace(day=1)

    def cle(d):
        return f"{d.year}-{d.month:02d}"

    def decaler(d, n):
        m = d.month - 1 + n
        return d.replace(year=d.year + m // 12, month=m % 12 + 1, day=1)

    passe = {}
    for i in range(mois, 0, -1):
        d = decaler(debut_mois, -i)
        passe[cle(d)] = 0
    for p in Paiement.objects.filter(annule=False, encaisse_le__date__gte=decaler(debut_mois, -mois)).values("montant", "encaisse_le"):
        k = cle(timezone.localtime(p["encaisse_le"]).date())
        if k in passe:
            passe[k] += p["montant"]

    echues = Echeance.objects.filter(date_limite__lt=aujourd_hui, inscription__statut=Inscription.Statut.ACTIVE).avec_soldes()
    t = echues.aggregate(m=Sum("montant"), p=Sum("paye"))
    taux = (t["p"] or 0) / t["m"] if t["m"] else 0.8
    taux = max(0.3, min(taux, 1.0))

    futur = {cle(decaler(debut_mois, i)): 0 for i in range(mois)}
    retard = 0
    for e in Echeance.objects.filter(inscription__statut=Inscription.Statut.ACTIVE).avec_soldes().filter(reste__gt=0):
        if e.date_limite < debut_mois:
            retard += e.reste
        elif cle(e.date_limite) in futur:
            futur[cle(e.date_limite)] += e.reste
    # Les retards se rattrapent progressivement : la moitié du recouvrable sur 3 mois
    recuperable = retard * taux * 0.5
    prevision = []
    for i, (k, du) in enumerate(futur.items()):
        attendu = du * taux + (recuperable / 3 if i < 3 else 0)
        prevision.append({"mois": k, "du": du, "prevu": int(round(attendu, -2))})
    return {"taux_recouvrement": round(taux, 3), "retard": retard,
            "historique": [{"mois": k, "encaisse": v} for k, v in passe.items()], "prevision": prevision}
