"""« Votre école en 5 étapes » : ce qui reste à faire pour démarrer, et l'identité de l'école réglable par la direction."""
import re

from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from clients.models import Module
from comptes.permissions import AbonnementValide, permission

from .models import AnneeScolaire, Classe, Inscription


class DemarrageView(APIView):
    permission_classes = [AbonnementValide, permission("scolarite.parametrer", "scolarite.parametrer")]

    def get(self, request):
        from comptes.models import Role, Utilisateur
        from pedagogie.models import Cours, Creneau

        ecole = request.tenant
        annee = AnneeScolaire.objects.filter(active=True).first()
        classes = Classe.objects.filter(annee=annee).count() if annee else 0
        etapes = [
            {"code": "identite", "titre": "Personnaliser l'école", "texte": "Logo, couleurs, ville et téléphone sur les reçus et bulletins.",
             "fait": bool(ecole.logo_url or ecole.telephone), "lien": "/etablissement"},
            {"code": "classes", "titre": "Créer l'année et les classes", "texte": f"{classes} classe(s) pour l'année {annee or '—'}.",
             "fait": classes > 0, "lien": "/classes"},
        ]
        if ecole.a_module(Module.FRAIS):
            from finances.models import Frais
            n = Frais.objects.filter(annee=annee).count() if annee else 0
            etapes.append({"code": "frais", "titre": "Fixer les frais de scolarité",
                           "texte": f"{n} frais configuré(s) : inscription, mensualités, tenue…", "fait": n > 0, "lien": "/frais"})
        n = Inscription.objects.filter(annee=annee).count() if annee else 0
        etapes.append({"code": "eleves", "titre": "Importer les élèves", "texte": f"{n} élève(s) inscrit(s). Importez votre liste Excel en une fois.",
                       "fait": n > 0, "lien": "/eleves/import"})
        equipe = Utilisateur.objects.exclude(role__in=[Role.DIRECTEUR, Role.PARENT]).filter(is_active=True).count()
        cours = Cours.objects.filter(classe__annee=annee, enseignant__isnull=False).count() if annee else 0
        etapes.append({"code": "equipe", "titre": "Inviter l'équipe", "texte": f"{equipe} compte(s) : enseignants, comptable, surveillants.",
                       "fait": equipe > 0, "lien": "/enseignants"})
        if ecole.a_module(Module.NOTES):
            creneaux = Creneau.objects.filter(cours__classe__annee=annee).count() if annee else 0
            etapes.append({"code": "edt", "titre": "Générer les emplois du temps",
                           "texte": f"{cours} cours attribués, {creneaux} heures placées dans les emplois du temps.",
                           "fait": creneaux > 0, "lien": "/emploi-du-temps/generateur"})
        return Response({"etapes": etapes, "faites": sum(e["fait"] for e in etapes), "total": len(etapes)})


COULEUR = re.compile(r"^#[0-9A-Fa-f]{6}$")


class IdentiteSerializer(serializers.Serializer):
    ville = serializers.CharField(max_length=80, required=False, allow_blank=True)
    telephone = serializers.CharField(max_length=30, required=False, allow_blank=True)
    email = serializers.EmailField(required=False, allow_blank=True)
    logo_url = serializers.URLField(required=False, allow_blank=True)
    couleur_primaire = serializers.RegexField(COULEUR, required=False)
    couleur_secondaire = serializers.RegexField(COULEUR, required=False)


class IdentiteEcoleView(APIView):
    """GET / PATCH : coordonnées et marque blanche de l'école (le nom reste fixé par la plateforme)."""

    permission_classes = [AbonnementValide, permission("scolarite.parametrer", "scolarite.parametrer")]

    def get(self, request):
        e = request.tenant
        return Response({k: getattr(e, k) for k in IdentiteSerializer().fields} | {"nom": e.nom})

    def patch(self, request):
        s = IdentiteSerializer(data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        e = request.tenant
        for k, v in s.validated_data.items():
            setattr(e, k, v)
        e.save(update_fields=list(s.validated_data) or None)
        return self.get(request)
