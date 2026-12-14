import re
from datetime import date, timedelta

from django.core.exceptions import PermissionDenied as DjangoPermissionDenied
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework import mixins, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from clients.models import Module
from comptes.permissions import AbonnementValide, ModuleActif, permission
from scolarite.models import AnneeScolaire, Classe, Inscription
from scolarite.perimetre import classe_visible, filtrer

from . import planification, services
from .models import (Absence, AppelFait, Bulletin, Cours, Creneau, Evaluation, Matiere, Note, Parametres, Periode, ProfilEnseignant,
                     Surveillance)


def _metier(fn):
    """Traduit les erreurs métier Django en réponses 400 / 403."""
    try:
        return fn()
    except DjangoValidationError as e:
        raise ValidationError({"detail": e.messages[0] if e.messages else str(e)})
    except DjangoPermissionDenied as e:
        raise PermissionDenied(str(e))


class BaseNotes:
    module_requis = Module.NOTES


# Comptes qui peuvent être titulaires d'un cours
TYPES_ENSEIGNANTS = ("enseignant", "directeur", "surveillant")


# --------------------------------------------------------------------------- #
# Paramétrage : paramètres, périodes, matières, cours, surveillances
# --------------------------------------------------------------------------- #
class ParametresSerializer(serializers.ModelSerializer):
    class Meta:
        model = Parametres
        fields = ["decoupage", "decoupage_officiel", "poids_devoirs", "poids_composition", "validation_notes_surveillant",
                  "max_evaluations_jour", "max_devoirs_semaine", "delai_annonce_jours"]

    # Découpage officiel du pays de l'école (semestres au Sénégal) : affiché comme conseil
    decoupage_officiel = serializers.SerializerMethodField()

    def get_decoupage_officiel(self, _):
        return Parametres.decoupage_du_pays()


class ParametresView(BaseNotes, APIView):
    permission_classes = [AbonnementValide, ModuleActif, permission("notes.voir", "scolarite.parametrer")]

    def get(self, request):
        return Response(ParametresSerializer(Parametres.actuels()).data)

    def patch(self, request):
        s = ParametresSerializer(Parametres.actuels(), data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        s.save()
        return Response(s.data)


class PeriodeSerializer(serializers.ModelSerializer):
    class Meta:
        model = Periode
        fields = ["id", "annee", "nom", "ordre", "debut", "fin"]


class PeriodeViewSet(BaseNotes, viewsets.ModelViewSet):
    queryset = Periode.objects.all()
    serializer_class = PeriodeSerializer
    permission_classes = [AbonnementValide, ModuleActif, permission("eleves.voir", "scolarite.parametrer")]

    def get_queryset(self):
        qs = super().get_queryset()
        if annee := self.request.query_params.get("annee"):
            qs = qs.filter(annee=annee)
        return qs

    @action(detail=False, methods=["post"])
    def generer(self, request):
        """Découpe l'année en trimestres ou semestres (selon les paramètres), si elle n'en a pas encore."""
        annee = get_object_or_404(AnneeScolaire, pk=request.data.get("annee"))
        if annee.periodes.exists():
            raise ValidationError({"detail": "Cette année a déjà ses périodes."})
        services.generer_periodes(annee)
        return Response(PeriodeSerializer(annee.periodes.all(), many=True).data, status=status.HTTP_201_CREATED)


class MatiereSerializer(serializers.ModelSerializer):
    class Meta:
        model = Matiere
        fields = ["id", "nom", "code", "lourde", "salle"]


class MatiereViewSet(BaseNotes, viewsets.ModelViewSet):
    queryset = Matiere.objects.all()
    serializer_class = MatiereSerializer
    permission_classes = [AbonnementValide, ModuleActif, permission("eleves.voir", "scolarite.parametrer")]


class CoursSerializer(serializers.ModelSerializer):
    matiere_nom = serializers.CharField(source="matiere.nom", read_only=True)
    classe_nom = serializers.CharField(source="classe.nom", read_only=True)
    enseignant_nom = serializers.CharField(source="enseignant.nom_complet", read_only=True, default="")
    lourde_effective = serializers.BooleanField(source="est_lourde", read_only=True)

    class Meta:
        model = Cours
        fields = ["id", "classe", "classe_nom", "matiere", "matiere_nom", "coefficient", "enseignant", "enseignant_nom",
                  "volume_horaire", "decoupage", "lourde", "lourde_effective"]

    def validate_enseignant(self, user):
        if user and user.role not in TYPES_ENSEIGNANTS:
            raise serializers.ValidationError("Ce compte n'est pas un enseignant.")
        return user

    def validate(self, attrs):
        volume = attrs.get("volume_horaire", getattr(self.instance, "volume_horaire", None))
        decoupage = (attrs.get("decoupage", getattr(self.instance, "decoupage", "")) or "").replace(" ", "")
        if decoupage:
            if not re.fullmatch(r"[1-4](\+[1-4])*", decoupage):
                raise serializers.ValidationError({"decoupage": "Écrivez les séances en heures, ex. 2+2+1 (4 h au plus chacune)."})
            if not volume or sum(map(int, decoupage.split("+"))) != volume:
                raise serializers.ValidationError({"decoupage": f"Les séances doivent totaliser le volume horaire ({volume or 0} h)."})
        if volume is not None and volume > 20:
            raise serializers.ValidationError({"volume_horaire": "20 h par semaine au plus."})
        attrs["decoupage"] = decoupage
        return attrs


class CoursViewSet(BaseNotes, viewsets.ModelViewSet):
    queryset = Cours.objects.select_related("classe", "matiere", "enseignant")
    serializer_class = CoursSerializer
    permission_classes = [AbonnementValide, ModuleActif, permission("eleves.voir", "scolarite.parametrer")]

    def get_queryset(self):
        qs = filtrer(super().get_queryset(), self.request.user)
        if classe := self.request.query_params.get("classe"):
            qs = qs.filter(classe=classe)
        if enseignant := self.request.query_params.get("enseignant"):
            qs = qs.filter(enseignant=enseignant)
        return qs

    @action(detail=False, methods=["get"], url_path="mes-cours",
            permission_classes=[AbonnementValide, ModuleActif, permission("notes.voir")])
    def mes_cours(self, request):
        """Cours où l'utilisateur peut saisir des notes (année active)."""
        annee = AnneeScolaire.objects.filter(active=True).first()
        qs = services.cours_saisissables(request.user, annee) if annee else Cours.objects.none()
        return Response(CoursSerializer(qs, many=True).data)


class SurveillanceSerializer(serializers.ModelSerializer):
    surveillant_nom = serializers.CharField(source="surveillant.nom_complet", read_only=True)

    class Meta:
        model = Surveillance
        fields = ["id", "classe", "surveillant", "surveillant_nom"]


class SurveillanceViewSet(BaseNotes, mixins.ListModelMixin, mixins.CreateModelMixin, mixins.DestroyModelMixin,
                          viewsets.GenericViewSet):
    queryset = Surveillance.objects.select_related("surveillant")
    serializer_class = SurveillanceSerializer
    permission_classes = [AbonnementValide, ModuleActif, permission("eleves.voir", "scolarite.parametrer")]

    def get_queryset(self):
        qs = filtrer(super().get_queryset(), self.request.user)
        if classe := self.request.query_params.get("classe"):
            qs = qs.filter(classe=classe)
        return qs


# --------------------------------------------------------------------------- #
# Évaluations et notes
# --------------------------------------------------------------------------- #
class EvaluationSerializer(serializers.ModelSerializer):
    nb_notes = serializers.IntegerField(source="notes.count", read_only=True)
    a_valider = serializers.SerializerMethodField()
    classe = serializers.IntegerField(source="cours.classe_id", read_only=True)
    classe_nom = serializers.CharField(source="cours.classe.nom", read_only=True)
    matiere_nom = serializers.CharField(source="cours.matiere.nom", read_only=True)
    enseignant_nom = serializers.SerializerMethodField()

    class Meta:
        model = Evaluation
        fields = ["id", "cours", "periode", "type", "titre", "date", "sur", "nb_notes", "a_valider", "heure_debut", "heure_fin",
                  "salle", "programme", "classe", "classe_nom", "matiere_nom", "enseignant_nom"]

    def get_enseignant_nom(self, e):
        u = e.cours.enseignant
        return u.nom_complet if u else ""

    def validate(self, attrs):
        debut = attrs.get("heure_debut", getattr(self.instance, "heure_debut", None))
        fin = attrs.get("heure_fin", getattr(self.instance, "heure_fin", None))
        if bool(debut) != bool(fin):
            raise ValidationError({"heure_fin": "Indiquez l'heure de début et l'heure de fin, ou aucune des deux."})
        if debut and fin and fin <= debut:
            raise ValidationError({"heure_fin": "L'heure de fin doit être après l'heure de début."})
        return attrs

    def get_a_valider(self, e):
        return e.notes.filter(statut=Note.Statut.A_VALIDER).count()


class EvaluationViewSet(BaseNotes, viewsets.ModelViewSet):
    queryset = Evaluation.objects.select_related("cours__classe", "cours__matiere", "cours__enseignant", "periode")
    serializer_class = EvaluationSerializer
    permission_classes = [AbonnementValide, ModuleActif, permission("notes.voir", "notes.saisir")]
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    def get_queryset(self):
        qs = filtrer(super().get_queryset(), self.request.user, "cours__classe")
        qp = self.request.query_params
        for p in ("cours", "periode", "type"):
            if v := qp.get(p):
                qs = qs.filter(**{p: v})
        if v := qp.get("classe"):
            qs = qs.filter(cours__classe=v)
        if v := qp.get("niveau"):
            qs = qs.filter(cours__classe__niveau=v)
        if v := qp.get("debut"):
            qs = qs.filter(date__gte=v)
        if v := qp.get("fin"):
            qs = qs.filter(date__lte=v)
        return qs

    def _controler(self, cours, periode):
        if not services.peut_saisir_notes(self.request.user, cours):
            raise PermissionDenied("Vous n'êtes pas affecté à ce cours.")
        if services.est_verrouille(cours.classe, periode):
            raise ValidationError({"detail": "Période verrouillée par le conseil de classe."})

    def _regles(self, cours, d, exclure=None):
        """Refuse une évaluation en conflit bloquant ; la direction peut passer outre avec « forcer »."""
        v = planification.verifier(cours, d["date"], d.get("heure_debut"), d.get("heure_fin"), d.get("type", "devoir"),
                                   d.get("periode"), exclure=exclure)
        forcer = str(self.request.data.get("forcer", "")).lower() in ("1", "true")
        if v["bloquants"] and not (forcer and self.request.user.a_permission("notes.valider")):
            raise ValidationError({"detail": v["bloquants"][0], "conflits": v})

    def perform_create(self, serializer):
        d = serializer.validated_data
        self._controler(d["cours"], d["periode"])
        self._regles(d["cours"], d)
        serializer.save(creee_par=self.request.user)

    def perform_update(self, serializer):
        self._controler(serializer.instance.cours, serializer.instance.periode)
        champs = ("date", "heure_debut", "heure_fin", "type", "periode")
        if any(c in serializer.validated_data for c in champs):
            d = {c: serializer.validated_data.get(c, getattr(serializer.instance, c)) for c in champs}
            self._regles(serializer.instance.cours, d, exclure=serializer.instance.pk)
        serializer.save()

    @action(detail=False, methods=["post"], url_path="verifier")
    def verifier(self, request):
        """Contrôle à blanc : {cours, date, heure_debut?, heure_fin?, type?, periode?, id?} → bloquants et alertes."""
        cours = get_object_or_404(filtrer(Cours.objects.select_related("classe", "matiere"), request.user, "classe"),
                                  pk=request.data.get("cours"))
        try:
            jour = date.fromisoformat(str(request.data.get("date")))
        except ValueError:
            raise ValidationError({"date": "Date invalide."})
        periode = Periode.objects.filter(pk=request.data.get("periode")).first() if request.data.get("periode") else None
        try:
            v = planification.verifier(cours, jour, request.data.get("heure_debut"), request.data.get("heure_fin"),
                                       request.data.get("type") or "devoir", periode, exclure=request.data.get("id"))
        except ValueError:
            raise ValidationError({"heure_debut": "Heure invalide (HH:MM)."})
        return Response(v)

    @action(detail=False, methods=["get"], url_path="suggestions")
    def suggestions(self, request):
        """Prochaines séances libres de la matière dans l'emploi du temps (?cours=…&semaines=3)."""
        cours = get_object_or_404(filtrer(Cours.objects.select_related("classe", "matiere"), request.user, "classe"),
                                  pk=request.query_params.get("cours"))
        semaines = min(int(request.query_params.get("semaines") or 5), 8)
        return Response(planification.suggestions(cours, semaines=semaines))

    def perform_destroy(self, instance):
        self._controler(instance.cours, instance.periode)
        if instance.notes.exists():
            raise ValidationError({"detail": "Des notes sont déjà saisies : effacez-les avant de supprimer l'évaluation."})
        instance.delete()

    @action(detail=True, methods=["get", "post"], url_path="notes",
            permission_classes=[AbonnementValide, ModuleActif, permission("notes.voir", "notes.saisir")])
    def notes(self, request, pk=None):
        evaluation = self.get_object()
        if request.method == "POST":
            n = _metier(lambda: services.enregistrer_notes(evaluation, request.data.get("notes", []), request.user))
            return Response({"modifiees": n})
        notes = {n.inscription_id: n for n in evaluation.notes.all()}
        lignes = []
        for i in Inscription.objects.filter(classe=evaluation.cours.classe, statut=Inscription.Statut.ACTIVE).select_related("eleve"):
            n = notes.get(i.pk)
            lignes.append({"inscription": i.pk, "eleve": f"{i.eleve.prenom} {i.eleve.nom}", "matricule": i.eleve.matricule,
                           "valeur": None if not n or n.valeur is None else float(n.valeur),
                           "absent": bool(n and n.absent), "statut": n.statut if n else None})
        return Response({
            "evaluation": EvaluationSerializer(evaluation).data,
            "peut_saisir": services.peut_saisir_notes(request.user, evaluation.cours)
            and not services.est_verrouille(evaluation.cours.classe, evaluation.periode),
            "peut_valider": services.peut_valider(request.user, evaluation.cours),
            "eleves": lignes,
        })

    @action(detail=True, methods=["post"], permission_classes=[AbonnementValide, ModuleActif, permission("notes.voir")])
    def valider(self, request, pk=None):
        return Response({"validees": _metier(lambda: services.valider_notes(self.get_object(), request.user))})


class JournalView(BaseNotes, APIView):
    """Intégrité du journal des notes (chaîne d'empreintes)."""

    permission_classes = [AbonnementValide, ModuleActif, permission("notes.valider")]

    def get(self, request):
        intact, rupture = services.verifier_journal()
        from .models import JournalNote

        return Response({"intact": intact, "premiere_ligne_alteree": rupture, "lignes": JournalNote.objects.count()})


# --------------------------------------------------------------------------- #
# Appel et absences
# --------------------------------------------------------------------------- #
class AppelView(APIView):
    module_requis = Module.ABSENCES
    permission_classes = [AbonnementValide, ModuleActif, permission("absences.saisir")]

    def _classe(self, request, source):
        classe = get_object_or_404(Classe, pk=source.get("classe"))
        if not services.peut_faire_l_appel(request.user, classe):
            raise PermissionDenied("Vous n'êtes pas affecté à cette classe.")
        return classe

    def get(self, request):
        classe = self._classe(request, request.query_params)
        jour = date.fromisoformat(request.query_params.get("date"))
        creneau = request.query_params.get("creneau", Absence.Creneau.MATIN)
        deja = {a.inscription_id: a for a in Absence.objects.filter(inscription__classe=classe, date=jour, creneau=creneau)}
        return Response({"classe": classe.nom, "date": jour, "creneau": creneau, "fait": bool(deja) or AppelFait.objects.filter(classe=classe, date=jour, creneau=creneau).exists(), "eleves": [
            {"inscription": i.pk, "eleve": f"{i.eleve.prenom} {i.eleve.nom}", "matricule": i.eleve.matricule,
             "etat": deja[i.pk].type if i.pk in deja else "present",
             "justifiee": deja[i.pk].justifiee if i.pk in deja else False}
            for i in Inscription.objects.filter(classe=classe, statut=Inscription.Statut.ACTIVE).select_related("eleve")
        ]})

    @transaction.atomic
    def post(self, request):
        """Enregistre l'appel : {classe, date, creneau, eleves: [{inscription, etat: present|absence|retard}]}."""
        classe = self._classe(request, request.data)
        jour = date.fromisoformat(request.data.get("date"))
        creneau = request.data.get("creneau", Absence.Creneau.MATIN)
        if creneau not in Absence.Creneau.values:
            raise ValidationError({"creneau": "Créneau inconnu."})
        if jour > date.today():
            raise ValidationError({"date": "L'appel ne se fait pas pour une date future."})
        inscrits = set(Inscription.objects.filter(classe=classe, statut=Inscription.Statut.ACTIVE).values_list("id", flat=True))
        bilan = {"absence": 0, "retard": 0}
        for e in request.data.get("eleves", []):
            insc, etat = int(e["inscription"]), e.get("etat", "present")
            if insc not in inscrits:
                raise ValidationError({"detail": f"Élève {insc} hors de cette classe."})
            if etat == "present":
                Absence.objects.filter(inscription_id=insc, date=jour, creneau=creneau).delete()
            elif etat in bilan:
                absence, _ = Absence.objects.update_or_create(inscription_id=insc, date=jour, creneau=creneau,
                                                              defaults={"type": etat, "saisie_par": request.user})
                bilan[etat] += 1
                if jour == date.today():  # parent prévenu le jour même (une seule fois par absence)
                    from django.db import transaction as tx

                    from messagerie.services import apres_absence
                    tx.on_commit(lambda a=absence: apres_absence(a))
            else:
                raise ValidationError({"detail": f"État inconnu : {etat}"})
        AppelFait.objects.update_or_create(classe=classe, date=jour, creneau=creneau, defaults={"par": request.user})
        return Response(bilan)


class AbsenceSerializer(serializers.ModelSerializer):
    eleve = serializers.CharField(source="inscription.eleve.__str__", read_only=True)
    classe = serializers.CharField(source="inscription.classe.nom", read_only=True)

    class Meta:
        model = Absence
        fields = ["id", "inscription", "eleve", "classe", "date", "creneau", "type", "justifiee", "motif"]
        read_only_fields = ["inscription", "date", "creneau", "type"]


class AbsenceViewSet(mixins.ListModelMixin, mixins.UpdateModelMixin, viewsets.GenericViewSet):
    """Liste des absences et justification (motif)."""

    module_requis = Module.ABSENCES
    queryset = Absence.objects.select_related("inscription__eleve", "inscription__classe")
    serializer_class = AbsenceSerializer
    permission_classes = [AbonnementValide, ModuleActif, permission("eleves.voir", "absences.saisir")]
    http_method_names = ["get", "patch", "head", "options"]

    def get_queryset(self):
        qs = filtrer(super().get_queryset(), self.request.user, "inscription__classe")
        for p in ("inscription", "date"):
            if v := self.request.query_params.get(p):
                qs = qs.filter(**{p: v})
        if classe := self.request.query_params.get("classe"):
            qs = qs.filter(inscription__classe=classe)
        return qs


# --------------------------------------------------------------------------- #
# Résultats, conseil de classe, bulletins
# --------------------------------------------------------------------------- #
class ResultatsView(BaseNotes, APIView):
    permission_classes = [AbonnementValide, ModuleActif, permission("notes.voir")]

    def get(self, request):
        classe = get_object_or_404(filtrer(Classe.objects.all(), request.user, "id"), pk=request.query_params.get("classe"))
        periode = get_object_or_404(Periode, pk=request.query_params.get("periode"))
        return Response(services.resultats_classe(classe, periode))


class ConseilView(BaseNotes, APIView):
    """Tenir le conseil de classe : verrouille la période et émet les bulletins signés. GET : historique."""

    permission_classes = [AbonnementValide, ModuleActif, permission("notes.voir", "notes.valider")]

    def get(self, request):
        classe = get_object_or_404(filtrer(Classe.objects.all(), request.user, "id"), pk=request.query_params.get("classe"))
        periode = get_object_or_404(Periode, pk=request.query_params.get("periode"))
        return Response(services.historique_conseils(classe, periode))

    def post(self, request):
        classe = get_object_or_404(Classe, pk=request.data.get("classe"))
        periode = get_object_or_404(Periode, pk=request.data.get("periode"))
        n = _metier(lambda: services.tenir_conseil(classe, periode, request.user, request.tenant.nom))
        return Response({"bulletins": n}, status=status.HTTP_201_CREATED)


class ReouvertureView(BaseNotes, APIView):
    """Rouvrir un conseil tenu : {classe, periode, motif}. Les bulletins émis sont annulés, pas effacés."""

    permission_classes = [AbonnementValide, ModuleActif, permission("conseils.rouvrir")]

    def post(self, request):
        classe = get_object_or_404(Classe, pk=request.data.get("classe"))
        periode = get_object_or_404(Periode, pk=request.data.get("periode"))
        n = _metier(lambda: services.rouvrir_conseil(classe, periode, request.user, request.data.get("motif")))
        return Response({"bulletins_annules": n})


class BulletinSerializer(serializers.ModelSerializer):
    class Meta:
        model = Bulletin
        fields = ["id", "inscription", "periode", "contenu", "empreinte", "code", "emis_le", "annule_le", "motif_annulation"]


class BulletinViewSet(BaseNotes, mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    queryset = Bulletin.objects.all()
    serializer_class = BulletinSerializer
    permission_classes = [AbonnementValide, ModuleActif, permission("notes.voir")]

    def get_queryset(self):
        qs = filtrer(super().get_queryset(), self.request.user, "inscription__classe")
        if self.action == "list" and self.request.query_params.get("annules") != "1":
            qs = qs.filter(annule_le__isnull=True)  # par défaut : les bulletins en vigueur
        for p in ("periode", "inscription"):
            if v := self.request.query_params.get(p):
                qs = qs.filter(**{p: v})
        if classe := self.request.query_params.get("classe"):
            qs = qs.filter(inscription__classe=classe)
        return qs


class VerificationView(APIView):
    """Page publique du QR code : confirme qu'un bulletin a bien été émis par l'école et n'a pas été modifié."""

    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_scope = "verification"

    def get(self, request, code):
        b = Bulletin.objects.filter(code=code).select_related("periode").first()
        if not b:
            return Response({"authentique": False, "detail": "Aucun bulletin ne correspond à ce code."}, status=404)
        c = b.contenu
        return Response({
            "authentique": services.signature_valide(b),
            # Annulé après réouverture du conseil : authentique (bien émis par l'école) mais plus en vigueur.
            # Le motif reste interne à l'école.
            "en_vigueur": b.annule_le is None, "annule_le": b.annule_le, "remplace": b.remplace_par_id is not None,
            "ecole": c["ecole"], "eleve": c["eleve"], "classe": c["classe"], "periode": c["periode"], "annee": c["annee"],
            "moyenne": c["moyenne"], "bareme": c["bareme"], "rang": c["rang"], "effectif": c["effectif"],
            "mention": c["mention"], "emis_le": b.emis_le, "empreinte": b.empreinte,
            "cle_publique": services.cle_publique_b64(),
        })


# --------------------------------------------------------------------------- #
# Planificateur des compositions
# --------------------------------------------------------------------------- #
class DemandeCompositionsSerializer(serializers.Serializer):
    periode = serializers.PrimaryKeyRelatedField(queryset=Periode.objects.all())
    classes = serializers.PrimaryKeyRelatedField(queryset=Classe.objects.all(), many=True, required=False)
    niveaux = serializers.ListField(child=serializers.CharField(), required=False)
    debut = serializers.DateField()
    fin = serializers.DateField()
    plages = serializers.ListField(child=serializers.ListField(child=serializers.TimeField(), min_length=2, max_length=2),
                                   min_length=1, max_length=6)
    max_par_jour = serializers.IntegerField(min_value=1, max_value=4, default=2)
    communes = serializers.BooleanField(default=True)
    samedi = serializers.BooleanField(default=False)
    simultanees_max = serializers.IntegerField(min_value=1, required=False, allow_null=True)
    durees = serializers.DictField(child=serializers.IntegerField(min_value=30, max_value=300), required=False)
    jours_exclus = serializers.ListField(child=serializers.DateField(), required=False)

    def validate(self, a):
        if a["fin"] < a["debut"]:
            raise ValidationError({"fin": "La fin doit suivre le début."})
        if (a["fin"] - a["debut"]).days > 31:
            raise ValidationError({"fin": "Trois à dix jours suffisent d'habitude ; 31 jours au plus."})
        for d, f in a["plages"]:
            if f <= d:
                raise ValidationError({"plages": "Chaque plage doit finir après son début."})
        classes = list(a.get("classes") or [])
        if a.get("niveaux"):
            classes += list(Classe.objects.filter(annee=a["periode"].annee, niveau__in=a["niveaux"]))
        if not classes:
            classes = list(Classe.objects.filter(annee=a["periode"].annee))
        a["classes"] = sorted({c.pk: c for c in classes}.values(), key=lambda c: (c.niveau, c.nom))
        return a


class PlanificationCompositionsView(BaseNotes, APIView):
    """POST : calcule une proposition de calendrier des compositions (rien n'est enregistré)."""

    permission_classes = [AbonnementValide, ModuleActif, permission("notes.valider", "notes.valider")]

    def post(self, request):
        s = DemandeCompositionsSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        demande = planification.Demande(
            periode=d["periode"], classes=d["classes"], debut=d["debut"], fin=d["fin"],
            plages=[tuple(p) for p in d["plages"]], max_par_jour=d["max_par_jour"], communes=d["communes"],
            samedi=d["samedi"], simultanees_max=d.get("simultanees_max"), durees=d.get("durees") or {},
            jours_exclus=d.get("jours_exclus") or [])
        return Response(planification.planifier(demande))


class AppliquerCompositionsView(BaseNotes, APIView):
    """POST {periode, epreuves, titre?} : crée les compositions proposées (remplace celles encore sans notes)."""

    permission_classes = [AbonnementValide, ModuleActif, permission("notes.valider", "notes.valider")]

    def post(self, request):
        periode = get_object_or_404(Periode, pk=request.data.get("periode"))
        epreuves = request.data.get("epreuves") or []
        if not isinstance(epreuves, list) or not epreuves:
            raise ValidationError({"epreuves": "Aucune épreuve à enregistrer."})
        try:
            for e in epreuves:
                if not (periode.debut <= date.fromisoformat(str(e["date"])) <= periode.fin):
                    raise ValidationError({"detail": f"{e['matiere']} : date hors du {periode.nom}."})
            n = planification.appliquer(periode, epreuves, request.user, request.data.get("titre") or None)
        except (KeyError, TypeError, ValueError):
            raise ValidationError({"epreuves": "Proposition illisible : relancez le calcul."})
        from comptes.securite import journaliser
        journaliser(request, "compositions.planifiees", objet=periode.nom, nombre=n)
        return Response({"crees": n}, status=status.HTTP_201_CREATED)
