"""Préinscriptions : page publique (sans compte) et traitement par le secrétariat."""
import secrets
from datetime import date, timedelta

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from comptes.permissions import AbonnementValide, permission
from comptes.securite import journaliser
from scolarite import services as scolarite
from scolarite.models import Classe, Eleve, LienResponsable

from .models import Candidature, ReglagesAdmissions

ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # sans 0/O ni 1/I : le code se dicte au téléphone
TRAITER = [permission("admissions.traiter"), AbonnementValide]


def _niveaux(reglages):
    if reglages.niveaux:
        return list(reglages.niveaux)
    vus = []
    for n in Classe.objects.filter(annee__active=True).exclude(niveau="").values_list("niveau", flat=True):
        if n not in vus:
            vus.append(n)
    return vus


def _texte(d, cle, maxi, obligatoire=False, libelle=""):
    v = " ".join(str(d.get(cle) or "").split())[:maxi]
    if obligatoire and not v:
        raise ValidationError({"detail": f"Indiquez {libelle}."})
    return v


def candidature_json(c, interne=True):
    d = {"code": c.code, "prenom": c.prenom, "nom": c.nom, "niveau": c.niveau, "statut": c.statut,
         "statut_libelle": c.get_statut_display(), "reponse": c.reponse, "cree_le": c.cree_le}
    if interne:
        d.update({"id": c.pk, "sexe": c.sexe, "date_naissance": c.date_naissance, "ecole_origine": c.ecole_origine,
                  "parent_nom": c.parent_nom, "parent_lien": c.parent_lien, "parent_telephone": c.parent_telephone,
                  "parent_email": c.parent_email, "message": c.message, "note": c.note, "eleve": c.eleve_id,
                  "traitee_par": c.traitee_par.nom_complet if c.traitee_par else "", "traitee_le": c.traitee_le})
    return d


class AdmissionPubliqueView(APIView):
    """Sans connexion, sur l'adresse de l'école. GET : ce que la page affiche ; POST : dépôt d'une demande → {code}."""

    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_scope = "admission"

    def get(self, request):
        r = ReglagesAdmissions.actuels()
        return Response({"ecole": request.tenant.nom, "ville": request.tenant.ville, "ouvertes": r.ouvertes,
                         "message": r.message, "niveaux": _niveaux(r) if r.ouvertes else []})

    def post(self, request):
        r = ReglagesAdmissions.actuels()
        if not r.ouvertes:
            raise ValidationError({"detail": "Les préinscriptions ne sont pas ouvertes pour le moment. Contactez le secrétariat."})
        d = request.data
        niveau = _texte(d, "niveau", 30, True, "la classe demandée")
        if niveau not in _niveaux(r):
            raise ValidationError({"detail": "Ce niveau n'est pas proposé par l'école."})
        sexe = d.get("sexe")
        if sexe not in Eleve.Sexe.values:
            raise ValidationError({"detail": "Indiquez si l'enfant est une fille ou un garçon."})
        naissance = None
        if d.get("date_naissance"):
            try:
                naissance = date.fromisoformat(str(d["date_naissance"])[:10])
            except ValueError:
                raise ValidationError({"detail": "Date de naissance invalide."})
            if not date(1990, 1, 1) <= naissance <= timezone.localdate():
                raise ValidationError({"detail": "Date de naissance invalide."})
        telephone = "".join(c for c in str(d.get("parent_telephone") or "") if c.isdigit() or c == "+")
        if len(telephone.lstrip("+")) < 7:
            raise ValidationError({"detail": "Indiquez un numéro de téléphone où l'école peut vous joindre."})
        lien = d.get("parent_lien") if d.get("parent_lien") in LienResponsable.Lien.values else "tuteur"
        prenom, nom = _texte(d, "prenom", 80, True, "le prénom de l'enfant"), _texte(d, "nom", 80, True, "le nom de l'enfant")
        # Deux envois du même formulaire (double clic, page rechargée) ne font qu'une demande
        hier = timezone.now() - timedelta(days=1)
        for c in Candidature.objects.filter(prenom__iexact=prenom, nom__iexact=nom, niveau=niveau, cree_le__gte=hier):
            if c.parent_telephone == telephone:
                return Response({"code": c.code, "deja": True}, status=200)
        while True:
            code = "".join(secrets.choice(ALPHABET) for _ in range(8))
            if not Candidature.objects.filter(code=code).exists():
                break
        Candidature.objects.create(
            code=code, prenom=prenom, nom=nom, sexe=sexe, date_naissance=naissance, niveau=niveau,
            ecole_origine=_texte(d, "ecole_origine", 120), parent_nom=_texte(d, "parent_nom", 120, True, "votre nom"),
            parent_lien=lien, parent_telephone=telephone, parent_email=_texte(d, "parent_email", 120),
            message=_texte(d, "message", 500))
        return Response({"code": code}, status=201)


class SuiviAdmissionView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_scope = "verification"

    def post(self, request):
        code = "".join(str(request.data.get("code") or "").upper().split()).replace("-", "")
        c = Candidature.objects.filter(code=code).first() if code else None
        if c is None:
            raise ValidationError({"detail": "Code de suivi inconnu. Vérifiez chaque caractère."})
        return Response(candidature_json(c, interne=False))


class CandidaturesView(APIView):
    permission_classes = TRAITER

    def get(self, request):
        r = ReglagesAdmissions.actuels()
        qs = Candidature.objects.select_related("traitee_par")
        compte = {s: 0 for s in Candidature.Statut.values}
        for s in qs.values_list("statut", flat=True):
            compte[s] += 1
        if request.query_params.get("statut"):
            qs = qs.filter(statut=request.query_params["statut"])
        return Response({"reglages": {"ouvertes": r.ouvertes, "message": r.message, "niveaux": r.niveaux, "niveaux_proposes": _niveaux(r)},
                         "compte": compte, "candidatures": [candidature_json(c) for c in qs[:300]]})

    def put(self, request):
        r = ReglagesAdmissions.actuels()
        if "ouvertes" in request.data:
            r.ouvertes = bool(request.data["ouvertes"])
        if "message" in request.data:
            r.message = _texte(request.data, "message", 300)
        if "niveaux" in request.data:
            r.niveaux = [str(n).strip()[:30] for n in (request.data["niveaux"] or []) if str(n).strip()][:30]
        r.save()
        journaliser(request, "admissions.reglages", objet="Préinscriptions", ouvertes=r.ouvertes)
        return self.get(request)


class CandidatureView(APIView):
    permission_classes = TRAITER

    def patch(self, request, pk):
        c = get_object_or_404(Candidature, pk=pk)
        statut = request.data.get("statut")
        if statut:
            if statut not in Candidature.Statut.values or statut == Candidature.Statut.INSCRITE:
                raise ValidationError({"detail": "Statut invalide."})
            if c.statut == Candidature.Statut.INSCRITE:
                raise ValidationError({"detail": "Le dossier élève est déjà créé."})
            c.statut = statut
        for champ in ("note", "reponse"):
            if champ in request.data:
                setattr(c, champ, _texte(request.data, champ, 300))
        c.traitee_par, c.traitee_le = request.user, timezone.now()
        c.save()
        return Response(candidature_json(c))

    @transaction.atomic
    def post(self, request, pk):
        """Crée le dossier de l'élève et de son parent à partir de la demande. Reste à l'inscrire dans une classe."""
        if not request.user.a_permission("eleves.gerer"):
            raise ValidationError({"detail": "Créer un dossier élève demande le droit « Créer et modifier les élèves »."})
        c = get_object_or_404(Candidature.objects.select_for_update(), pk=pk)
        if c.eleve_id:
            raise ValidationError({"detail": "Le dossier élève est déjà créé."})
        if c.statut == Candidature.Statut.REFUSEE:
            raise ValidationError({"detail": "Cette demande est refusée."})
        eleve = Eleve.objects.create(matricule=scolarite.matricule_suivant(), prenom=c.prenom, nom=c.nom, sexe=c.sexe,
                                     date_naissance=c.date_naissance, ancien_etablissement=c.ecole_origine,
                                     date_entree=timezone.localdate(), telephone_parent=c.parent_telephone)
        morceaux = c.parent_nom.split()
        try:
            scolarite.rattacher(eleve, {"prenom": " ".join(morceaux[:-1]), "nom": morceaux[-1], "telephone": c.parent_telephone,
                                        "email": c.parent_email, "lien": c.parent_lien, "contact_principal": True}, acces_permis=False)
        except DjangoValidationError:  # le dossier de l'élève prime ; le parent se complète sur sa fiche
            pass
        c.eleve, c.statut, c.traitee_par, c.traitee_le = eleve, Candidature.Statut.INSCRITE, request.user, timezone.now()
        c.save()
        journaliser(request, "admissions.dossier", objet=str(eleve), candidature=c.code)
        return Response({**candidature_json(c), "eleve": eleve.pk}, status=201)
