"""API du transport scolaire : paramétrage (direction), conduite (chauffeur, accompagnateur) et suivi."""
from datetime import date, time

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.db.models import ProtectedError
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from carte.services import lire_carte
from comptes.models import Utilisateur
from comptes.permissions import AbonnementValide, permission
from comptes.securite import journaliser
from finances.models import Souscription
from scolarite.models import Eleve, Inscription
from viescolaire.views import un_des

from . import services
from .models import Affectation, Arret, Ligne, Pointage, ReglagesTransport, Trajet

GERER = [permission("transport.gerer"), AbonnementValide]
CONDUIRE = [un_des("transport.conduire", "transport.gerer"), AbonnementValide]


def _metier(fn):
    try:
        return fn()
    except DjangoValidationError as e:
        raise ValidationError({"detail": e.messages[0] if e.messages else str(e)})


def _heure(valeur):
    if not valeur:
        return None
    try:
        return time.fromisoformat(str(valeur)[:5])
    except ValueError:
        raise ValidationError({"detail": f"Heure invalide : {valeur}."})


def _coord(valeur, borne):
    if valeur in (None, ""):
        return None
    try:
        v = float(valeur)
    except (TypeError, ValueError):
        raise ValidationError({"detail": "Coordonnées invalides."})
    if abs(v) > borne:
        raise ValidationError({"detail": "Coordonnées hors limites."})
    return v


def _compte(pk):
    if not pk:
        return None
    u = Utilisateur.objects.filter(pk=pk, is_active=True).first()
    if u is None or not (u.a_permission("transport.conduire") or u.a_permission("transport.gerer")):
        raise ValidationError({"detail": "Ce compte n'a pas le droit « Conduire un car ». Donnez-lui le rôle Chauffeur."})
    return u


def ligne_json(l, effectifs=None):
    return {"id": l.pk, "nom": l.nom, "vehicule": l.vehicule, "immatriculation": l.immatriculation, "places": l.places,
            "telephone": l.telephone, "actif": l.actif,
            "chauffeur": l.chauffeur_id, "chauffeur_nom": l.chauffeur.nom_complet if l.chauffeur else "",
            "accompagnateur": l.accompagnateur_id,
            "accompagnateur_nom": l.accompagnateur.nom_complet if l.accompagnateur else "",
            "arrets": [{"id": a.pk, "nom": a.nom, "heure_matin": a.heure_matin, "heure_soir": a.heure_soir,
                        "latitude": a.latitude, "longitude": a.longitude,
                        "eleves": (effectifs or {}).get(a.pk, 0)} for a in l.arrets.all()]}


def _effectifs():
    eff = {}
    for arret in Affectation.objects.filter(inscription__annee__active=True,
                                            inscription__statut=Inscription.Statut.ACTIVE).values_list("arret", flat=True):
        eff[arret] = eff.get(arret, 0) + 1
    return eff


@transaction.atomic
def _enregistrer_ligne(ligne, d):
    nom = (d.get("nom", ligne.nom) or "").strip()
    if not nom:
        raise ValidationError({"detail": "Donnez un nom à la ligne."})
    if Ligne.objects.filter(nom__iexact=nom).exclude(pk=ligne.pk).exists():
        raise ValidationError({"detail": "Une ligne porte déjà ce nom."})
    ligne.nom = nom
    for champ in ("vehicule", "immatriculation", "telephone"):
        if champ in d:
            setattr(ligne, champ, str(d[champ] or "").strip()[:60 if champ == "vehicule" else 20])
    if "places" in d:
        try:
            ligne.places = max(1, min(200, int(d["places"])))
        except (TypeError, ValueError):
            raise ValidationError({"detail": "Nombre de places invalide."})
    if "actif" in d:
        ligne.actif = bool(d["actif"])
    if "chauffeur" in d:
        ligne.chauffeur = _compte(d["chauffeur"])
    if "accompagnateur" in d:
        ligne.accompagnateur = _compte(d["accompagnateur"])
    ligne.save()
    if "arrets" in d:
        if not isinstance(d["arrets"], list) or len(d["arrets"]) > 60:
            raise ValidationError({"detail": "Liste d'arrêts invalide."})
        existants = {a.pk: a for a in ligne.arrets.all()}
        gardes = set()
        for ordre, x in enumerate(d["arrets"]):
            nom_arret = str(x.get("nom") or "").strip()[:80]
            if not nom_arret:
                raise ValidationError({"detail": "Chaque arrêt doit avoir un nom."})
            a = existants.get(x.get("id")) or Arret(ligne=ligne)
            a.nom, a.ordre = nom_arret, ordre
            a.heure_matin, a.heure_soir = _heure(x.get("heure_matin")), _heure(x.get("heure_soir"))
            a.latitude, a.longitude = _coord(x.get("latitude"), 90), _coord(x.get("longitude"), 180)
            if (a.latitude is None) != (a.longitude is None):
                raise ValidationError({"detail": f"Arrêt {nom_arret} : indiquez la latitude et la longitude, ou aucune des deux."})
            a.save()
            gardes.add(a.pk)
        for pk, a in existants.items():
            if pk not in gardes:
                try:
                    a.delete()
                except ProtectedError:
                    raise ValidationError({"detail": f"L'arrêt {a.nom} a encore des élèves : changez-les d'arrêt d'abord."})
    return ligne


class LignesView(APIView):
    permission_classes = GERER

    def get(self, request):
        eff = _effectifs()
        lignes = Ligne.objects.select_related("chauffeur", "accompagnateur").prefetch_related("arrets")
        comptes = [u for u in Utilisateur.objects.filter(is_active=True).exclude(role__in=["parent", "eleve", "superadmin"])
                   if u.a_permission("transport.conduire")]
        r = ReglagesTransport.actuels()
        return Response({"lignes": [ligne_json(l, eff) for l in lignes],
                         "conducteurs": [{"id": u.pk, "nom": u.nom_complet} for u in comptes],
                         "reglages": {c: getattr(r, c) for c in ("prevenir_approche", "minutes_approche", "prevenir_montee",
                                                                 "prevenir_descente", "vitesse_moyenne")}})

    def post(self, request):
        ligne = _enregistrer_ligne(Ligne(), request.data)
        journaliser(request, "transport.ligne", objet=ligne.nom, creation=True)
        return Response(ligne_json(ligne), status=201)

    def put(self, request):
        """Réglages des alertes."""
        r = ReglagesTransport.actuels()
        for c in ("prevenir_approche", "prevenir_montee", "prevenir_descente"):
            if c in request.data:
                setattr(r, c, bool(request.data[c]))
        try:
            if "minutes_approche" in request.data:
                r.minutes_approche = max(2, min(30, int(request.data["minutes_approche"])))
            if "vitesse_moyenne" in request.data:
                r.vitesse_moyenne = max(5, min(80, int(request.data["vitesse_moyenne"])))
        except (TypeError, ValueError):
            raise ValidationError({"detail": "Valeur invalide."})
        r.save()
        return Response({"ok": True})


class LigneView(APIView):
    permission_classes = GERER

    def patch(self, request, pk):
        ligne = _enregistrer_ligne(get_object_or_404(Ligne, pk=pk), request.data)
        journaliser(request, "transport.ligne", objet=ligne.nom)
        return Response(ligne_json(Ligne.objects.prefetch_related("arrets").get(pk=ligne.pk), _effectifs()))

    def delete(self, request, pk):
        ligne = get_object_or_404(Ligne, pk=pk)
        if ligne.trajets.exists() or Affectation.objects.filter(arret__ligne=ligne).exists():
            raise ValidationError({"detail": "Cette ligne a des élèves ou des trajets : désactivez-la plutôt que de la supprimer."})
        ligne.delete()
        journaliser(request, "transport.ligne", objet=ligne.nom, suppression=True)
        return Response(status=204)


class ElevesTransportView(APIView):
    """Élèves transportés, et ceux qui ont payé le service sans avoir encore d'arrêt."""

    permission_classes = GERER

    def get(self, request):
        affs = (Affectation.objects.filter(inscription__annee__active=True, inscription__statut=Inscription.Statut.ACTIVE)
                .select_related("inscription__eleve", "inscription__classe", "arret__ligne")
                .order_by("arret__ligne__nom", "arret__ordre", "inscription__eleve__nom"))
        abonnes = set(Souscription.objects.filter(frais__categorie="transport", fin__isnull=True,
                                                  inscription__annee__active=True).values_list("inscription", flat=True))
        places = {a.inscription_id for a in affs}
        attente = (Inscription.objects.filter(pk__in=abonnes - places, statut=Inscription.Statut.ACTIVE)
                   .select_related("eleve", "classe"))
        return Response({
            "eleves": [{"id": a.pk, "inscription": a.inscription_id, "eleve": a.inscription.eleve_id,
                        "nom": f"{a.inscription.eleve.prenom} {a.inscription.eleve.nom}", "classe": a.inscription.classe.nom,
                        "ligne": a.arret.ligne_id, "ligne_nom": a.arret.ligne.nom, "arret": a.arret_id,
                        "arret_nom": a.arret.nom, "sens": a.sens, "sens_libelle": a.get_sens_display(),
                        "abonne": a.inscription_id in abonnes} for a in affs],
            "a_affecter": [{"inscription": i.pk, "eleve": i.eleve_id, "nom": f"{i.eleve.prenom} {i.eleve.nom}",
                            "classe": i.classe.nom} for i in attente]})

    def post(self, request):
        d = request.data
        if d.get("inscription"):
            insc = get_object_or_404(Inscription, pk=d["inscription"], annee__active=True)
        else:
            insc = Inscription.objects.filter(eleve_id=d.get("eleve"), annee__active=True).first()
        if insc is None or insc.statut != Inscription.Statut.ACTIVE:
            raise ValidationError({"detail": "Cet élève n'est pas inscrit cette année."})
        arret = get_object_or_404(Arret.objects.select_related("ligne"), pk=d.get("arret"))
        sens = d.get("sens") or Affectation.Sens.ALLER_RETOUR
        if sens not in Affectation.Sens.values:
            raise ValidationError({"detail": "Sens invalide."})
        aff, _ = Affectation.objects.update_or_create(inscription=insc, defaults={"arret": arret, "sens": sens,
                                                                                  "par": request.user})
        journaliser(request, "transport.affectation", objet=str(insc.eleve), ligne=arret.ligne.nom, arret=arret.nom)
        return Response({"id": aff.pk}, status=201)

    def delete(self, request, pk=None):
        aff = get_object_or_404(Affectation.objects.select_related("inscription__eleve"), pk=pk)
        journaliser(request, "transport.affectation", objet=str(aff.inscription.eleve), retrait=True)
        aff.delete()
        return Response(status=204)


class SuiviView(APIView):
    permission_classes = GERER

    def get(self, request):
        try:
            jour = date.fromisoformat(request.query_params["date"]) if request.query_params.get("date") else timezone.localdate()
        except ValueError:
            raise ValidationError({"detail": "Date invalide."})
        return Response({"date": jour, "lignes": services.suivi(jour)})


# --------------------------------------------------------------------------- #
# Conduite
# --------------------------------------------------------------------------- #
def _trajet(request, pk):
    trajet = get_object_or_404(Trajet.objects.select_related("ligne"), pk=pk)
    if not services.peut_conduire(request.user, trajet.ligne):
        raise PermissionDenied("Ce car n'est pas le vôtre.")
    return trajet


class MesLignesView(APIView):
    """Les lignes que la personne connectée conduit ou accompagne, et l'état des trajets du jour."""

    permission_classes = CONDUIRE

    def get(self, request):
        lignes = Ligne.objects.filter(actif=True)
        if not request.user.a_permission("transport.gerer"):
            lignes = lignes.filter(pk__in=[l.pk for l in lignes if l.conduite_par(request.user)])
        jour = timezone.localdate()
        trajets = {(t.ligne_id, t.sens): t for t in Trajet.objects.filter(date=jour, ligne__in=lignes)}
        return Response([{
            "id": l.pk, "nom": l.nom, "vehicule": l.vehicule, "arrets": l.arrets.count(),
            "trajets": [{"sens": s, "libelle": lib, "id": getattr(trajets.get((l.pk, s)), "pk", None),
                         "statut": getattr(trajets.get((l.pk, s)), "statut", "non_demarre"),
                         "eleves": services.affectations(l, s).count()} for s, lib in Trajet.Sens.choices],
        } for l in lignes])

    def post(self, request):
        ligne = get_object_or_404(Ligne, pk=request.data.get("ligne"))
        if not services.peut_conduire(request.user, ligne):
            raise PermissionDenied("Ce car n'est pas le vôtre.")
        trajet, cree = _metier(lambda: services.demarrer(ligne, request.data.get("sens"), request.user))
        if cree:
            journaliser(request, "transport.depart", objet=ligne.nom, sens=trajet.sens)
        return Response(services.Feuille(trajet).json(), status=201 if cree else 200)


class TrajetView(APIView):
    permission_classes = CONDUIRE

    def get(self, request, pk):
        return Response(services.Feuille(_trajet(request, pk)).json())

    def post(self, request, pk, action):
        trajet = _trajet(request, pk)
        d = request.data
        extra = {}
        if action == "pointer":
            if d.get("code"):
                carte, erreur = lire_carte(d["code"])
                if erreur:
                    raise ValidationError({"detail": erreur})
                if not carte.active:
                    raise ValidationError({"detail": "Carte désactivée."})
                eleve, manuel = carte.eleve, False
            else:
                eleve, manuel = get_object_or_404(Eleve, pk=d.get("eleve")), True
            try:
                p = _metier(lambda: services.pointer(trajet, eleve, request.user, type_=d.get("type") or None,
                                                     manuel=manuel, forcer=bool(d.get("forcer")), le=d.get("le")))
            except services.HorsLigne:
                return Response({"detail": f"{eleve.prenom} {eleve.nom} n'est pas inscrit sur cette ligne.",
                                 "confirmer": True, "eleve": eleve.pk, "nom": f"{eleve.prenom} {eleve.nom}"}, status=409)
            if p.hors_ligne:
                journaliser(request, "transport.hors_ligne", objet=str(eleve), ligne=trajet.ligne.nom)
            extra["pointage"] = {"id": p.pk, "type": p.type, "type_libelle": p.get_type_display(),
                                 "eleve": eleve.pk, "nom": f"{eleve.prenom} {eleve.nom}",
                                 "alerte": services.alerte_sante(eleve)}
        elif action == "position":
            extra["prevenus"] = _metier(lambda: services.position(trajet, d.get("latitude"), d.get("longitude")))
            if d.get("leger"):
                return Response(extra)
        elif action == "arret":
            arret = get_object_or_404(Arret, pk=d.get("arret"), ligne=trajet.ligne)
            if d.get("fixer_position"):
                arret.latitude, arret.longitude = _coord(d.get("latitude"), 90), _coord(d.get("longitude"), 180)
                if arret.latitude is None or arret.longitude is None:
                    raise ValidationError({"detail": "Position introuvable : activez la localisation du téléphone."})
                arret.save(update_fields=["latitude", "longitude"])
            else:
                extra["prevenus"] = _metier(lambda: services.arret_desservi(trajet, arret))
        elif action == "arrivee":
            extra["descendus"] = _metier(lambda: services.arrivee_ecole(trajet, request.user))
        elif action == "terminer":
            try:
                forces = _metier(lambda: services.terminer(trajet, request.user, car_verifie=bool(d.get("car_verifie")),
                                                           forcer=bool(d.get("forcer"))))
            except services.EnfantsABord as e:
                return Response({"detail": "Des élèves sont encore notés à bord.", "confirmer": True,
                                 "a_bord": [{"id": x.pk, "nom": f"{x.prenom} {x.nom}"} for x in e.eleves]}, status=409)
            journaliser(request, "transport.arrivee", objet=trajet.ligne.nom, sens=trajet.sens,
                        descentes_non_pointees=[str(x) for x in forces])
        else:
            raise ValidationError({"detail": "Action inconnue."})
        trajet.refresh_from_db()
        return Response({**services.Feuille(trajet).json(), **extra})


class PointageView(APIView):
    permission_classes = CONDUIRE

    def delete(self, request, pk):
        p = get_object_or_404(Pointage.objects.select_related("trajet__ligne"), pk=pk)
        if not services.peut_conduire(request.user, p.trajet.ligne):
            raise PermissionDenied("Ce car n'est pas le vôtre.")
        _metier(lambda: services.annuler_pointage(p))
        return Response(status=204)
