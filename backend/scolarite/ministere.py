"""
Exports pour le ministère (remontées PLANETE / IEF) : fichiers CSV « ; » en UTF-8 avec BOM, colonnes
dans l'ordre des fiches de remontée habituelles. L'IEN (identifiant national de l'élève) est la clé :
les élèves sans IEN sont listés à part pour être complétés avant l'envoi.

- effectifs : par classe, garçons / filles / total / redoublants ;
- eleves    : fiche individuelle (IEN, état civil, niveau, classe, redoublant, date d'entrée) ;
- resultats : moyenne générale, rang, mention, absences et moyenne par matière pour une période.
"""
from collections import defaultdict

from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from comptes.permissions import AbonnementValide, permission
from comptes.securite import journaliser

from .export import _csv
from .models import AnneeScolaire, Classe, Inscription

TYPES = ("effectifs", "eleves", "resultats")


def _date(d):
    return d.strftime("%d/%m/%Y") if d else ""


def _redoublants(annee):
    """Élèves inscrits l'année précédente dans le même niveau."""
    precedente = AnneeScolaire.objects.filter(debut__lt=annee.debut).order_by("-debut").first()
    if not precedente:
        return set()
    avant = dict(Inscription.objects.filter(annee=precedente).values_list("eleve_id", "classe__niveau"))
    return {i.pk for i in Inscription.objects.filter(annee=annee).select_related("classe")
            if i.classe.niveau and avant.get(i.eleve_id) == i.classe.niveau}


def _inscriptions(annee):
    return (Inscription.objects.filter(annee=annee, statut=Inscription.Statut.ACTIVE)
            .select_related("eleve", "classe").order_by("classe__niveau", "classe__nom", "eleve__nom", "eleve__prenom"))


def effectifs(annee):
    red = _redoublants(annee)
    compte = defaultdict(lambda: {"G": 0, "F": 0, "R": 0})
    classes = {}
    for i in _inscriptions(annee):
        c = compte[i.classe_id]
        classes[i.classe_id] = i.classe
        c["G" if i.eleve.sexe == "M" else "F"] += 1
        c["R"] += i.pk in red
    entetes = ["niveau", "classe", "garcons", "filles", "total", "redoublants"]
    lignes = [(classes[k].niveau, classes[k].nom, v["G"], v["F"], v["G"] + v["F"], v["R"]) for k, v in compte.items()]
    total = [sum(l[n] for l in lignes) for n in (2, 3, 4, 5)]
    return entetes, lignes + [("TOTAL", "", *total)]


def eleves(annee):
    red = _redoublants(annee)
    entetes = ["ien", "prenom", "nom", "sexe", "date_naissance", "lieu_naissance", "nationalite", "niveau", "classe",
               "redoublant", "date_entree", "ancien_etablissement", "matricule_ecole"]
    lignes = [(i.eleve.ien, i.eleve.prenom, i.eleve.nom, i.eleve.sexe, _date(i.eleve.date_naissance), i.eleve.lieu_naissance,
               i.eleve.nationalite, i.classe.niveau, i.classe.nom, "O" if i.pk in red else "N",
               _date(i.eleve.date_entree or i.date_inscription), i.eleve.ancien_etablissement, i.eleve.matricule)
              for i in _inscriptions(annee)]
    return entetes, lignes


def resultats(annee, periode):
    from pedagogie.services import resultats_classe

    matieres, par_classe = [], []
    for classe in Classe.objects.filter(annee=annee).order_by("niveau", "nom"):
        res = resultats_classe(classe, periode)
        for r in res["eleves"]:
            for m in r["matieres"]:
                if m["matiere"] not in matieres:
                    matieres.append(m["matiere"])
        par_classe.append((classe, res))
    entetes = ["ien", "prenom", "nom", "niveau", "classe", "periode", "bareme", "moyenne", "rang", "effectif", "mention",
               "absences", "absences_justifiees", "retards"] + [f"moy_{m}" for m in matieres]
    lignes = []
    for classe, res in par_classe:
        for r in res["eleves"]:
            moy = {m["matiere"]: m["moyenne"] for m in r["matieres"]}
            lignes.append([r["ien"], r["prenom"], r["nom"], classe.niveau, classe.nom, periode.nom, res["bareme"],
                           _virgule(r["moyenne"]), r["rang"], res["effectif"], r["mention"], r["absences"],
                           r["absences_justifiees"], r["retards"]] + [_virgule(moy.get(m)) for m in matieres])
    return entetes, lignes


def _virgule(x):
    """Décimales à la française (Excel en paramètres régionaux FR)."""
    return "" if x is None else str(x).replace(".", ",")


class ExportMinistereView(APIView):
    """
    GET ?type=apercu : contrôles avant envoi (élèves sans IEN, sans date de naissance…).
    GET ?type=effectifs|eleves|resultats[&periode=] : fichier CSV.
    """

    permission_classes = [AbonnementValide, permission("eleves.gerer")]

    def get(self, request):
        annee = AnneeScolaire.objects.filter(active=True).first()
        if not annee:
            raise ValidationError({"detail": "Aucune année scolaire active."})
        type_ = request.query_params.get("type", "apercu")
        if type_ == "apercu":
            ins = list(_inscriptions(annee))
            manque = lambda f: [{"eleve_id": i.eleve_id, "eleve": f"{i.eleve.prenom} {i.eleve.nom}", "classe": i.classe.nom}
                                for i in ins if f(i)]
            return Response({"annee": str(annee), "effectif": len(ins),
                             "sans_ien": manque(lambda i: not i.eleve.ien),
                             "sans_naissance": manque(lambda i: not i.eleve.date_naissance or not i.eleve.lieu_naissance),
                             "classes_sans_niveau": sorted({i.classe.nom for i in ins if not i.classe.niveau})})
        if type_ not in TYPES:
            raise ValidationError({"type": "Choisissez effectifs, eleves ou resultats."})
        if type_ == "resultats":
            if not request.user.a_permission("notes.voir"):
                raise PermissionDenied()
            from pedagogie.models import Periode
            periode = get_object_or_404(Periode, pk=request.query_params.get("periode"), annee=annee)
            entetes, lignes = resultats(annee, periode)
            suffixe = f"-{periode.nom}"
        else:
            entetes, lignes = (effectifs if type_ == "effectifs" else eleves)(annee)
            suffixe = ""
        journaliser(request, "donnees.export_ministere", type=type_)
        nom = f"{type_}-{request.tenant.schema_name}-{annee}{suffixe}-{timezone.localdate()}.csv".replace(" ", "_").replace("/", "-")
        r = HttpResponse(_csv(lignes, entetes), content_type="text/csv; charset=utf-8")
        r["Content-Disposition"] = f'attachment; filename="{nom}"'
        return r
