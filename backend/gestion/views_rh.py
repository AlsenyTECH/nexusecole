"""API du personnel (pointage, absences, remplacements) et de la paie."""
from datetime import date
from decimal import Decimal

from django.db.models import Sum
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from comptes.permissions import AbonnementValide, permission
from comptes.securite import journaliser

from . import paie, rh
from .models import AbsencePersonnel, BulletinPaie, Depense, Employe, JourSansCours, ReglagesPaie
from .views import metier, un_des

POINTER = un_des("personnel.pointer", "paie.gerer")
CHAMPS_FICHE = ("prenom", "nom", "fonction", "telephone", "contrat", "date_embauche", "actif", "cadre", "numero_social",
                "moyen_paiement", "numero_paiement", "cumul_requis", "cumul_reference", "cumul_expire")
CHAMPS_ARGENT = ("salaire_base", "taux_horaire", "indemnite_transport")


def mois_demande(request, source=None):
    brut = (source or request.query_params).get("mois") or timezone.localdate().strftime("%Y-%m")
    try:
        return date.fromisoformat(f"{brut}-01")
    except ValueError:
        raise ValidationError({"detail": "Mois invalide (AAAA-MM)."})


def employe_json(e, avec_argent):
    d = {"id": e.pk, "prenom": e.prenom, "nom": e.nom, "nom_complet": str(e), "fonction": e.fonction, "contrat": e.contrat,
         "contrat_libelle": e.get_contrat_display(), "a_l_heure": e.a_l_heure, "actif": e.actif, "telephone": e.telephone,
         "date_embauche": e.date_embauche, "a_un_compte": bool(e.utilisateur_id), "cumul_requis": e.cumul_requis,
         "cumul_reference": e.cumul_reference, "cumul_expire": e.cumul_expire, "alerte_cumul": e.alerte_cumul()}
    if avec_argent:
        d.update(salaire_base=e.salaire_base, taux_horaire=e.taux_horaire, indemnite_transport=e.indemnite_transport,
                 parts=float(e.parts), cadre=e.cadre, numero_social=e.numero_social, moyen_paiement=e.moyen_paiement,
                 numero_paiement=e.numero_paiement)
    return d


def _appliquer(e, donnees):
    for c in CHAMPS_FICHE:
        if c in donnees:
            v = donnees[c]
            if c in ("date_embauche", "cumul_expire"):
                try:
                    v = date.fromisoformat(v) if v else None
                except (TypeError, ValueError):
                    raise ValidationError({"detail": "Date invalide."})
            elif c in ("actif", "cadre", "cumul_requis"):
                v = bool(v)
            else:
                v = str(v or "").strip()
            setattr(e, c, v)
    try:
        for c in CHAMPS_ARGENT:
            if c in donnees:
                v = int(donnees[c] or 0)
                if not 0 <= v <= 50_000_000:
                    raise ValueError
                setattr(e, c, v)
        if "parts" in donnees:
            e.parts = Decimal(str(donnees["parts"] or 1))
    except (ValueError, ArithmeticError):
        raise ValidationError({"detail": "Montant invalide."})
    if str(Decimal(str(e.parts)).normalize()) not in paie.BAREME["reduction_parts"]:
        raise ValidationError({"detail": "Les parts fiscales vont de 1 à 5, par demi-part."})
    if e.contrat not in Employe.Contrat.values or e.moyen_paiement not in Depense.Moyen.values:
        raise ValidationError({"detail": "Contrat ou moyen de paiement inconnu."})
    if not e.nom:
        raise ValidationError({"detail": "Le nom est obligatoire."})
    e.save()
    return e


class EmployesView(APIView):
    def get_permissions(self):
        return [AbonnementValide(), (POINTER if self.request.method == "GET" else permission("paie.gerer"))()]

    def get(self, request):
        rh.synchroniser()
        argent = request.user.a_permission("paie.gerer")
        qs = Employe.objects.all() if request.query_params.get("tous") else Employe.objects.filter(actif=True)
        return Response({
            "employes": [employe_json(e, argent) for e in qs],
            "contrats": [{"code": v, "libelle": l} for v, l in Employe.Contrat.choices],
            "moyens": [{"code": v, "libelle": l} for v, l in Depense.Moyen.choices if v != "petite_caisse"],
        })

    def post(self, request):
        e = _appliquer(Employe(), request.data)
        journaliser(request, "personnel.fiche_creee", objet=e)
        return Response(employe_json(e, True), status=201)


class EmployeView(APIView):
    permission_classes = [AbonnementValide, permission("paie.gerer")]

    def patch(self, request, pk):
        e = _appliquer(get_object_or_404(Employe, pk=pk), request.data)
        journaliser(request, "personnel.fiche_modifiee", objet=e, champs=sorted(set(request.data) & set(CHAMPS_FICHE + CHAMPS_ARGENT)))
        return Response(employe_json(e, True))


def absence_json(a):
    return {"id": a.pk, "employe": a.employe_id, "nom": str(a.employe), "date": a.date, "heures": float(a.heures), "motif": a.motif,
            "justifiee": a.justifiee, "remplacant": a.remplacant_id, "remplacant_nom": str(a.remplacant) if a.remplacant_id else "",
            "heures_remplacees": float(a.heures_remplacees)}


class AbsencesPersonnelView(APIView):
    permission_classes = [AbonnementValide, POINTER]

    def get(self, request):
        debut, fin = rh.bornes(mois_demande(request))
        return Response([absence_json(a) for a in AbsencePersonnel.objects.filter(date__gte=debut, date__lte=fin)
                         .select_related("employe", "remplacant")])

    def post(self, request):
        a = metier(lambda: rh.declarer_absence(request.user, request.data))
        journaliser(request, "personnel.absence", objet=a, date=str(a.date), heures=float(a.heures))
        return Response(absence_json(a), status=201)

    def delete(self, request, pk):
        a = get_object_or_404(AbsencePersonnel, pk=pk)
        if BulletinPaie.objects.filter(mois=a.date.replace(day=1)).exclude(statut=BulletinPaie.Statut.BROUILLON) \
                .filter(employe__in=[a.employe_id, a.remplacant_id]).exists():
            raise ValidationError({"detail": "La paie de ce mois est déjà validée pour cette personne."})
        journaliser(request, "personnel.absence_retiree", objet=a, date=str(a.date))
        a.delete()
        return Response(status=204)


class EtatPersonnelView(APIView):
    """État mensuel : heures prévues, absences, remplacements, heures faites. Les montants ne sortent qu'avec « paie.gerer »."""

    permission_classes = [AbonnementValide, POINTER]

    def get(self, request):
        rh.synchroniser()
        donnees = rh.etat(mois_demande(request))
        if not request.user.a_permission("paie.gerer"):
            for l in donnees["employes"]:
                l["taux_horaire"] = l["a_payer"] = None
        donnees["jours_sans_cours"] = [{"id": j.pk, "debut": j.debut, "fin": j.fin, "libelle": j.libelle}
                                       for j in JourSansCours.objects.filter(fin__gte=timezone.localdate().replace(month=1, day=1))]
        return Response(donnees)


class JoursSansCoursView(APIView):
    permission_classes = [AbonnementValide, POINTER]

    def post(self, request):
        try:
            debut = date.fromisoformat(str(request.data.get("debut")))
            fin = date.fromisoformat(str(request.data.get("fin") or request.data.get("debut")))
        except ValueError:
            raise ValidationError({"detail": "Dates invalides."})
        libelle = (request.data.get("libelle") or "").strip()[:80]
        if fin < debut or (fin - debut).days > 120 or not libelle:
            raise ValidationError({"detail": "Indiquez un libellé et une période cohérente."})
        j = JourSansCours.objects.create(debut=debut, fin=fin, libelle=libelle)
        return Response({"id": j.pk}, status=201)

    def delete(self, request, pk):
        get_object_or_404(JourSansCours, pk=pk).delete()
        return Response(status=204)


# --------------------------------------------------------------------------- #
# Paie
# --------------------------------------------------------------------------- #
def bulletin_json(b, detail=False):
    e = b.employe
    d = {"id": b.pk, "employe": e.pk, "nom": str(e), "fonction": e.fonction, "contrat_libelle": e.get_contrat_display(),
         "a_l_heure": e.a_l_heure, "mois": b.mois, "heures": float(b.heures), "primes": b.primes, "retenue": b.retenue, "note": b.note,
         "brut": b.brut, "net": b.net, "charges_patronales": b.charges_patronales, "statut": b.statut,
         "alertes": b.detail.get("alertes", []), "telephone": e.telephone, "moyen_prefere": e.moyen_paiement,
         "moyen": b.moyen, "reference": b.reference, "paye_le": b.paye_le}
    if detail:
        from django.db import connection
        ecole = connection.tenant
        d["ecole"] = {"nom": ecole.nom, "ville": ecole.ville, "telephone": ecole.telephone}
        d.update(lignes=b.detail.get("lignes", []), numero_social=e.numero_social, parts=float(e.parts),
                 date_embauche=e.date_embauche, libelle_mois=rh.libelle_mois(b.mois), numero_paiement=e.numero_paiement,
                 valide_par=(f"{b.valide_par.prenom} {b.valide_par.nom}".strip() if b.valide_par_id else ""))
    return d


class PaieView(APIView):
    permission_classes = [AbonnementValide, permission("paie.gerer")]

    def get(self, request):
        mois = mois_demande(request)
        bulletins = list(BulletinPaie.objects.filter(mois=mois).select_related("employe"))
        a_reverser = {}
        for b in bulletins:
            for l in b.detail.get("lignes", []):
                if l["code"] in ("ipres_general", "ipres_cadre", "css_famille", "css_accident", "ipm", "cfce", "ir", "trimf", "retenue_source"):
                    a = a_reverser.setdefault(l["code"], {"code": l["code"], "libelle": l["libelle"].split(" (")[0], "montant": 0})
                    a["montant"] += l["salarie"] + l["employeur"]
        return Response({
            "mois": mois, "libelle": rh.libelle_mois(mois), "bulletins": [bulletin_json(b) for b in bulletins],
            "brut": sum(b.brut for b in bulletins), "net": sum(b.net for b in bulletins),
            "charges_patronales": sum(b.charges_patronales for b in bulletins),
            "cout_total": sum(b.net for b in bulletins) + sum(a["montant"] for a in a_reverser.values()),
            "paye": sum(b.net for b in bulletins if b.statut == "paye"),
            "a_reverser": list(a_reverser.values()),
            "sans_fiche": Employe.objects.filter(actif=True, salaire_base=0, taux_horaire=0).count(),
        })

    def post(self, request):
        """Prépare (ou recalcule) les bulletins à vérifier du mois : {mois}."""
        mois = mois_demande(request, request.data)
        rh.synchroniser()
        n = metier(lambda: rh.preparer(mois))
        journaliser(request, "paie.preparee", mois=str(mois), bulletins=n)
        return Response({"bulletins": n})


class BulletinPaieView(APIView):
    permission_classes = [AbonnementValide, permission("paie.gerer")]

    def _bulletin(self, pk):
        return get_object_or_404(BulletinPaie.objects.select_related("employe", "valide_par"), pk=pk)

    def get(self, request, pk):
        return Response(bulletin_json(self._bulletin(pk), detail=True))

    def patch(self, request, pk):
        b = metier(lambda: rh.modifier(self._bulletin(pk), request.data))
        return Response(bulletin_json(b, detail=True))

    def post(self, request, pk, action):
        b = self._bulletin(pk)
        if action == "valider":
            b = metier(lambda: rh.valider(b, request.user))
            journaliser(request, "paie.bulletin_valide", objet=b, net=b.net)
        elif action == "payer":
            b = metier(lambda: rh.payer(b, request.user, request.data.get("moyen"), request.data.get("reference")))
            journaliser(request, "paie.bulletin_paye", objet=b, net=b.net, moyen=b.moyen)
        elif action == "rouvrir":
            if b.statut != BulletinPaie.Statut.VALIDE:
                raise ValidationError({"detail": "Seul un bulletin validé et non payé peut être rouvert."})
            b.statut, b.valide_par, b.valide_le = BulletinPaie.Statut.BROUILLON, None, None
            b.save(update_fields=["statut", "valide_par", "valide_le"])
            journaliser(request, "paie.bulletin_rouvert", objet=b)
        else:
            raise ValidationError({"detail": "Action inconnue."})
        return Response(bulletin_json(self._bulletin(pk), detail=True))


class ReglagesPaieView(APIView):
    permission_classes = [AbonnementValide, permission("paie.gerer")]

    def get(self, request):
        b = paie.bareme(ReglagesPaie.actuels().bareme)
        return Response({"taux": [{"cle": c, "libelle": l, "valeur": paie.lire(b, c), "defaut": paie.lire(paie.BAREME, c)}
                                  for c, l in paie.REGLABLES]})

    def put(self, request):
        r = ReglagesPaie.actuels()
        perso = dict(r.bareme)
        connus = dict(paie.REGLABLES)
        for cle, valeur in (request.data.get("taux") or {}).items():
            if cle not in connus:
                raise ValidationError({"detail": f"Réglage inconnu : {cle}"})
            try:
                v = float(valeur)
            except (TypeError, ValueError):
                raise ValidationError({"detail": f"Valeur invalide pour « {connus[cle]} »."})
            if v < 0 or (cle.endswith("plafond") and v > 100_000_000) or (not cle.endswith("plafond") and v > 60):
                raise ValidationError({"detail": f"Valeur invalide pour « {connus[cle]} »."})
            paie.ecrire(perso, cle, int(v) if cle.endswith("plafond") else v)
        r.bareme = perso
        r.save()
        journaliser(request, "paie.reglages", taux=sorted((request.data.get("taux") or {}).keys()))
        return self.get(request)
