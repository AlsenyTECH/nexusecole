"""API de la vie scolaire : sorties, santé, discipline, signalements anonymes."""
import base64
import binascii
from datetime import date

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Q, Sum
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import AllowAny, BasePermission
from rest_framework.response import Response
from rest_framework.views import APIView

from comptes.models import Role
from comptes.permissions import AbonnementValide, permission
from comptes.securite import journaliser
from scolarite.models import AnneeScolaire, Eleve, Inscription
from scolarite.perimetre import filtrer

from . import services
from .models import CodeSortie, DossierSante, Fait, PersonneAutorisee, Remise, Signalement, VisiteInfirmerie

SIGNATURES_IMAGES = {b"\xff\xd8\xff": "image/jpeg", b"\x89PNG": "image/png", b"RIFF": "image/webp"}


def _metier(fn):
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


def _jour(valeur, defaut=None):
    if not valeur:
        return defaut or timezone.localdate()
    try:
        return date.fromisoformat(str(valeur))
    except ValueError:
        raise ValidationError({"detail": "Date invalide."})


def _image(donnees):
    """data:image/…;base64,… → (octets, type MIME) ; (None, "") si rien n'est fourni."""
    if not donnees:
        return None, ""
    try:
        octets = base64.b64decode(str(donnees).split(",", 1)[-1], validate=True)
    except (binascii.Error, ValueError):
        raise ValidationError({"photo": "Image illisible."})
    if len(octets) > 300_000:
        raise ValidationError({"photo": "Image trop lourde (300 Ko maximum)."})
    mime = next((t for sig, t in SIGNATURES_IMAGES.items() if octets.startswith(sig)), None)
    if mime is None:
        raise ValidationError({"photo": "Format accepté : JPEG, PNG ou WebP."})
    return octets, mime


def _data_url(octets, mime):
    return f"data:{mime};base64,{base64.b64encode(bytes(octets)).decode()}" if octets else None


def _photo_eleve(eleve):
    from carte.models import PhotoEleve
    p = PhotoEleve.objects.filter(eleve=eleve).first()
    return _data_url(p.image, p.type_mime) if p else None


def personne_json(p, complet=True):
    d = {"id": p.pk, "nom": p.nom, "lien": p.lien, "valable_jusqu": p.valable_jusqu, "active": p.active, "valable": p.valable,
         "photo": _data_url(p.photo, p.photo_mime)}
    if complet:
        d.update(telephone=p.telephone, piece=p.piece)
    return d


def remise_json(r):
    return {"id": r.pk, "eleve": r.eleve_id, "eleve_nom": f"{r.eleve.prenom} {r.eleve.nom}",
            "classe": r.eleve.classe.nom if r.eleve.classe_id else None, "mode": r.mode, "mode_libelle": r.get_mode_display(),
            "remis_a": r.remis_a, "lien": r.lien, "observation": r.observation, "par_nom": r.par.nom_complet, "le": r.le}


# --------------------------------------------------------------------------- #
# Sorties
# --------------------------------------------------------------------------- #
def fiche_sortie(eleve):
    aujourd_hui = timezone.localdate()
    autorises, interdits = [], []
    for l in eleve.liens.select_related("responsable"):
        (autorises if l.peut_recuperer else interdits).append(
            {"responsable": l.responsable_id, "nom": str(l.responsable), "lien": l.get_lien_display(),
             "telephone": l.responsable.telephone, "principal": l.contact_principal})
    return {
        "eleve": {"id": eleve.pk, "prenom": eleve.prenom, "nom": eleve.nom, "matricule": eleve.matricule, "sexe": eleve.sexe,
                  "classe": eleve.classe.nom if eleve.classe_id else None, "photo": _photo_eleve(eleve), "actif": eleve.actif},
        "sortie_autonome": eleve.sortie_autonome,
        "alerte_sante": services.alerte_sante(eleve),
        "responsables": autorises,
        "interdits": interdits,
        "personnes": [personne_json(p) for p in eleve.personnes_autorisees.all() if p.valable],
        "codes_en_attente": CodeSortie.objects.filter(eleve=eleve, jour=aujourd_hui, utilise_le__isnull=True,
                                                      annule_le__isnull=True).count(),
        "remises_du_jour": [remise_json(r) for r in eleve.remises.filter(le__date=aujourd_hui).select_related("par", "eleve__classe")],
    }


class BaseSorties(APIView):
    permission_classes = [AbonnementValide, permission("sorties.controler")]


class RechercheSortieView(BaseSorties):
    """GET ?q= : au portail, on cherche parmi tous les élèves présents dans l'école (pas seulement ses classes)."""

    def get(self, request):
        q = (request.query_params.get("q") or "").strip()
        if len(q) < 2:
            return Response([])
        qs = Eleve.objects.filter(actif=True).select_related("classe")
        for mot in q.split()[:3]:
            qs = qs.filter(Q(nom__icontains=mot) | Q(prenom__icontains=mot) | Q(matricule__icontains=mot))
        return Response([{"id": e.pk, "prenom": e.prenom, "nom": e.nom, "matricule": e.matricule,
                          "classe": e.classe.nom if e.classe_id else None} for e in qs[:12]])


class FicheSortieView(BaseSorties):
    """GET /api/sorties/eleves/<id> ; POST /api/sorties/lire {qr} (carte scolaire scannée)."""

    def get(self, request, pk):
        return Response(fiche_sortie(get_object_or_404(Eleve, pk=pk)))

    def post(self, request):
        from carte import services as cartes
        carte, erreur = cartes.lire_carte(request.data.get("qr"))
        if erreur:
            raise ValidationError({"detail": erreur})
        return Response(fiche_sortie(carte.eleve))


class RemisesView(BaseSorties):
    """GET ?jour= : journal des sorties ; POST : enregistrer une sortie."""

    def get(self, request):
        jour = _jour(request.query_params.get("jour"))
        qs = Remise.objects.filter(le__date=jour).select_related("eleve__classe", "par")
        return Response({"jour": jour, "remises": [remise_json(r) for r in qs[:500]],
                         "exceptions": qs.filter(mode=Remise.Mode.EXCEPTION).count()})

    def post(self, request):
        d = request.data
        eleve = get_object_or_404(Eleve, pk=d.get("eleve"), actif=True)
        try:
            r = services.remettre(eleve, request.user, d.get("mode"), responsable=d.get("responsable"), personne=d.get("personne"),
                                  code=d.get("code"), remis_a=d.get("remis_a", ""), lien=d.get("lien", ""),
                                  observation=d.get("observation", ""))
        except DjangoValidationError as e:
            journaliser(request, "sortie_refusee", objet=f"{eleve}", mode=str(d.get("mode")), motif=e.messages[0])
            raise ValidationError({"detail": e.messages[0]})
        if r.mode == Remise.Mode.EXCEPTION:
            journaliser(request, "sortie_exceptionnelle", objet=f"{eleve}", remis_a=r.remis_a, observation=r.observation)
        r = Remise.objects.select_related("eleve__classe", "par").get(pk=r.pk)
        return Response(remise_json(r), status=201)


class PersonnesAutoriseesView(APIView):
    """GET/POST /api/eleves/<id>/personnes-autorisees ; PATCH/DELETE /api/personnes-autorisees/<id>."""

    permission_classes = [AbonnementValide, permission("eleves.voir", "responsables.gerer")]

    def _eleve(self, request, pk):
        return get_object_or_404(filtrer(Eleve.objects.all(), request.user), pk=pk)

    def get(self, request, pk):
        return Response([personne_json(p) for p in self._eleve(request, pk).personnes_autorisees.all()])

    def post(self, request, pk):
        eleve = self._eleve(request, pk)
        d = request.data
        nom = (d.get("nom") or "").strip()
        if not nom:
            raise ValidationError({"nom": "Le nom est obligatoire."})
        octets, mime = _image(d.get("photo"))
        p = PersonneAutorisee.objects.create(
            eleve=eleve, nom=nom[:120], lien=(d.get("lien") or "").strip()[:40], telephone=(d.get("telephone") or "").strip()[:30],
            piece=(d.get("piece") or "").strip()[:40], photo=octets, photo_mime=mime,
            valable_jusqu=_jour(d.get("valable_jusqu")) if d.get("valable_jusqu") else None, ajoutee_par=request.user)
        journaliser(request, "personne_autorisee_ajoutee", objet=f"{eleve}", personne=p.nom)
        return Response(personne_json(p), status=201)

    def patch(self, request, pk):
        p = get_object_or_404(PersonneAutorisee.objects.filter(eleve__in=filtrer(Eleve.objects.all(), request.user)), pk=pk)
        d = request.data
        for champ, taille in (("nom", 120), ("lien", 40), ("telephone", 30), ("piece", 40)):
            if champ in d:
                setattr(p, champ, str(d[champ] or "").strip()[:taille])
        if not p.nom:
            raise ValidationError({"nom": "Le nom est obligatoire."})
        if "active" in d:
            p.active = bool(d["active"])
        if "valable_jusqu" in d:
            p.valable_jusqu = _jour(d["valable_jusqu"]) if d["valable_jusqu"] else None
        if "photo" in d:
            p.photo, p.photo_mime = _image(d["photo"])
        p.save()
        return Response(personne_json(p))

    def delete(self, request, pk):
        p = get_object_or_404(PersonneAutorisee.objects.filter(eleve__in=filtrer(Eleve.objects.all(), request.user)), pk=pk)
        journaliser(request, "personne_autorisee_retiree", objet=f"{p.eleve}", personne=p.nom)
        p.delete()
        return Response(status=204)


# --------------------------------------------------------------------------- #
# Santé
# --------------------------------------------------------------------------- #
CHAMPS_SANTE = ["niveau", "alerte", "groupe_sanguin", "allergies", "maladies", "traitements", "conduite", "medecin", "contact_urgence"]


def dossier_json(eleve):
    d = DossierSante.objects.filter(eleve=eleve).select_related("maj_par").first()
    base = {c: (getattr(d, c) if d else ("aucun" if c == "niveau" else "")) for c in CHAMPS_SANTE}
    base.update(maj_le=d.maj_le if d else None, maj_par=d.maj_par.nom_complet if d and d.maj_par_id else None,
                anciennes_notes=eleve.informations_medicales)
    return base


def visite_json(v):
    return {"id": v.pk, "eleve": v.eleve_id, "eleve_nom": f"{v.eleve.prenom} {v.eleve.nom}",
            "classe": v.eleve.classe.nom if v.eleve.classe_id else None, "le": v.le, "motif": v.motif, "soins": v.soins,
            "suite": v.suite, "suite_libelle": v.get_suite_display(), "parents_prevenus": v.parents_prevenus,
            "par_nom": v.par.nom_complet}


class SanteView(APIView):
    """GET/PUT /api/eleves/<id>/sante : dossier médical complet (chiffré en base). Chaque consultation est journalisée."""

    permission_classes = [AbonnementValide, permission("sante.voir", "sante.gerer")]

    def get(self, request, pk):
        eleve = get_object_or_404(Eleve, pk=pk)
        journaliser(request, "dossier_sante_consulte", objet=f"{eleve}")
        return Response(dossier_json(eleve))

    def put(self, request, pk):
        eleve = get_object_or_404(Eleve, pk=pk)
        d = request.data
        if d.get("niveau", "aucun") not in DossierSante.Niveau.values:
            raise ValidationError({"niveau": "Niveau inconnu."})
        if d.get("niveau") in ("surveiller", "vital") and not (d.get("alerte") or "").strip():
            raise ValidationError({"alerte": "Écrivez la consigne courte que verront le portail, la cantine et les enseignants."})
        dossier, _ = DossierSante.objects.get_or_create(eleve=eleve)
        for c in CHAMPS_SANTE:
            if c in d:
                setattr(dossier, c, str(d[c] or "").strip()[:2000])
        dossier.maj_par = request.user
        dossier.save()
        journaliser(request, "dossier_sante_modifie", objet=f"{eleve}", niveau=dossier.niveau)
        return Response(dossier_json(eleve))


class InfirmerieView(APIView):
    """GET /api/infirmerie?jour=&eleve= : cahier d'infirmerie ; POST : nouveau passage (les parents sont prévenus)."""

    permission_classes = [AbonnementValide, permission("sante.voir", "sante.gerer")]

    def get(self, request):
        qs = VisiteInfirmerie.objects.select_related("eleve__classe", "par")
        if eleve := request.query_params.get("eleve"):
            qs = qs.filter(eleve_id=eleve)
        else:
            qs = qs.filter(le__date=_jour(request.query_params.get("jour")))
        return Response([visite_json(v) for v in qs[:300]])

    def post(self, request):
        d = request.data
        eleve = get_object_or_404(Eleve, pk=d.get("eleve"))
        motif = (d.get("motif") or "").strip()
        if len(motif) < 3:
            raise ValidationError({"motif": "Indiquez le motif du passage."})
        if d.get("suite", "classe") not in VisiteInfirmerie.Suite.values:
            raise ValidationError({"suite": "Suite inconnue."})
        v = VisiteInfirmerie.objects.create(eleve=eleve, motif=motif[:1000], soins=(d.get("soins") or "").strip()[:1000],
                                            suite=d.get("suite", "classe"), par=request.user)
        if d.get("prevenir", True):
            services.apres_visite(v, request.user)
        return Response(visite_json(VisiteInfirmerie.objects.select_related("eleve__classe", "par").get(pk=v.pk)), status=201)


# --------------------------------------------------------------------------- #
# Discipline et mérites
# --------------------------------------------------------------------------- #
def fait_json(f):
    e = f.inscription.eleve
    catalogue = services.INCIDENTS if f.nature == Fait.Nature.INCIDENT else services.MERITES
    return {"id": f.pk, "inscription": f.inscription_id, "eleve": e.pk, "eleve_nom": f"{e.prenom} {e.nom}",
            "classe": f.inscription.classe.nom, "nature": f.nature, "categorie": f.categorie,
            "categorie_libelle": catalogue.get(f.categorie, f.categorie), "gravite": f.gravite, "points": f.points,
            "description": f.description, "sanction": f.sanction, "sanction_libelle": f.get_sanction_display() if f.sanction else "",
            "date": f.date, "parents_informes": f.parents_informes, "par": f.par_id, "par_nom": f.par.nom_complet}


class DisciplineView(APIView):
    """
    GET ?eleve=&classe=&nature= : faits de l'année en cours, limités aux classes que l'on suit ;
    POST {eleve, nature, categorie, gravite, description, sanction, date, informer} ; DELETE /api/discipline/<id>.
    """

    permission_classes = [AbonnementValide, permission("discipline.voir", "discipline.saisir")]

    def _faits(self, request):
        annee = AnneeScolaire.objects.filter(active=True).first()
        qs = Fait.objects.filter(inscription__annee=annee).select_related("inscription__eleve", "inscription__classe", "par")
        return filtrer(qs, request.user, "inscription__classe")

    def get(self, request, pk=None):
        qs = self._faits(request)
        p = request.query_params
        if p.get("eleve"):
            qs = qs.filter(inscription__eleve_id=p["eleve"])
        if p.get("classe"):
            qs = qs.filter(inscription__classe_id=p["classe"])
        if p.get("nature") in Fait.Nature.values:
            qs = qs.filter(nature=p["nature"])
        faits = list(qs[:200])
        return Response({
            "faits": [fait_json(f) for f in faits],
            "points": qs.aggregate(s=Sum("points"))["s"] or 0,
            "incidents": qs.filter(nature=Fait.Nature.INCIDENT).count(),
            "merites": qs.filter(nature=Fait.Nature.MERITE).count(),
            "catalogue": {"incidents": services.INCIDENTS, "merites": services.MERITES,
                          "sanctions": {v: l for v, l in Fait.Sanction.choices if v}},
        })

    def post(self, request, pk=None):
        annee = AnneeScolaire.objects.filter(active=True).first()
        insc = filtrer(Inscription.objects.filter(annee=annee, statut=Inscription.Statut.ACTIVE), request.user, "classe") \
            .select_related("eleve", "classe").filter(eleve_id=request.data.get("eleve")).first()
        if insc is None:
            raise ValidationError({"detail": "Élève introuvable dans vos classes de l'année en cours."})
        d = dict(request.data)
        if d.get("date"):
            d["date"] = _jour(d["date"])
            if d["date"] > timezone.localdate():
                raise ValidationError({"date": "La date ne peut pas être dans le futur."})
        f = _metier(lambda: services.enregistrer_fait(insc, request.user, d, informer=bool(d.get("informer", True))))
        if f.gravite == 3 and f.nature == Fait.Nature.INCIDENT:
            journaliser(request, "incident_grave", objet=f"{insc.eleve}", categorie=f.categorie, sanction=f.sanction)
        return Response(fait_json(Fait.objects.select_related("inscription__eleve", "inscription__classe", "par").get(pk=f.pk)),
                        status=201)

    def delete(self, request, pk):
        f = get_object_or_404(self._faits(request), pk=pk)
        if f.par_id != request.user.pk and request.user.role != Role.DIRECTEUR:
            raise PermissionDenied("Seuls l'auteur et la direction peuvent retirer ce fait.")
        journaliser(request, "fait_discipline_retire", objet=f"{f.inscription.eleve}", categorie=f.categorie, nature=f.nature)
        f.delete()
        return Response(status=204)


# --------------------------------------------------------------------------- #
# Signalements anonymes
# --------------------------------------------------------------------------- #
def signalement_json(s, equipe):
    return {
        "id": s.pk if equipe else None, "categorie": s.categorie,
        "categorie_libelle": services.CATEGORIES_SIGNALEMENT.get(s.categorie, s.categorie),
        "texte": s.texte, "lieu": s.lieu, "personnes": s.personnes, "statut": s.statut, "statut_libelle": s.get_statut_display(),
        "cree_le": s.cree_le, "clos_le": s.clos_le,
        "echanges": [{"id": e.pk, "de_l_ecole": e.de_l_ecole, "interne": e.interne, "texte": e.texte, "le": e.le,
                      "par_nom": e.par.nom_complet if equipe and e.par_id else None}
                     for e in s.echanges.all() if equipe or not e.interne],
    }


class SignalementPublicView(APIView):
    """
    Sans connexion, sur l'adresse de l'école. Rien n'identifie l'auteur : ni compte, ni adresse IP, ni appareil.
    GET : catégories ; POST {categorie, texte, lieu?, personnes?} → {code} (affiché une seule fois).
    """

    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_scope = "signalement"

    def get(self, request):
        return Response({"categories": services.CATEGORIES_SIGNALEMENT, "ecole": request.tenant.nom})

    def post(self, request):
        s, code = _metier(lambda: services.deposer_signalement(request.data))
        return Response({"code": code, "statut": s.get_statut_display()}, status=201)


class SuiviSignalementView(APIView):
    """POST {code} : l'auteur relit son signalement et les réponses de l'école ; {code, message} : il ajoute un message."""

    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_scope = "verification"

    def post(self, request):
        s = services.signalement_par_code(request.data.get("code"))
        if s is None:
            raise ValidationError({"detail": "Code de suivi inconnu. Vérifiez chaque caractère."})
        if request.data.get("message"):
            _metier(lambda: services.repondre(s, request.data["message"]))
        return Response(signalement_json(s, equipe=False))


class SignalementsView(APIView):
    """Équipe habilitée : GET liste ; POST /<id> {statut?, reponse?, interne?}."""

    permission_classes = [AbonnementValide, permission("signalements.traiter")]

    def get(self, request, pk=None):
        qs = Signalement.objects.prefetch_related("echanges__par")
        if pk:
            return Response(signalement_json(get_object_or_404(qs, pk=pk), equipe=True))
        return Response({"signalements": [signalement_json(s, equipe=True) for s in qs[:200]],
                         "nouveaux": Signalement.objects.filter(statut=Signalement.Statut.NOUVEAU).count()})

    def post(self, request, pk):
        s = get_object_or_404(Signalement, pk=pk)
        d = request.data
        if d.get("reponse"):
            _metier(lambda: services.repondre(s, d["reponse"], par=request.user, interne=bool(d.get("interne"))))
        if d.get("statut"):
            if d["statut"] not in Signalement.Statut.values:
                raise ValidationError({"statut": "Statut inconnu."})
            s.statut = d["statut"]
            s.clos_le = timezone.now() if s.statut == Signalement.Statut.CLOS else None
            s.save(update_fields=["statut", "clos_le"])
            journaliser(request, "signalement_statut", objet=f"Signalement n° {s.pk}", statut=s.statut)
        return Response(signalement_json(Signalement.objects.prefetch_related("echanges__par").get(pk=pk), equipe=True))
