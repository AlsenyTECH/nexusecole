"""
Tableau de bord du promoteur : la santé de l'établissement en une page, classe par classe.
Effectifs, recouvrement des frais, assiduité sur 30 jours et résultats de la période en cours.
"""
from collections import defaultdict
from datetime import timedelta

from django.db.models import Count, Q, Sum
from django.utils import timezone
from rest_framework.response import Response
from rest_framework.views import APIView

from clients.models import Module
from comptes.permissions import AbonnementValide, un_des

from .models import AnneeScolaire, Classe, Eleve, Inscription


def _demi_journees(debut, fin):
    """Demi-journées de classe : lundi-vendredi matin et après-midi, samedi matin."""
    n, j = 0, debut
    while j <= fin:
        n += 2 if j.weekday() < 5 else 1 if j.weekday() == 5 else 0
        j += timedelta(days=1)
    return n


class PilotageView(APIView):
    permission_classes = [AbonnementValide, un_des("pilotage.voir", "journal.voir")]

    def get(self, request):
        from pedagogie.models import Absence, Periode

        jour = timezone.localdate()
        annee = AnneeScolaire.objects.filter(active=True).first()
        if not annee:
            return Response({"annee": None})
        ins = Inscription.objects.filter(annee=annee, statut=Inscription.Statut.ACTIVE)
        precedente = AnneeScolaire.objects.filter(debut__lt=annee.debut).order_by("-debut").first()
        par_classe = {r["classe"]: r for r in ins.values("classe").annotate(
            effectif=Count("id"), filles=Count("id", filter=Q(eleve__sexe=Eleve.Sexe.F)))}

        # Assiduité : absences (non retards) des 30 derniers jours rapportées aux demi-journées de classe
        debut30 = jour - timedelta(days=29)
        demi = max(1, _demi_journees(debut30, jour))
        abs30 = dict(Absence.objects.filter(inscription__in=ins, date__gte=debut30, type="absence")
                     .values("inscription__classe").annotate(n=Count("id")).values_list("inscription__classe", "n"))

        # Résultats de la période en cours (moyenne de classe, part des élèves à la moyenne)
        periode = (Periode.objects.filter(annee=annee, debut__lte=jour, fin__gte=jour).first()
                   or Periode.objects.filter(annee=annee, debut__lte=jour).order_by("-debut").first())
        resultats = {}
        if periode and request.tenant.a_module(Module.NOTES):
            from pedagogie.services import resultats_classe
            for c in Classe.objects.filter(annee=annee, pk__in=par_classe.keys()):
                r = resultats_classe(c, periode)
                moys = [e["moyenne"] for e in r["eleves"] if e["moyenne"] is not None]
                if moys:
                    resultats[c.pk] = {"moyenne": round(sum(moys) / len(moys), 2), "bareme": r["bareme"],
                                       "reussite": round(sum(m >= r["bareme"] / 2 for m in moys) / len(moys), 3)}

        finances = None
        attendu_c, paye_c, echu_c = defaultdict(int), defaultdict(int), defaultdict(int)
        du_echu_c, paye_echu_c = defaultdict(int), defaultdict(int)
        if request.tenant.a_module(Module.FRAIS) and request.user.a_permission("frais.rapports"):
            from finances.models import Echeance, Paiement
            for e in Echeance.objects.filter(inscription__in=ins).avec_soldes().values("inscription__classe", "montant", "paye", "reste", "date_limite"):
                k = e["inscription__classe"]
                attendu_c[k] += e["montant"]
                paye_c[k] += e["paye"]
                if e["date_limite"] < jour:
                    du_echu_c[k] += e["montant"]
                    paye_echu_c[k] += min(e["paye"], e["montant"])
                    echu_c[k] += max(e["reste"], 0)
            mois = []
            for i in range(11, -1, -1):
                a, m = jour.year, jour.month - i
                while m <= 0:
                    a, m = a - 1, m + 12
                mois.append((a, m))
            enc = {(r["encaisse_le__year"], r["encaisse_le__month"]): r["t"] for r in Paiement.objects.filter(
                annule=False, encaisse_le__date__gte=jour.replace(day=1) - timedelta(days=370))
                .values("encaisse_le__year", "encaisse_le__month").annotate(t=Sum("montant"))}
            attendu, paye = sum(attendu_c.values()), sum(paye_c.values())
            du_echu = sum(du_echu_c.values())
            finances = {"attendu": attendu, "encaisse": paye, "impayes_echus": sum(echu_c.values()),
                        "recouvrement_echu": round(sum(paye_echu_c.values()) / du_echu, 3) if du_echu else None,
                        "recouvrement": round(paye / attendu, 3) if attendu else None,
                        "mois": [{"mois": f"{a}-{m:02d}", "encaisse": enc.get((a, m), 0)} for a, m in mois]}

        classes = []
        for c in Classe.objects.filter(annee=annee, pk__in=par_classe.keys()).order_by("niveau", "nom"):
            pc = par_classe[c.pk]
            ligne = {"id": c.pk, "nom": c.nom, "niveau": c.niveau, "effectif": pc["effectif"], "filles": pc["filles"],
                     "assiduite": round(1 - abs30.get(c.pk, 0) / (pc["effectif"] * demi), 3), **resultats.get(c.pk, {})}
            if finances is not None:
                # Part des échéances déjà dues qui est payée : un début d'année n'apparaît pas « en alerte »
                ligne |= {"recouvrement": round(paye_echu_c[c.pk] / du_echu_c[c.pk], 3) if du_echu_c[c.pk] else None,
                          "impayes_echus": echu_c[c.pk]}
            classes.append(ligne)

        effectif = sum(p["effectif"] for p in par_classe.values())
        total_abs = sum(abs30.values())
        return Response({
            "annee": str(annee), "periode": periode.nom if periode else None,
            "effectif": effectif, "filles": sum(p["filles"] for p in par_classe.values()),
            "effectif_precedent": Inscription.objects.filter(annee=precedente).count() if precedente else None,
            "assiduite": round(1 - total_abs / (effectif * demi), 3) if effectif else None,
            "reussite": (round(sum(r["reussite"] * par_classe[k]["effectif"] for k, r in resultats.items())
                               / sum(par_classe[k]["effectif"] for k in resultats), 3) if resultats else None),
            "finances": finances, "classes": classes,
        })
