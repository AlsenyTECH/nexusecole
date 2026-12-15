"""
Groupe scolaire : la vue d'ensemble du promoteur qui possède plusieurs établissements.

Chaque école garde son schéma et ses données. Le regroupement ne donne accès à rien de plus :
une école n'apparaît que si la personne connectée y possède, avec la même adresse e-mail,
un compte de direction actif. Seuls des totaux sortent d'un schéma, jamais une fiche.
"""
from datetime import timedelta

from django.db.models import Count, Q, Sum
from django.utils import timezone
from django_tenants.utils import schema_context
from rest_framework.response import Response
from rest_framework.views import APIView

from comptes.models import Role, Utilisateur
from comptes.permissions import AbonnementValide, un_des

from .models import Ecole, Module


def chiffres_ecole(ecole):
    """Totaux de l'école dont le schéma est actif."""
    from scolarite.models import AnneeScolaire, Classe, Eleve, Inscription

    jour = timezone.localdate()
    annee = AnneeScolaire.objects.filter(active=True).first()
    data = {"annee": annee.libelle if annee else None, "eleves": 0, "filles": 0, "classes": 0,
            "attendu": None, "encaisse": None, "impayes": None, "encaisse_mois": None,
            "depenses": None, "absences_30j": None, "personnel": 0}
    if not annee:
        return data
    ins = Inscription.objects.filter(annee=annee, statut=Inscription.Statut.ACTIVE)
    effectif = ins.aggregate(n=Count("id"), f=Count("id", filter=Q(eleve__sexe=Eleve.Sexe.F)))
    data.update(eleves=effectif["n"], filles=effectif["f"], classes=Classe.objects.filter(annee=annee).count(),
                personnel=Utilisateur.objects.filter(is_active=True).exclude(role__in=[Role.PARENT, Role.ELEVE]).count())
    if ecole.a_module(Module.FRAIS):
        from finances.models import Echeance, Paiement

        attendu = paye = echu = 0
        for e in Echeance.objects.filter(inscription__in=ins).avec_soldes().values("montant", "paye", "reste", "date_limite"):
            attendu += e["montant"]
            paye += min(e["paye"], e["montant"])
            if e["date_limite"] < jour:
                echu += max(e["reste"], 0)
        data.update(attendu=attendu, encaisse=paye, impayes=echu,
                    encaisse_mois=Paiement.objects.filter(annule=False, encaisse_le__year=jour.year,
                                                          encaisse_le__month=jour.month).aggregate(t=Sum("montant"))["t"] or 0)
    from gestion.models import Depense

    data["depenses"] = Depense.objects.filter(statut=Depense.Statut.VALIDEE, date__gte=annee.debut,
                                              date__lte=annee.fin).aggregate(t=Sum("montant"))["t"] or 0
    from pedagogie.models import Absence

    data["absences_30j"] = Absence.objects.filter(inscription__in=ins, type="absence",
                                                  date__gte=jour - timedelta(days=29)).count()
    return data


class GroupeView(APIView):
    """GET : les établissements du même groupe que cette école, pour qui les dirige tous."""

    permission_classes = [AbonnementValide, un_des("pilotage.voir", "journal.voir")]

    def get(self, request):
        ici = request.tenant
        if request.user.role != Role.DIRECTEUR or not ici.groupe:
            return Response({"groupe": ici.groupe or None, "ecoles": [], "autres": 0})
        email = request.user.email
        ecoles, autres = [], 0
        soeurs = Ecole.objects.filter(groupe__iexact=ici.groupe).exclude(schema_name="public").order_by("nom")
        for ecole in soeurs:
            with schema_context(ecole.schema_name):
                dirige = Utilisateur.objects.filter(email__iexact=email, role=Role.DIRECTEUR, is_active=True).exists()
                chiffres = chiffres_ecole(ecole) if dirige else None
            if not dirige:
                autres += 1
                continue
            domaine = ecole.domains.filter(is_primary=True).first()
            ecoles.append({"id": ecole.id, "nom": ecole.nom, "ville": ecole.ville, "statut": ecole.statut,
                           "couleur": ecole.couleur_primaire, "domaine": domaine.domain if domaine else None,
                           "ici": ecole.pk == ici.pk, **chiffres})

        def somme(cle):
            valeurs = [e[cle] for e in ecoles if e[cle] is not None]
            return sum(valeurs) if valeurs else None

        total = {c: somme(c) for c in ("eleves", "filles", "classes", "attendu", "encaisse", "impayes",
                                       "encaisse_mois", "depenses", "absences_30j", "personnel")}
        return Response({"groupe": ici.groupe, "ecoles": ecoles, "total": total, "autres": autres})
