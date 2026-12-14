"""
Recherche globale (Ctrl+K) : élèves (nom, matricule, IEN, téléphone d'un parent), parents et classes,
limitée au périmètre et aux droits de chacun.
"""
from django.db.models import Q
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from comptes.chiffrement import q_telephone
from comptes.permissions import AbonnementValide

from .models import AnneeScolaire, Classe, Eleve, Responsable
from .perimetre import classes_visibles

LIMITE = 8


def _mots(q):
    return [m for m in q.split() if m][:4]


class RechercheView(APIView):
    permission_classes = [AbonnementValide, IsAuthenticated]

    def get(self, request):
        q = (request.query_params.get("q") or "").strip()[:60]
        user = request.user
        if len(q) < 2 or not user.a_permission("eleves.voir"):
            return Response({"eleves": [], "parents": [], "classes": []})
        visibles = classes_visibles(user)
        annee = AnneeScolaire.objects.filter(active=True).first()

        eleves = Eleve.objects.select_related("classe")
        # Les téléphones sont chiffrés : un numéro complet se retrouve par son empreinte, pas par morceaux
        par_numero = q_telephone(q, "telephone_parent_empreinte", "liens__responsable__telephone_empreinte",
                                 "liens__responsable__telephone2_empreinte")
        if par_numero is not None:
            eleves = eleves.filter(par_numero)
        else:
            for m in _mots(q):
                eleves = eleves.filter(Q(prenom__icontains=m) | Q(nom__icontains=m) | Q(matricule__icontains=m)
                                       | Q(ien__icontains=m))
        if visibles is not None:
            eleves = eleves.filter(classe__in=visibles)
        eleves = eleves.distinct().order_by("-actif", "nom", "prenom")[:LIMITE]

        parents = []
        if visibles is None and user.a_permission("responsables.gerer"):
            rs = Responsable.objects.all()
            if (par_numero_r := q_telephone(q, "telephone_empreinte", "telephone2_empreinte")) is not None:
                rs = rs.filter(par_numero_r)
            for m in ([] if par_numero_r is not None else _mots(q)):
                rs = rs.filter(Q(prenom__icontains=m) | Q(nom__icontains=m))
            parents = [{"id": r.pk, "nom": f"{r.prenom} {r.nom}".strip(), "telephone": r.telephone,
                        "enfants": [{"id": l.eleve_id, "nom": f"{l.eleve.prenom} {l.eleve.nom}"} for l in r.liens.select_related("eleve")[:3]]}
                       for r in rs.distinct()[:5]]

        classes = Classe.objects.filter(nom__icontains=q, annee=annee) if annee else Classe.objects.none()
        if visibles is not None:
            classes = classes.filter(id__in=visibles)
        return Response({
            "eleves": [{"id": e.pk, "nom": f"{e.prenom} {e.nom}", "matricule": e.matricule, "classe": e.classe.nom if e.classe_id else "",
                        "actif": e.actif} for e in eleves],
            "parents": parents,
            "classes": [{"id": c.pk, "nom": c.nom, "niveau": c.niveau} for c in classes[:5]],
        })
