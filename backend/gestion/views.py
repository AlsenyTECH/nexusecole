"""API des dépenses, des fournisseurs, de la petite caisse et de la trésorerie."""
import base64
import binascii
from datetime import date

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Sum
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import BasePermission
from rest_framework.response import Response
from rest_framework.views import APIView

from comptes.permissions import AbonnementValide, permission
from comptes.securite import journaliser
from scolarite.models import AnneeScolaire

from . import services
from .models import ApproPetiteCaisse, Depense, Fournisseur, ReglagesGestion

SIGNATURES_IMAGES = {b"\xff\xd8\xff": "image/jpeg", b"\x89PNG": "image/png", b"RIFF": "image/webp"}
POIDS_MAX = 900_000


def metier(fn):
    try:
        return fn()
    except DjangoValidationError as e:
        raise ValidationError({"detail": e.messages[0] if e.messages else str(e)})


def un_des(*codes):
    class _UnDes(BasePermission):
        message = "Vous n'avez pas le droit d'effectuer cette action."

        def has_permission(self, request, view):
            u = request.user
            return bool(u and u.is_authenticated and any(u.a_permission(c) for c in codes))

    return _UnDes


def image(donnees):
    """data:image/…;base64,… → (octets, type MIME) ; (None, "") si rien n'est fourni."""
    if not donnees:
        return None, ""
    try:
        octets = base64.b64decode(str(donnees).split(",", 1)[-1], validate=True)
    except (binascii.Error, ValueError):
        raise ValidationError({"detail": "Image illisible."})
    if len(octets) > POIDS_MAX:
        raise ValidationError({"detail": "Photo trop lourde : reprenez-la, elle sera réduite automatiquement."})
    mime = next((t for sig, t in SIGNATURES_IMAGES.items() if octets.startswith(sig)), None)
    if mime is None:
        raise ValidationError({"detail": "Format accepté : JPEG, PNG ou WebP."})
    return octets, mime


def nom(u):
    return (f"{u.prenom} {u.nom}".strip() or u.email) if u else ""


def depense_json(d):
    return {
        "id": d.pk, "date": d.date, "libelle": d.libelle, "categorie": d.categorie, "categorie_libelle": d.get_categorie_display(),
        "montant": d.montant, "fournisseur": d.fournisseur.nom if d.fournisseur_id else "", "moyen": d.moyen,
        "moyen_libelle": d.get_moyen_display(), "reference": d.reference, "note": d.note,
        "justificatif": bool(d.justificatif_mime), "lue_par_ia": d.lue_par_ia, "statut": d.statut,
        "saisie_par": nom(d.saisie_par), "saisie_par_id": d.saisie_par_id, "decidee_par": nom(d.decidee_par),
        "motif_refus": d.motif_refus, "paie": hasattr(d, "bulletin"),
    }


def periode(request):
    """?mois=AAAA-MM → (premier jour, premier jour du mois suivant) ; par défaut le mois en cours."""
    brut = request.query_params.get("mois") or timezone.localdate().strftime("%Y-%m")
    try:
        debut = date.fromisoformat(f"{brut}-01")
    except ValueError:
        raise ValidationError({"detail": "Mois invalide (AAAA-MM)."})
    return debut, date(debut.year + 1, 1, 1) if debut.month == 12 else date(debut.year, debut.month + 1, 1)


VOIR = un_des("depenses.saisir", "depenses.valider", "tresorerie.voir")


class DepensesView(APIView):
    def get_permissions(self):
        return [AbonnementValide(), (VOIR if self.request.method == "GET" else permission("depenses.saisir"))()]

    def get(self, request):
        debut, fin = periode(request)
        qs = Depense.objects.select_related("fournisseur", "saisie_par", "decidee_par", "bulletin").defer("justificatif")
        if request.query_params.get("statut") == "attente":
            qs = qs.filter(statut=Depense.Statut.ATTENTE)
        else:
            qs = qs.filter(date__gte=debut, date__lt=fin)
            if c := request.query_params.get("categorie"):
                qs = qs.filter(categorie=c)
        # Qui ne fait que saisir ne voit que ses propres dépenses
        if not (request.user.a_permission("depenses.valider") or request.user.a_permission("tresorerie.voir")):
            qs = qs.filter(saisie_par=request.user)
        lignes = [depense_json(d) for d in qs[:500]]
        reglages = ReglagesGestion.actuels()
        return Response({
            "depenses": lignes, "total": sum(l["montant"] for l in lignes if l["statut"] == "validee"),
            "a_valider": Depense.objects.filter(statut=Depense.Statut.ATTENTE).count(),
            "seuil_validation": reglages.seuil_validation, "plafond_petite_caisse": reglages.plafond_petite_caisse,
            "petite_caisse": services.solde_petite_caisse(),
            "categories": [{"code": v, "libelle": l} for v, l in Depense.Categorie.choices],
            "moyens": [{"code": v, "libelle": l} for v, l in Depense.Moyen.choices],
            "fournisseurs": list(Fournisseur.objects.filter(actif=True).values_list("nom", flat=True)),
        })

    def post(self, request):
        d = metier(lambda: services.enregistrer(request.user, request.data, image(request.data.get("justificatif"))))
        journaliser(request, "depense.saisie", objet=d, montant=d.montant, statut=d.statut)
        return Response(depense_json(d), status=201)


class DepenseView(APIView):
    def get_permissions(self):
        return [AbonnementValide(), (VOIR if self.request.method == "GET" else un_des("depenses.saisir", "depenses.valider"))()]

    def get(self, request, pk):
        """Le justificatif (photo de la facture)."""
        d = get_object_or_404(Depense, pk=pk)
        if not d.justificatif:
            raise ValidationError({"detail": "Aucun justificatif joint."})
        return Response({"image": f"data:{d.justificatif_mime};base64,{base64.b64encode(bytes(d.justificatif)).decode()}"})

    def post(self, request, pk):
        """Validation ou refus par une seconde personne : {accepter, motif}."""
        if not request.user.a_permission("depenses.valider"):
            raise PermissionDenied("Vous n'avez pas le droit de valider les dépenses.")
        d = get_object_or_404(Depense, pk=pk)
        d = metier(lambda: services.decider(d, request.user, bool(request.data.get("accepter")), request.data.get("motif")))
        journaliser(request, "depense.validee" if d.statut == "validee" else "depense.refusee", objet=d, montant=d.montant)
        return Response(depense_json(d))

    def delete(self, request, pk):
        """Retrait : son auteur tant qu'elle attend, sinon une personne habilitée à valider. Toujours journalisé."""
        d = get_object_or_404(Depense, pk=pk)
        peut_valider = request.user.a_permission("depenses.valider")
        if not peut_valider and not (d.saisie_par_id == request.user.pk and d.statut == Depense.Statut.ATTENTE):
            raise PermissionDenied("Seule une personne habilitée à valider peut retirer une dépense déjà comptée.")
        if hasattr(d, "bulletin"):
            raise ValidationError({"detail": "Cette dépense est le versement d'un bulletin de paie : elle ne se retire pas."})
        journaliser(request, "depense.supprimee", objet=d, montant=d.montant, libelle=d.libelle, date=str(d.date))
        d.delete()
        return Response(status=204)


class LectureFactureView(APIView):
    """POST {image} → champs proposés par l'IA (à relire). 503 si l'IA n'est pas disponible."""

    permission_classes = [AbonnementValide, permission("depenses.saisir")]

    def post(self, request):
        from ia.claude import IAIndisponible

        octets, mime = image(request.data.get("image"))
        if octets is None:
            raise ValidationError({"detail": "Joignez la photo de la facture."})
        try:
            return Response(services.lire_facture(octets, mime, request.user))
        except IAIndisponible as e:
            return Response({"detail": str(e)}, status=503)


class PetiteCaisseView(APIView):
    def get_permissions(self):
        return [AbonnementValide(), (VOIR if self.request.method == "GET" else permission("depenses.valider"))()]

    def get(self, request):
        reglages = ReglagesGestion.actuels()
        solde = services.solde_petite_caisse()
        sorties = Depense.objects.filter(moyen=Depense.Moyen.PETITE_CAISSE, statut=Depense.Statut.VALIDEE) \
            .select_related("saisie_par").defer("justificatif")[:30]
        mouvements = [{"date": a.date, "libelle": a.note or "Approvisionnement", "montant": a.montant, "par": nom(a.par)}
                      for a in ApproPetiteCaisse.objects.select_related("par")[:30]]
        mouvements += [{"date": d.date, "libelle": d.libelle, "montant": -d.montant, "par": nom(d.saisie_par)} for d in sorties]
        mouvements.sort(key=lambda m: m["date"], reverse=True)
        return Response({"solde": solde, "plafond": reglages.plafond_petite_caisse, "alerte": solde < reglages.alerte_petite_caisse,
                         "mouvements": mouvements[:40]})

    def post(self, request):
        try:
            montant = int(request.data.get("montant") or 0)
        except (TypeError, ValueError):
            montant = 0
        if montant <= 0:
            raise ValidationError({"detail": "Indiquez le montant remis à la petite caisse."})
        a = ApproPetiteCaisse.objects.create(montant=montant, note=(request.data.get("note") or "").strip()[:200], par=request.user)
        journaliser(request, "petite_caisse.appro", objet=a, montant=montant)
        return Response({"solde": services.solde_petite_caisse()}, status=201)


class ReglagesGestionView(APIView):
    permission_classes = [AbonnementValide, permission("depenses.valider")]
    CHAMPS = ("seuil_validation", "plafond_petite_caisse", "alerte_petite_caisse")

    def get(self, request):
        r = ReglagesGestion.actuels()
        return Response({c: getattr(r, c) for c in self.CHAMPS})

    def put(self, request):
        r = ReglagesGestion.actuels()
        for c in self.CHAMPS:
            if c in request.data:
                try:
                    v = int(request.data[c])
                except (TypeError, ValueError):
                    raise ValidationError({"detail": "Montant invalide."})
                if not 0 <= v <= 100_000_000:
                    raise ValidationError({"detail": "Montant invalide."})
                setattr(r, c, v)
        r.save()
        journaliser(request, "depenses.reglages", **{c: getattr(r, c) for c in self.CHAMPS})
        return self.get(request)


class TresorerieView(APIView):
    """Ce qui entre et ce qui sort sur l'année scolaire en cours."""

    permission_classes = [AbonnementValide, permission("tresorerie.voir")]

    def get(self, request):
        annee = AnneeScolaire.objects.filter(active=True).first()
        jour = timezone.localdate()
        debut, fin = (annee.debut, annee.fin) if annee else (date(jour.year, 1, 1), date(jour.year, 12, 31))
        # Les encaissements commencent souvent avant la rentrée (inscriptions) : on remonte de trois mois
        debut = date(debut.year, debut.month - 3, 1) if debut.month > 3 else date(debut.year - 1, debut.month + 9, 1)
        donnees = services.tresorerie(debut, fin)
        donnees["annee"] = annee.libelle if annee else str(jour.year)
        return Response(donnees)
