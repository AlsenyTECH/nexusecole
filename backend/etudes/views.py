"""API du cahier de textes et des examens blancs."""
from datetime import date, time, timedelta
from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from comptes.permissions import AbonnementValide
from comptes.securite import journaliser
from pedagogie.models import Cours, Matiere
from scolarite.models import AnneeScolaire, Classe
from viescolaire.views import un_des

from . import services
from .models import Candidat, Epreuve, NoteExamen, SalleExamen, Seance, SessionExamen

CAHIER = [un_des("cahier.tenir", "cahier.viser"), AbonnementValide]
EXAMENS = [un_des("examens.gerer", "examens.noter"), AbonnementValide]


def _metier(fn):
    try:
        return fn()
    except DjangoValidationError as e:
        raise ValidationError({"detail": e.messages[0] if e.messages else str(e)})


def _date(valeur, obligatoire=False):
    if not valeur:
        if obligatoire:
            raise ValidationError({"detail": "Indiquez la date."})
        return None
    try:
        return date.fromisoformat(str(valeur)[:10])
    except ValueError:
        raise ValidationError({"detail": f"Date invalide : {valeur}."})


def _heure(valeur):
    if not valeur:
        return None
    try:
        return time.fromisoformat(str(valeur)[:5])
    except ValueError:
        raise ValidationError({"detail": f"Heure invalide : {valeur}."})


def _annee():
    annee = AnneeScolaire.objects.filter(active=True).first()
    if annee is None:
        raise ValidationError({"detail": "Aucune année scolaire active."})
    return annee


# ---------------------------------------------------------------- Cahier de textes
def seance_json(s, user=None):
    return {"id": s.pk, "cours": s.cours_id, "matiere": s.cours.matiere.nom, "classe": s.cours.classe.nom,
            "classe_id": s.cours.classe_id, "date": s.date, "contenu": s.contenu, "devoirs": s.devoirs, "pour_le": s.pour_le,
            "par": s.par.nom_complet, "vise": s.vise_le is not None,
            "vise_par": s.vise_par.nom_complet if s.vise_par else "",
            "modifiable": user is not None and s.vise_le is None and services.peut_tenir(user, s.cours)}


def _cours_du_cahier(user):
    qs = Cours.objects.filter(classe__annee__active=True).select_related("classe", "matiere", "enseignant")
    if user.a_permission("cahier.viser") or user.a_permission("notes.saisir_toutes"):
        return qs
    return qs.filter(enseignant=user)


class CahierView(APIView):
    permission_classes = CAHIER

    def get(self, request):
        cours = list(_cours_du_cahier(request.user))
        qs = Seance.objects.filter(cours__in=cours).select_related("cours__matiere", "cours__classe", "par", "vise_par")
        if request.query_params.get("cours"):
            qs = qs.filter(cours_id=request.query_params["cours"])
        if request.query_params.get("classe"):
            qs = qs.filter(cours__classe_id=request.query_params["classe"])
        # Suivi pour la direction des études : les cours dont le cahier n'a pas bougé depuis 10 jours
        retard = []
        if request.user.a_permission("cahier.viser"):
            limite = timezone.localdate() - timedelta(days=10)
            a_jour = set(Seance.objects.filter(cours__in=cours, date__gte=limite).values_list("cours_id", flat=True))
            retard = [{"cours": c.pk, "matiere": c.matiere.nom, "classe": c.classe.nom,
                       "enseignant": c.enseignant.nom_complet if c.enseignant else "Sans enseignant"}
                      for c in cours if c.pk not in a_jour]
        return Response({
            "cours": [{"id": c.pk, "matiere": c.matiere.nom, "classe": c.classe.nom, "classe_id": c.classe_id,
                       "enseignant": c.enseignant.nom_complet if c.enseignant else ""} for c in cours],
            "seances": [seance_json(s, request.user) for s in qs[:200]],
            "en_retard": retard, "peut_viser": request.user.a_permission("cahier.viser"),
        })

    def post(self, request):
        cours = get_object_or_404(Cours.objects.select_related("classe", "matiere"), pk=request.data.get("cours"))
        if not services.peut_tenir(request.user, cours):
            raise PermissionDenied("Ce cours n'est pas le vôtre.")
        contenu = (request.data.get("contenu") or "").strip()
        if not contenu:
            raise ValidationError({"detail": "Écrivez ce qui a été fait en classe."})
        jour = _date(request.data.get("date")) or timezone.localdate()
        if jour > timezone.localdate():
            raise ValidationError({"detail": "Le cahier de textes se remplit après la séance, pas à l'avance."})
        devoirs = (request.data.get("devoirs") or "").strip()
        pour_le = _date(request.data.get("pour_le")) if devoirs else None
        if pour_le and pour_le < jour:
            raise ValidationError({"detail": "La date de remise est avant la séance."})
        s = Seance.objects.create(cours=cours, date=jour, contenu=contenu, devoirs=devoirs, pour_le=pour_le, par=request.user)
        return Response(seance_json(s, request.user), status=201)


class SeanceView(APIView):
    permission_classes = CAHIER

    def _seance(self, pk):
        return get_object_or_404(Seance.objects.select_related("cours__matiere", "cours__classe", "par", "vise_par"), pk=pk)

    def patch(self, request, pk):
        s = self._seance(pk)
        if "viser" in request.data:
            if not request.user.a_permission("cahier.viser"):
                raise PermissionDenied("Le visa revient à la direction des études.")
            s.vise_par, s.vise_le = (request.user, timezone.now()) if request.data["viser"] else (None, None)
            s.save(update_fields=["vise_par", "vise_le"])
            return Response(seance_json(s, request.user))
        if not services.peut_tenir(request.user, s.cours):
            raise PermissionDenied("Ce cours n'est pas le vôtre.")
        if s.vise_le:
            raise ValidationError({"detail": "Cette séance est visée par la direction : elle ne se modifie plus."})
        for champ in ("contenu", "devoirs"):
            if champ in request.data:
                setattr(s, champ, (request.data[champ] or "").strip())
        if not s.contenu:
            raise ValidationError({"detail": "Écrivez ce qui a été fait en classe."})
        if "pour_le" in request.data:
            s.pour_le = _date(request.data["pour_le"])
        if not s.devoirs:
            s.pour_le = None
        s.save()
        return Response(seance_json(s, request.user))

    def delete(self, request, pk):
        s = self._seance(pk)
        if not services.peut_tenir(request.user, s.cours):
            raise PermissionDenied("Ce cours n'est pas le vôtre.")
        if s.vise_le:
            raise ValidationError({"detail": "Cette séance est visée par la direction : elle ne se supprime plus."})
        s.delete()
        return Response(status=204)


def cahier_famille(inscription):
    """Pour les parents : le travail à faire, puis les dernières leçons."""
    aujourd_hui = timezone.localdate()
    qs = Seance.objects.filter(cours__classe=inscription.classe).select_related("cours__matiere")
    a_faire = qs.exclude(devoirs="").filter(Q(pour_le__gte=aujourd_hui) | Q(pour_le__isnull=True, date__gte=aujourd_hui - timedelta(days=7)))
    return {
        "a_faire": [{"id": s.pk, "matiere": s.cours.matiere.nom, "devoirs": s.devoirs, "pour_le": s.pour_le, "donne_le": s.date}
                    for s in sorted(a_faire, key=lambda s: (s.pour_le or date.max, s.pk))],
        "lecons": [{"id": s.pk, "matiere": s.cours.matiere.nom, "date": s.date, "contenu": s.contenu, "devoirs": s.devoirs,
                    "pour_le": s.pour_le} for s in qs[:30]],
    }


# ---------------------------------------------------------------- Examens blancs
def session_json(s, complet=False):
    d = {"id": s.pk, "nom": s.nom, "type": s.type, "type_libelle": s.get_type_display(), "statut": s.statut,
         "statut_libelle": s.get_statut_display(), "anonymat": s.anonymat, "seuil": float(s.seuil),
         "classes": [{"id": c.pk, "nom": c.nom} for c in s.classes.all()],
         "candidats": s.candidats.count(), "avancement": services.avancement(s)}
    if complet:
        d["epreuves"] = [{"id": e.pk, "matiere": e.matiere_id, "matiere_nom": e.matiere.nom, "coefficient": float(e.coefficient),
                          "sur": e.sur, "date": e.date, "heure_debut": e.heure_debut, "duree_minutes": e.duree_minutes,
                          "notes": e.notes.exclude(valeur__isnull=True, absent=False).count()}
                         for e in s.epreuves.select_related("matiere")]
        d["salles"] = [{"id": x.pk, "nom": x.nom, "places": x.places, "surveillants": x.surveillants,
                        "occupes": x.candidats.count()} for x in s.salles.all()]
        d["sans_place"] = s.candidats.filter(salle__isnull=True).count()
    return d


def _gerer(user):
    if not user.a_permission("examens.gerer"):
        raise PermissionDenied("L'organisation des examens revient à la direction des études.")


class SessionsView(APIView):
    permission_classes = EXAMENS

    def get(self, request):
        annee = AnneeScolaire.objects.filter(active=True).first()
        sessions = SessionExamen.objects.filter(annee=annee).prefetch_related("classes") if annee else []
        return Response({
            "sessions": [session_json(s) for s in sessions],
            "classes": [{"id": c.pk, "nom": c.nom, "niveau": c.niveau} for c in Classe.objects.filter(annee=annee)] if annee else [],
            "matieres": [{"id": m.pk, "nom": m.nom} for m in Matiere.objects.all()],
            "peut_gerer": request.user.a_permission("examens.gerer"),
        })

    @transaction.atomic
    def post(self, request):
        _gerer(request.user)
        nom = (request.data.get("nom") or "").strip()
        classes = list(Classe.objects.filter(pk__in=request.data.get("classes") or [], annee__active=True))
        if not nom or not classes:
            raise ValidationError({"detail": "Donnez un nom à la session et choisissez au moins une classe."})
        type_ = request.data.get("type") or "autre"
        if type_ not in SessionExamen.Type.values:
            raise ValidationError({"detail": "Type d'examen inconnu."})
        s = SessionExamen.objects.create(annee=_annee(), nom=nom, type=type_, cree_par=request.user,
                                         anonymat=bool(request.data.get("anonymat", True)))
        s.classes.set(classes)
        # Épreuves proposées : les matières communes à ces classes, avec leur coefficient
        vues = {}
        for c in Cours.objects.filter(classe__in=classes).select_related("matiere"):
            vues.setdefault(c.matiere_id, c.coefficient)
        Epreuve.objects.bulk_create([Epreuve(session=s, matiere_id=m, coefficient=coef) for m, coef in vues.items()])
        journaliser(request, "examen.creation", objet=s.nom)
        return Response(session_json(s, complet=True), status=201)


class SessionView(APIView):
    permission_classes = EXAMENS

    def _session(self, pk):
        return get_object_or_404(SessionExamen.objects.prefetch_related("classes"), pk=pk)

    def get(self, request, pk):
        return Response(session_json(self._session(pk), complet=True))

    @transaction.atomic
    def patch(self, request, pk):
        _gerer(request.user)
        s = self._session(pk)
        if s.statut == SessionExamen.Statut.PUBLIEE and request.data.get("statut") != "en_cours":
            raise ValidationError({"detail": "Les résultats sont publiés. Rouvrez la session pour la modifier."})
        d = request.data
        if "nom" in d and (d["nom"] or "").strip():
            s.nom = d["nom"].strip()
        if "anonymat" in d:
            s.anonymat = bool(d["anonymat"])
        if "seuil" in d:
            try:
                s.seuil = Decimal(str(d["seuil"]))
            except InvalidOperation:
                raise ValidationError({"detail": "Seuil invalide."})
            if not 0 < s.seuil <= 20:
                raise ValidationError({"detail": "Le seuil d'admission est une moyenne sur 20."})
        if d.get("statut") in ("preparation", "en_cours"):
            if s.statut == SessionExamen.Statut.PUBLIEE:
                journaliser(request, "examen.reouverture", objet=s.nom)
            s.statut, s.publiee_le = d["statut"], None
        s.save()
        if "epreuves" in d:
            gardees = []
            for e in d["epreuves"] or []:
                try:
                    coef, sur, duree = Decimal(str(e.get("coefficient") or 1)), int(e.get("sur") or 20), int(e.get("duree_minutes") or 120)
                except (InvalidOperation, ValueError, TypeError):
                    raise ValidationError({"detail": "Coefficient, barème ou durée invalide."})
                if coef <= 0 or sur <= 0:
                    raise ValidationError({"detail": "Coefficient et barème doivent être positifs."})
                matiere = get_object_or_404(Matiere, pk=e.get("matiere"))
                ep, _ = Epreuve.objects.update_or_create(session=s, matiere=matiere, defaults={
                    "coefficient": coef, "sur": sur, "duree_minutes": duree, "date": _date(e.get("date")),
                    "heure_debut": _heure(e.get("heure_debut"))})
                gardees.append(ep.pk)
            a_retirer = s.epreuves.exclude(pk__in=gardees)
            if NoteExamen.objects.filter(epreuve__in=a_retirer).exclude(valeur__isnull=True, absent=False).exists():
                raise ValidationError({"detail": "Une épreuve qui a déjà des notes ne se retire pas."})
            a_retirer.delete()
        if "salles" in d:
            gardees = []
            for x in d["salles"] or []:
                nom = (x.get("nom") or "").strip()
                try:
                    places = int(x.get("places") or 0)
                except (ValueError, TypeError):
                    places = 0
                if not nom or places <= 0:
                    raise ValidationError({"detail": "Chaque salle a un nom et un nombre de places."})
                salle, _ = SalleExamen.objects.update_or_create(session=s, nom=nom, defaults={
                    "places": places, "surveillants": (x.get("surveillants") or "").strip()})
                gardees.append(salle.pk)
            s.salles.exclude(pk__in=gardees).delete()
        return Response(session_json(s, complet=True))

    def delete(self, request, pk):
        _gerer(request.user)
        s = self._session(pk)
        if NoteExamen.objects.filter(epreuve__session=s).exists():
            raise ValidationError({"detail": "Cette session a des notes : elle ne se supprime pas."})
        journaliser(request, "examen.suppression", objet=s.nom)
        s.delete()
        return Response(status=204)


class SessionActionView(APIView):
    permission_classes = EXAMENS

    def get(self, request, pk, action):
        s = get_object_or_404(SessionExamen, pk=pk)
        if action == "placement":
            _gerer(request.user)
            return Response([{"table": c.numero_table, "anonymat": c.anonymat, "salle": c.salle.nom if c.salle else "",
                              "nom": f"{c.inscription.eleve.nom} {c.inscription.eleve.prenom}",
                              "matricule": c.inscription.eleve.matricule, "classe": c.inscription.classe.nom}
                             for c in s.candidats.select_related("inscription__eleve", "inscription__classe", "salle")])
        if action == "resultats":
            # Tant que la session n'est pas publiée, seul l'organisateur lève l'anonymat
            if not request.user.a_permission("examens.gerer"):
                raise PermissionDenied("Les résultats se consultent une fois publiés, auprès de la direction des études.")
            return Response(services.resultats(s))
        raise ValidationError({"detail": "Action inconnue."})

    def post(self, request, pk, action):
        _gerer(request.user)
        s = get_object_or_404(SessionExamen, pk=pk)
        if action == "placer":
            bilan = _metier(lambda: services.placer(s))
            journaliser(request, "examen.placement", objet=s.nom, **bilan)
            return Response({**bilan, "session": session_json(s, complet=True)})
        if action == "publier":
            _metier(lambda: services.publier(s, request.user))
            journaliser(request, "examen.publication", objet=s.nom)
            return Response(session_json(s, complet=True))
        raise ValidationError({"detail": "Action inconnue."})


class NotesEpreuveView(APIView):
    """Saisie des notes d'une épreuve. Sous anonymat, le correcteur ne voit que les numéros."""

    permission_classes = EXAMENS

    def _epreuve(self, pk):
        return get_object_or_404(Epreuve.objects.select_related("session", "matiere"), pk=pk)

    def get(self, request, pk):
        e = self._epreuve(pk)
        anonyme = e.session.anonymat and e.session.statut != SessionExamen.Statut.PUBLIEE
        notes = {n.candidat_id: n for n in e.notes.all()}
        candidats = e.session.candidats.select_related("inscription__eleve", "inscription__classe")
        lignes = [{"candidat": c.pk, "repere": c.anonymat if anonyme else str(c.numero_table),
                   "nom": "" if anonyme else f"{c.inscription.eleve.nom} {c.inscription.eleve.prenom}",
                   "classe": "" if anonyme else c.inscription.classe.nom,
                   "valeur": float(notes[c.pk].valeur) if c.pk in notes and notes[c.pk].valeur is not None else None,
                   "absent": notes[c.pk].absent if c.pk in notes else False} for c in candidats]
        if anonyme:
            lignes.sort(key=lambda l: l["repere"])
        return Response({"epreuve": {"id": e.pk, "matiere": e.matiere.nom, "sur": e.sur, "session": e.session.nom},
                         "anonyme": anonyme, "verrouillee": e.session.statut == SessionExamen.Statut.PUBLIEE, "lignes": lignes})

    @transaction.atomic
    def put(self, request, pk):
        e = self._epreuve(pk)
        if e.session.statut == SessionExamen.Statut.PUBLIEE:
            raise ValidationError({"detail": "Les résultats sont publiés : les notes ne se modifient plus."})
        candidats = {c.pk: c for c in e.session.candidats.all()}
        for l in request.data.get("notes") or []:
            c = candidats.get(l.get("candidat"))
            if c is None:
                raise ValidationError({"detail": "Candidat inconnu dans cette session."})
            absent, valeur = bool(l.get("absent")), l.get("valeur")
            if valeur in ("", None):
                valeur = None
            else:
                try:
                    valeur = Decimal(str(valeur).replace(",", "."))
                except InvalidOperation:
                    raise ValidationError({"detail": f"Note invalide : {l.get('valeur')}."})
                if not 0 <= valeur <= e.sur:
                    raise ValidationError({"detail": f"Une note est hors barème (sur {e.sur})."})
            if valeur is None and not absent:
                NoteExamen.objects.filter(epreuve=e, candidat=c).delete()
                continue
            NoteExamen.objects.update_or_create(epreuve=e, candidat=c, defaults={
                "valeur": None if absent else valeur, "absent": absent, "saisie_par": request.user})
        if e.session.statut == SessionExamen.Statut.PREPARATION:
            SessionExamen.objects.filter(pk=e.session_id).update(statut=SessionExamen.Statut.EN_COURS)
        return self.get(request, pk)
