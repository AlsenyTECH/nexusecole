from collections import defaultdict
from datetime import date

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Count, Sum
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import mixins, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from clients.models import Module
from comptes.permissions import AbonnementValide, ModuleActif, permission
from scolarite.models import Inscription
from scolarite.perimetre import classe_visible, filtrer

from . import services
from .models import Caisse, Echeance, Frais, Paiement, Souscription


def _erreur_metier(exc):
    return ValidationError({"detail": exc.messages[0] if exc.messages else str(exc)})


# --------------------------------------------------------------------------- #
# Grille des frais
# --------------------------------------------------------------------------- #
class FraisSerializer(serializers.ModelSerializer):
    class Meta:
        model = Frais
        fields = ["id", "annee", "libelle", "categorie", "montant", "periodicite", "nombre_echeances",
                  "premiere_echeance", "niveaux", "obligatoire", "actif"]

    def validate(self, attrs):
        periodicite = attrs.get("periodicite", getattr(self.instance, "periodicite", Frais.Periodicite.UNIQUE))
        n = attrs.get("nombre_echeances", getattr(self.instance, "nombre_echeances", 1))
        if periodicite == Frais.Periodicite.MENSUEL and not 1 <= n <= 12:
            raise serializers.ValidationError({"nombre_echeances": "Entre 1 et 12 échéances."})
        if periodicite == Frais.Periodicite.UNIQUE:
            attrs["nombre_echeances"] = 1
        return attrs


class FraisViewSet(viewsets.ModelViewSet):
    """
    Modifier la grille n'altère pas les échéances déjà générées (elles engagent l'école envers
    les familles) ; elle s'applique aux nouvelles inscriptions. Un frais utilisé se désactive.
    """

    queryset = Frais.objects.all()
    serializer_class = FraisSerializer
    module_requis = Module.FRAIS
    permission_classes = [AbonnementValide, ModuleActif, permission("frais.voir", "frais.parametrer")]

    def get_queryset(self):
        qs = super().get_queryset()
        if annee := self.request.query_params.get("annee"):
            qs = qs.filter(annee=annee)
        return qs

    def perform_destroy(self, instance):
        if instance.echeances.exists():
            raise ValidationError({"detail": "Ce frais a déjà des échéances : désactivez-le plutôt."})
        instance.delete()


# --------------------------------------------------------------------------- #
# Situation financière d'un élève
# --------------------------------------------------------------------------- #
class EcheanceSerializer(serializers.ModelSerializer):
    paye = serializers.IntegerField(read_only=True)
    reste = serializers.IntegerField(read_only=True)

    class Meta:
        model = Echeance
        fields = ["id", "libelle", "montant", "date_limite", "paye", "reste"]


class SituationView(APIView):
    module_requis = Module.FRAIS
    permission_classes = [AbonnementValide, ModuleActif, permission("frais.voir")]

    def get(self, request, pk):
        inscription = get_object_or_404(Inscription.objects.select_related("eleve", "classe"), pk=pk)
        s = services.situation(inscription)
        eleve = inscription.eleve
        responsable = None
        # Le téléphone des parents suit le droit de voir les élèves, dans les classes que la personne voit
        if request.user.a_permission("eleves.voir") and classe_visible(request.user, inscription.classe):
            from messagerie.services import contact
            nom, telephone = contact(eleve)
            responsable = {"nom": nom or "", "telephone": telephone} if telephone else None
        return Response({
            "inscription": inscription.pk,
            "eleve": str(eleve),
            "eleve_id": eleve.pk, "nom": f"{eleve.prenom} {eleve.nom}", "matricule": eleve.matricule,
            "responsable": responsable,
            "classe": inscription.classe.nom,
            "total": s["total"], "paye": s["paye"], "reste": s["reste"], "en_retard": s["en_retard"],
            "echeances": EcheanceSerializer(s["echeances"], many=True).data,
        })


# --------------------------------------------------------------------------- #
# Paiements et reçus
# --------------------------------------------------------------------------- #
class PaiementSerializer(serializers.ModelSerializer):
    eleve = serializers.CharField(source="inscription.eleve.__str__", read_only=True)
    encaisse_par_nom = serializers.CharField(source="encaisse_par.nom_complet", read_only=True)
    annulation_demandee_par_nom = serializers.CharField(source="annulation_demandee_par.nom_complet", read_only=True,
                                                        default=None)
    echeances = serializers.ListField(child=serializers.IntegerField(), write_only=True, required=False)
    # Pour l'écran : la personne connectée ne peut valider ni son propre encaissement ni sa propre demande
    par_moi = serializers.SerializerMethodField()

    class Meta:
        model = Paiement
        fields = ["id", "numero_recu", "inscription", "eleve", "montant", "moyen", "reference", "observation",
                  "echeances", "encaisse_par_nom", "encaisse_le", "annule", "motif_annulation", "annule_le",
                  "annulation_demandee_le", "annulation_demandee_par_nom", "par_moi"]
        read_only_fields = ["numero_recu", "encaisse_le", "annule", "motif_annulation", "annule_le", "annulation_demandee_le"]

    def get_par_moi(self, p):
        user = getattr(self.context.get("request"), "user", None)
        uid = getattr(user, "pk", None)
        return {"encaisse": p.encaisse_par_id == uid, "demande": p.annulation_demandee_par_id == uid}

    def validate(self, attrs):
        if attrs.get("moyen") in (Paiement.Moyen.WAVE, Paiement.Moyen.ORANGE_MONEY, Paiement.Moyen.FREE_MONEY,
                                  Paiement.Moyen.VIREMENT, Paiement.Moyen.CHEQUE) and not attrs.get("reference"):
            raise serializers.ValidationError({"reference": "La référence de la transaction est obligatoire."})
        return attrs


class PaiementViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin,
                      viewsets.GenericViewSet):
    """Pas de modification ni de suppression : un paiement erroné s'annule (avec motif)."""

    queryset = Paiement.objects.select_related("inscription__eleve", "encaisse_par")
    serializer_class = PaiementSerializer
    module_requis = Module.FRAIS
    permission_classes = [AbonnementValide, ModuleActif, permission("frais.voir", "frais.encaisser")]

    def get_queryset(self):
        qs = super().get_queryset()
        if inscription := self.request.query_params.get("inscription"):
            qs = qs.filter(inscription=inscription)
        if self.request.query_params.get("annulation_demandee"):
            qs = qs.filter(annulation_demandee_le__isnull=False, annule=False)
        return qs

    def create(self, request, *args, **kwargs):
        s = self.get_serializer(data=request.data)
        s.is_valid(raise_exception=True)
        data = s.validated_data
        try:
            paiement = services.encaisser(
                data["inscription"], montant=data["montant"], moyen=data["moyen"],
                reference=data.get("reference", ""), observation=data.get("observation", ""),
                echeances=data.get("echeances"), encaisse_par=request.user,
            )
        except DjangoValidationError as exc:
            raise _erreur_metier(exc)
        return Response(self.get_serializer(paiement).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"], permission_classes=[AbonnementValide, ModuleActif, permission("frais.annuler")])
    def annuler(self, request, pk=None):
        from comptes.securite import journaliser

        paiement = self.get_object()
        motif = request.data.get("motif", "")
        try:
            if paiement.encaisse_par_id == request.user.pk and not paiement.annulation_demandee_le:
                # Quatre yeux : son propre encaissement, on ne l'annule pas, on en demande l'annulation
                paiement = services.demander_annulation(paiement, motif=motif, par=request.user)
                journaliser(request, "paiement.annulation_demandee", objet=f"Reçu {paiement.numero_recu}",
                            montant=int(paiement.montant), motif=paiement.motif_annulation)
                return Response(self.get_serializer(paiement).data, status=status.HTTP_202_ACCEPTED)
            paiement = services.annuler_paiement(paiement, motif=motif, par=request.user)
        except DjangoValidationError as exc:
            raise _erreur_metier(exc)
        journaliser(request, "paiement.annule", objet=f"Reçu {paiement.numero_recu}" if hasattr(paiement, "numero_recu") else paiement.pk,
                    montant=int(paiement.montant), motif=paiement.motif_annulation)
        return Response(self.get_serializer(paiement).data)

    @action(detail=True, methods=["post"], url_path="demander-annulation",
            permission_classes=[AbonnementValide, ModuleActif, permission("frais.encaisser")])
    def demander_annulation(self, request, pk=None):
        """Un caissier signale une erreur ; un responsable (autre personne) validera l'annulation."""
        from comptes.securite import journaliser

        try:
            paiement = services.demander_annulation(self.get_object(), motif=request.data.get("motif", ""), par=request.user)
        except DjangoValidationError as exc:
            raise _erreur_metier(exc)
        journaliser(request, "paiement.annulation_demandee", objet=f"Reçu {paiement.numero_recu}",
                    montant=int(paiement.montant), motif=paiement.motif_annulation)
        return Response(self.get_serializer(paiement).data, status=status.HTTP_202_ACCEPTED)

    @action(detail=True, methods=["get"])
    def recu(self, request, pk=None):
        return Response(donnees_recu(self.get_object(), request.tenant))


def donnees_recu(p, ecole):
    """Contenu d'un reçu (aussi servi aux familles pour les paiements de leurs enfants)."""
    return {
        "ecole": {"nom": ecole.nom, "ville": ecole.ville, "telephone": ecole.telephone, "logo_url": ecole.logo_url},
        "numero": p.numero_recu,
        "date": p.encaisse_le,
        "eleve": str(p.inscription.eleve),
        "classe": p.inscription.classe.nom,
        "annee": str(p.inscription.annee),
        "montant": p.montant,
        "moyen": p.get_moyen_display(),
        "reference": p.reference,
        "detail": [{"libelle": i.echeance.libelle, "montant": i.montant}
                   for i in p.imputations.select_related("echeance")],
        "encaisse_par": p.encaisse_par.nom_complet,
        "annule": p.annule,
        "motif_annulation": p.motif_annulation,
        "reste_du": services.situation(p.inscription)["reste"],
    }


# --------------------------------------------------------------------------- #
# Rapports
# --------------------------------------------------------------------------- #
class ImpayesView(APIView):
    """Élèves ayant des échéances échues non soldées, du plus gros retard au plus petit."""

    module_requis = Module.FRAIS
    permission_classes = [AbonnementValide, ModuleActif, permission("frais.rapports")]

    def get(self, request):
        echues = (
            Echeance.objects.filter(date_limite__lt=timezone.localdate(),
                                    inscription__statut=Inscription.Statut.ACTIVE)
            .avec_soldes().filter(reste__gt=0)
            .select_related("inscription__eleve", "inscription__classe")
            .prefetch_related("inscription__eleve__liens__responsable")
        )
        if classe := request.query_params.get("classe"):
            echues = echues.filter(inscription__classe=classe)
        par_eleve = defaultdict(lambda: {"montant": 0, "echeances": 0, "depuis": None})
        for e in echues:
            insc = e.inscription
            ligne = par_eleve[insc.pk]
            ligne.update(inscription=insc.pk, eleve_id=insc.eleve_id, eleve=str(insc.eleve), classe=insc.classe.nom,
                         telephone_parent=insc.eleve.telephone_contact)
            ligne["montant"] += e.reste
            ligne["echeances"] += 1
            ligne["depuis"] = min(filter(None, [ligne["depuis"], e.date_limite]))
        lignes = sorted(par_eleve.values(), key=lambda l: -l["montant"])
        return Response({"total": sum(l["montant"] for l in lignes), "eleves": lignes})


class RecouvrementView(APIView):
    """Impayés classés par risque, avec le geste conseillé et le bon moment pour relancer."""

    module_requis = Module.FRAIS
    permission_classes = [AbonnementValide, ModuleActif, permission("frais.rapports")]

    def get(self, request):
        from .scoring import classement
        return Response(classement(request.query_params.get("classe")))


class CaisseView(APIView):
    """Caisse d'une journée : totaux par moyen et par caissier, à rapprocher des reçus."""

    module_requis = Module.FRAIS
    permission_classes = [AbonnementValide, ModuleActif, permission("frais.rapports")]

    def get(self, request):
        try:
            jour = date.fromisoformat(request.query_params.get("date", "")) if request.query_params.get("date") \
                else timezone.localdate()
        except ValueError:
            raise ValidationError({"date": "Format attendu : AAAA-MM-JJ."})
        du_jour = Paiement.objects.filter(encaisse_le__date=jour)
        valides = du_jour.filter(annule=False)
        return Response({
            "date": jour,
            "total": valides.aggregate(t=Sum("montant"))["t"] or 0,
            "nombre": valides.count(),
            "par_moyen": list(valides.values("moyen").annotate(total=Sum("montant"), nombre=Count("id")).order_by("moyen")),
            "par_caissier": [
                {"caissier": f"{r['encaisse_par__prenom']} {r['encaisse_par__nom']}".strip() or r["encaisse_par__email"],
                 "total": r["total"], "nombre": r["nombre"]}
                for r in valides.values("encaisse_par__prenom", "encaisse_par__nom", "encaisse_par__email")
                .annotate(total=Sum("montant"), nombre=Count("id"))
            ],
            "annules": PaiementSerializer(du_jour.filter(annule=True), many=True).data,
            "recus": {"premier": valides.order_by("numero_recu").values_list("numero_recu", flat=True).first(),
                      "dernier": valides.order_by("-numero_recu").values_list("numero_recu", flat=True).first()},
        })


# --------------------------------------------------------------------------- #
# Services à la carte (transport, cantine, études…)
# --------------------------------------------------------------------------- #
class SouscriptionSerializer(serializers.ModelSerializer):
    frais_libelle = serializers.CharField(source="frais.libelle", read_only=True)
    categorie = serializers.CharField(source="frais.categorie", read_only=True)
    montant = serializers.IntegerField(source="frais.montant", read_only=True)
    periodicite = serializers.CharField(source="frais.periodicite", read_only=True)
    eleve = serializers.CharField(source="inscription.eleve.__str__", read_only=True)

    class Meta:
        model = Souscription
        fields = ["id", "inscription", "eleve", "frais", "frais_libelle", "categorie", "montant", "periodicite", "debut", "fin"]
        read_only_fields = ["debut", "fin"]


class SouscriptionViewSet(mixins.ListModelMixin, mixins.CreateModelMixin, viewsets.GenericViewSet):
    """Inscrire un élève à un service (les échéances suivent) ; « arreter » pour le désinscrire."""

    module_requis = Module.FRAIS
    queryset = Souscription.objects.select_related("frais", "inscription__eleve")
    serializer_class = SouscriptionSerializer
    permission_classes = [AbonnementValide, ModuleActif, permission("frais.voir", "services.gerer")]

    def get_queryset(self):
        qs = filtrer(super().get_queryset(), self.request.user, "inscription__classe")
        for p in ("inscription", "frais"):
            if v := self.request.query_params.get(p):
                qs = qs.filter(**{p: v})
        if self.request.query_params.get("en_cours") == "1":
            qs = qs.filter(fin__isnull=True)
        return qs

    def perform_create(self, serializer):
        d = serializer.validated_data
        if not filtrer(Inscription.objects.all(), self.request.user).filter(pk=d["inscription"].pk).exists():
            raise ValidationError({"inscription": "Inscription inconnue."})
        try:
            serializer.instance = services.souscrire(d["inscription"], d["frais"], par=self.request.user)
        except DjangoValidationError as e:
            raise _erreur_metier(e)

    @action(detail=True, methods=["post"])
    def arreter(self, request, pk=None):
        try:
            n = services.desinscrire(self.get_object())
        except DjangoValidationError as e:
            raise _erreur_metier(e)
        return Response({"echeances_retirees": n})


# --------------------------------------------------------------------------- #
# Caisses : où va l'argent (comptabilisé ou non)
# --------------------------------------------------------------------------- #
class CaisseSerializer(serializers.ModelSerializer):
    class Meta:
        model = Caisse
        fields = ["id", "nom", "description", "comptabilisee", "code", "active"]
        read_only_fields = ["code"]


class CaisseViewSet(viewsets.ModelViewSet):
    queryset = Caisse.objects.all()
    serializer_class = CaisseSerializer
    pagination_class = None
    permission_classes = [AbonnementValide, permission("eleves.voir", "ventes.parametrer")]

    def perform_update(self, serializer):
        if serializer.instance.code == "ecole" and serializer.validated_data.get("comptabilisee") is False:
            raise ValidationError({"comptabilisee": "La caisse de l'école est toujours comptabilisée."})
        serializer.save()

    def perform_destroy(self, caisse):
        if caisse.code or caisse.points_de_vente.exists() or caisse.activites.exists() or caisse.mouvements.exists():
            raise ValidationError({"detail": "Caisse d'origine ou déjà utilisée : désactivez-la plutôt."})
        caisse.delete()


class RapportCaissesView(APIView):
    """
    Recettes par caisse sur une période (?du=AAAA-MM-JJ&au=AAAA-MM-JJ) :
    - caisse de l'école : frais scolaires encaissés (tous moyens) + ventes qui lui sont rattachées ;
    - autres caisses : ventes et tickets qui leur sont rattachés ;
    - porte-monnaie : argent des familles en dépôt (recharges reçues, solde total), qui n'est pas une recette.
    """

    permission_classes = [AbonnementValide, permission("frais.rapports")]

    def get(self, request):
        from activites.models import Ticket
        from carte.models import Mouvement, Portefeuille

        jour = timezone.localdate()
        try:
            du = date.fromisoformat(request.query_params.get("du") or jour.replace(day=1).isoformat())
            au = date.fromisoformat(request.query_params.get("au") or jour.isoformat())
        except ValueError:
            raise ValidationError({"detail": "Dates invalides (AAAA-MM-JJ)."})
        periode = {"le__date__gte": du, "le__date__lte": au}
        caisses = []
        for c in Caisse.objects.all():
            lignes = defaultdict(int)
            if c.code == "ecole":
                for p in Paiement.objects.filter(annule=False, encaisse_le__date__gte=du, encaisse_le__date__lte=au):
                    lignes["Frais scolaires"] += p.montant
            for m in Mouvement.objects.filter(caisse=c, **periode).select_related("vente__point_de_vente", "ticket"):
                vente, ticket = getattr(m, "vente", None), getattr(m, "ticket", None)
                if (vente and vente.annulee_le) or (ticket and ticket.statut == Ticket.Statut.ANNULE):
                    continue  # remboursé : pas une recette
                cle = f"Ventes – {vente.point_de_vente.nom}" if vente else "Tickets (porte-monnaie)"
                lignes[cle] -= m.montant  # débit du porte-monnaie = recette de la caisse
            for t in Ticket.objects.filter(activite__caisse=c, mouvement__isnull=True, cree_le__date__gte=du, cree_le__date__lte=au
                                           ).exclude(statut=Ticket.Statut.ANNULE):
                lignes["Tickets (guichet)"] += t.prix_paye
            caisses.append({"id": c.pk, "nom": c.nom, "comptabilisee": c.comptabilisee,
                            "total": sum(lignes.values()), "detail": [{"libelle": k, "montant": v} for k, v in lignes.items()]})
        recharges = Mouvement.objects.filter(type=Mouvement.Type.RECHARGE, **periode).values("moyen").annotate(total=Sum("montant"))
        return Response({
            "du": du, "au": au, "caisses": caisses,
            "porte_monnaie": {"solde_total": Portefeuille.objects.aggregate(t=Sum("solde"))["t"] or 0,
                              "recharges": [{"moyen": r["moyen"] or "especes", "montant": r["total"]} for r in recharges]},
        })


# --------------------------------------------------------------------------- #
# Rapprochement des relevés mobile money et échéancier souple
# --------------------------------------------------------------------------- #
class RapprochementView(APIView):
    """
    POST multipart {fichier} → propositions (rien n'est écrit) ;
    POST JSON {moyen, lignes: [{ligne, inscription, montant, reference}]} → encaisse les lignes validées.
    """

    module_requis = Module.FRAIS
    permission_classes = [AbonnementValide, ModuleActif, permission("frais.encaisser")]

    def post(self, request):
        from comptes.securite import journaliser
        from scolarite.import_eleves import lire

        from . import rapprochement
        try:
            if "fichier" in request.FILES:
                return Response(rapprochement.analyser(lire(request.FILES["fichier"])))
            lignes = request.data.get("lignes") or []
            r = rapprochement.appliquer(lignes, moyen=request.data.get("moyen", "wave"), par=request.user)
        except DjangoValidationError as e:
            raise _erreur_metier(e)
        if r["encaisses"]:
            journaliser(request, "frais.rapprochement", objet=request.data.get("moyen", ""), paiements=len(r["encaisses"]))
        return Response(r)


class EcheancierView(APIView):
    """POST {nombre, premiere_date, intervalle_mois, apercu} : réétale le reste dû d'une inscription."""

    module_requis = Module.FRAIS
    permission_classes = [AbonnementValide, ModuleActif, permission("frais.parametrer")]

    def post(self, request, pk):
        from comptes.securite import journaliser
        inscription = get_object_or_404(Inscription.objects.select_related("eleve"), pk=pk)
        try:
            nombre = int(request.data.get("nombre", 3))
            intervalle = int(request.data.get("intervalle_mois", 1))
            premiere = date.fromisoformat(request.data.get("premiere_date") or "")
        except (TypeError, ValueError):
            raise ValidationError({"detail": "Nombre d'échéances ou date invalide."})
        try:
            if request.data.get("apercu"):
                reste = services.situation(inscription)["reste"]
                return Response({"total": reste, "plan": services.plan_echelonnement(reste, nombre, premiere, intervalle)})
            total, nouvelles = services.reechelonner(inscription, nombre=nombre, premiere=premiere, intervalle_mois=intervalle)
        except DjangoValidationError as e:
            raise _erreur_metier(e)
        journaliser(request, "frais.echeancier", objet=str(inscription.eleve), total=total, echeances=len(nouvelles))
        return Response({"total": total, "echeances": EcheanceSerializer(nouvelles, many=True).data}, status=201)


# --------------------------------------------------------------------------- #
# Clôture de caisse à l'aveugle et contrôle des anomalies
# --------------------------------------------------------------------------- #
class GuichetView(APIView):
    """
    Poste de travail du caissier : ce qu'il a encaissé aujourd'hui et, pour qui voit les impayés,
    les élèves attendus (échéances de la semaine, sinon retards récents).
    """

    module_requis = Module.FRAIS
    permission_classes = [AbonnementValide, ModuleActif, permission("frais.encaisser")]

    def get(self, request):
        from messagerie.models import ReglagesMessages

        u = request.user
        return Response({
            "ma_caisse": services.ma_caisse(u),
            "file": services.file_du_guichet(u) if u.a_permission("frais.rapports") else None,
            "recu_aux_familles": ReglagesMessages.actuels().envoi_recu,
        })


class ClotureCaisseView(APIView):
    """
    POST : le caissier déclare les espèces comptées ; la réponse ne révèle ni l'attendu ni l'écart
    (sinon le prochain comptage serait « ajusté »). GET : historique avec écarts, pour qui supervise.
    """

    module_requis = Module.FRAIS
    permission_classes = [AbonnementValide, ModuleActif, permission("caisse.superviser", "frais.encaisser")]

    def get(self, request):
        from .models import ClotureCaisse

        qs = ClotureCaisse.objects.select_related("caissier")[:100]
        return Response([{"id": c.pk, "caissier": c.caissier.nom_complet, "debut": c.debut, "le": c.le,
                          "declare": c.declare, "attendu": c.attendu, "ecart": c.ecart,
                          "nombre_operations": c.nombre_operations, "observation": c.observation} for c in qs])

    def post(self, request):
        from comptes.securite import journaliser

        try:
            declare = int(request.data.get("declare"))
            if declare < 0:
                raise ValueError
        except (TypeError, ValueError):
            raise ValidationError({"declare": "Indiquez le montant compté (en FCFA)."})
        c = services.cloturer_caisse(request.user, declare=declare, observation=request.data.get("observation", ""))
        journaliser(request, "caisse.cloturee", objet=f"Clôture {c.pk}", declare=c.declare, ecart=c.ecart)
        reponse = {"id": c.pk, "le": c.le, "declare": c.declare, "nombre_operations": c.nombre_operations}
        if request.user.a_permission("caisse.superviser"):
            reponse.update(attendu=c.attendu, ecart=c.ecart)
        return Response(reponse, status=status.HTTP_201_CREATED)


class AnomaliesCaisseView(APIView):
    """
    Indicateurs par caissier sur une période (?du&au) : annulations, demandes, écarts de clôture,
    encaissements hors horaires ; plus les numéros de reçus manquants. Signale, ne juge pas.
    """

    module_requis = Module.FRAIS
    permission_classes = [AbonnementValide, ModuleActif, permission("caisse.superviser")]
    OUVERTURE, FERMETURE = 7, 19

    def get(self, request):
        from .models import ClotureCaisse

        jour = timezone.localdate()
        try:
            du = date.fromisoformat(request.query_params.get("du") or (jour - timezone.timedelta(days=30)).isoformat())
            au = date.fromisoformat(request.query_params.get("au") or jour.isoformat())
        except ValueError:
            raise ValidationError({"detail": "Dates invalides (AAAA-MM-JJ)."})
        lignes = defaultdict(lambda: {"encaissements": 0, "total": 0, "annules": 0, "montant_annule": 0, "demandes": 0,
                                      "hors_horaires": 0, "clotures": 0, "ecart_cumule": 0, "manque": 0})
        noms = {}
        for p in Paiement.objects.filter(encaisse_le__date__gte=du, encaisse_le__date__lte=au).select_related(
                "encaisse_par", "annulation_demandee_par"):
            l = lignes[p.encaisse_par_id]
            noms[p.encaisse_par_id] = p.encaisse_par.nom_complet
            l["encaissements"] += 1
            l["total"] += p.montant
            if p.annule:
                l["annules"] += 1
                l["montant_annule"] += p.montant
            local = timezone.localtime(p.encaisse_le)
            if local.hour < self.OUVERTURE or local.hour >= self.FERMETURE or local.isoweekday() == 7:
                l["hors_horaires"] += 1
            if p.annulation_demandee_par_id:
                lignes[p.annulation_demandee_par_id]["demandes"] += 1
                noms[p.annulation_demandee_par_id] = p.annulation_demandee_par.nom_complet
        for c in ClotureCaisse.objects.filter(le__date__gte=du, le__date__lte=au).select_related("caissier"):
            l = lignes[c.caissier_id]
            noms[c.caissier_id] = c.caissier.nom_complet
            l["clotures"] += 1
            l["ecart_cumule"] += c.ecart
            l["manque"] += max(0, -c.ecart)
        resultat = []
        for uid, l in lignes.items():
            alertes = []
            taux = l["annules"] / l["encaissements"] if l["encaissements"] else 0
            if l["annules"] >= 2 and taux > 0.05:
                alertes.append(f"{round(taux * 100)} % de ses encaissements annulés")
            if l["manque"]:
                alertes.append(f"{l['manque']:,} FCFA manquants aux clôtures".replace(",", " "))
            if l["hors_horaires"]:
                alertes.append(f"{l['hors_horaires']} encaissement(s) hors horaires ou le dimanche")
            if l["encaissements"] and not l["clotures"]:
                alertes.append("Aucune clôture de caisse sur la période")
            resultat.append({"caissier": noms.get(uid, "?"), **l, "taux_annulation": round(taux * 100, 1), "alertes": alertes})
        resultat.sort(key=lambda r: (-len(r["alertes"]), -r["total"]))
        return Response({"du": du, "au": au, "caissiers": resultat, "recus_manquants": services.recus_manquants(),
                         "annulations_en_attente": Paiement.objects.filter(annulation_demandee_le__isnull=False,
                                                                           annule=False).count()})
