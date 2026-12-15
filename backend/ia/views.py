from django.shortcuts import get_object_or_404
from rest_framework.exceptions import APIException, PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from clients.models import Module
from comptes.permissions import un_des, AbonnementValide, ModuleActif, permission
from scolarite.models import Classe, Inscription
from scolarite.perimetre import classe_visible

from . import analyses, appreciations, assistant, claude, photo
from .models import ReglagesIA


class Indisponible(APIException):
    status_code = 503
    default_code = "ia_indisponible"


def _ia(fn):
    try:
        return fn()
    except claude.IAIndisponible as e:
        raise Indisponible(str(e))


class EtatIAView(APIView):
    """GET : IA configurée / active / consommation du mois. PATCH {active, quota_mensuel} (direction)."""

    permission_classes = [AbonnementValide, IsAuthenticated]

    def get(self, request):
        return Response(claude.etat())

    def patch(self, request):
        if not request.user.a_permission("utilisateurs.gerer"):
            raise PermissionDenied()
        r = ReglagesIA.actuels()
        if "active" in request.data:
            r.active = bool(request.data["active"])
        if "quota_mensuel" in request.data:
            r.quota_mensuel = max(0, int(request.data["quota_mensuel"]))
        r.save()
        return Response(claude.etat())


class AppreciationsView(APIView):
    """
    GET ?classe=&periode= : élèves, résultats et appréciations enregistrées.
    POST {classe, periode, ia, ecraser} : propose les appréciations de toute la classe (règles ou IA).
    PUT {inscription, periode, texte} : enregistre l'appréciation relue d'un élève.
    """

    module_requis = Module.NOTES
    permission_classes = [AbonnementValide, ModuleActif, permission("notes.voir", "notes.valider")]

    def _contexte(self, classe_id, periode_id):
        from pedagogie.models import Periode
        from pedagogie.services import est_verrouille
        classe = get_object_or_404(Classe, pk=classe_id)
        if not classe_visible(self.request.user, classe):
            raise PermissionDenied()
        periode = get_object_or_404(Periode, pk=periode_id)
        return classe, periode, est_verrouille(classe, periode)

    def get(self, request):
        from pedagogie.models import Appreciation
        from pedagogie.services import resultats_classe
        classe, periode, verrou = self._contexte(request.query_params.get("classe"), request.query_params.get("periode"))
        res = resultats_classe(classe, periode)
        app = {a.inscription_id: a for a in Appreciation.objects.filter(periode=periode, inscription__classe=classe)}
        return Response({"verrouille": verrou, "bareme": res["bareme"], "ia": claude.etat(), "eleves": [
            {"inscription": r["inscription"], "eleve": r["eleve"], "moyenne": r["moyenne"], "rang": r["rang"],
             "absences": r["absences"], "texte": app[r["inscription"]].texte if r["inscription"] in app else "",
             "source": app[r["inscription"]].source if r["inscription"] in app else None} for r in res["eleves"]]})

    def post(self, request):
        from pedagogie.models import Appreciation
        classe, periode, verrou = self._contexte(request.data.get("classe"), request.data.get("periode"))
        if verrou:
            raise ValidationError({"detail": "Le conseil de classe est tenu : rouvrez-le pour modifier les appréciations."})
        textes, source = _ia(lambda: appreciations.proposer(classe, periode, avec_ia=bool(request.data.get("ia")),
                                                            utilisateur=request.user))
        ecraser = bool(request.data.get("ecraser"))
        manuelles = set(Appreciation.objects.filter(periode=periode, inscription__classe=classe,
                                                    source=Appreciation.Source.MANUELLE).values_list("inscription_id", flat=True))
        n = 0
        for insc, texte in textes.items():
            if insc in manuelles and not ecraser:
                continue
            Appreciation.objects.update_or_create(inscription_id=insc, periode=periode,
                                                  defaults={"texte": texte, "source": source, "auteur": request.user})
            n += 1
        return Response({"proposees": n, "source": source, "conservees": len(manuelles) if not ecraser else 0})

    def put(self, request):
        from pedagogie.models import Appreciation
        insc = get_object_or_404(Inscription.objects.select_related("classe"), pk=request.data.get("inscription"))
        _, periode, verrou = self._contexte(insc.classe_id, request.data.get("periode"))
        if verrou:
            raise ValidationError({"detail": "Le conseil de classe est tenu : rouvrez-le pour modifier les appréciations."})
        texte = (request.data.get("texte") or "").strip()[:400]
        if not texte:
            Appreciation.objects.filter(inscription=insc, periode=periode).delete()
            return Response({"texte": "", "source": None})
        a, _ = Appreciation.objects.update_or_create(inscription=insc, periode=periode, defaults={
            "texte": texte, "source": Appreciation.Source.MANUELLE, "auteur": request.user})
        return Response({"texte": a.texte, "source": a.source})


class DecrochageView(APIView):
    permission_classes = [AbonnementValide, permission("notes.voir")]

    def get(self, request):
        return Response(analyses.decrochage(request.user))


class TresorerieView(APIView):
    permission_classes = [AbonnementValide, permission("frais.rapports")]

    def get(self, request):
        return Response(analyses.tresorerie())


class NotesPhotoView(APIView):
    """POST multipart {photo, evaluation} → propositions de notes à vérifier (rien n'est enregistré)."""

    module_requis = Module.NOTES
    permission_classes = [AbonnementValide, ModuleActif, permission("notes.saisir")]

    def post(self, request):
        from pedagogie.models import Evaluation
        from pedagogie.services import peut_saisir_notes
        ev = get_object_or_404(Evaluation.objects.select_related("cours__classe"), pk=request.data.get("evaluation"))
        if not peut_saisir_notes(request.user, ev.cours):
            raise PermissionDenied("Vous ne saisissez pas les notes de ce cours.")
        f = request.FILES.get("photo") or request.FILES.get("fichier")
        if not f:
            raise ValidationError({"detail": "Joignez la photo de la liste de notes."})
        inscriptions = list(Inscription.objects.filter(classe=ev.cours.classe, statut=Inscription.Statut.ACTIVE).select_related("eleve"))
        return Response(_ia(lambda: photo.lire(f, ev, inscriptions, request.user)))


class AssistantView(APIView):
    """POST {question} → {reponse, actions} à partir des chiffres anonymisés de l'école."""

    permission_classes = [AbonnementValide, un_des("pilotage.voir", "journal.voir")]
    throttle_scope = "ia"

    def post(self, request):
        return Response(_ia(lambda: assistant.repondre(request.data.get("question"), request.user)))
