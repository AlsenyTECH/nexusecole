"""Règles du cahier de textes et des examens blancs : placement en salle, anonymat, résultats."""
import random
from collections import defaultdict
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from scolarite.models import Inscription

from .models import Candidat, NoteExamen, SessionExamen

MENTIONS = [(16, "Très bien"), (14, "Bien"), (12, "Assez bien"), (10, "Passable")]


def mention(moyenne):
    for seuil, nom in MENTIONS:
        if moyenne >= seuil:
            return nom
    return ""


def peut_tenir(user, cours):
    """Le cahier de textes d'un cours se remplit par son enseignant, ou par qui saisit pour toutes les classes."""
    if user.a_permission("cahier.viser") or user.a_permission("notes.saisir_toutes"):
        return True
    return user.a_permission("cahier.tenir") and cours.enseignant_id == user.pk


@transaction.atomic
def placer(session):
    """
    Inscrit les élèves des classes de la session, puis les place : ordre alphabétique toutes classes confondues
    (comme à l'examen), numéros de table continus, salles remplies dans l'ordre. Les numéros d'anonymat sont tirés
    au hasard, sans lien avec l'ordre des tables. Se relance sans risque tant qu'aucune note n'est saisie.
    """
    if session.statut == SessionExamen.Statut.PUBLIEE:
        raise ValidationError("Les résultats sont publiés : le placement ne se refait plus.")
    if NoteExamen.objects.filter(epreuve__session=session).exists():
        raise ValidationError("Des notes sont déjà saisies : refaire le placement mélangerait les copies.")
    inscriptions = list(Inscription.objects.filter(classe__in=session.classes.all(), statut=Inscription.Statut.ACTIVE)
                        .select_related("eleve").order_by("eleve__nom", "eleve__prenom", "pk"))
    session.candidats.all().delete()
    codes = random.sample(range(1000, 10000), len(inscriptions)) if len(inscriptions) <= 9000 else None
    salles = list(session.salles.all())
    places = [s for s in salles for _ in range(s.places)]
    candidats = []
    for k, insc in enumerate(inscriptions):
        candidats.append(Candidat(session=session, inscription=insc, numero_table=k + 1,
                                  anonymat=str(codes[k]) if codes else f"{k + 1:06d}",
                                  salle=places[k] if k < len(places) else None))
    Candidat.objects.bulk_create(candidats)
    return {"candidats": len(candidats), "places": len(places), "sans_place": max(0, len(candidats) - len(places))}


def resultats(session):
    """Moyenne sur 20 de chaque candidat (absent = zéro), rang, mention, puis les taux de réussite."""
    epreuves = list(session.epreuves.select_related("matiere"))
    candidats = list(session.candidats.select_related("inscription__eleve", "inscription__classe", "salle"))
    notes = {(n.candidat_id, n.epreuve_id): n for n in NoteExamen.objects.filter(epreuve__session=session)}
    total_coef = sum((e.coefficient for e in epreuves), Decimal(0))
    lignes, par_matiere = [], defaultdict(list)
    for c in candidats:
        points, manquantes, detail, absences = Decimal(0), 0, {}, 0
        for e in epreuves:
            n = notes.get((c.pk, e.pk))
            if n is None or (n.valeur is None and not n.absent):
                manquantes += 1
                detail[e.pk] = None
                continue
            sur20 = Decimal(0) if n.absent else n.valeur * 20 / e.sur
            absences += n.absent
            detail[e.pk] = "abs" if n.absent else float(n.valeur)
            points += sur20 * e.coefficient
            if not n.absent:
                par_matiere[e.pk].append(sur20)
        complet = manquantes == 0 and bool(epreuves)
        moyenne = round(points / total_coef, 2) if complet and total_coef else None
        e_ = c.inscription.eleve
        lignes.append({"candidat": c.pk, "table": c.numero_table, "anonymat": c.anonymat, "eleve": e_.pk,
                       "nom": f"{e_.nom} {e_.prenom}", "sexe": e_.sexe, "classe": c.inscription.classe.nom,
                       "salle": c.salle.nom if c.salle else "", "notes": detail, "manquantes": manquantes,
                       "absences": absences, "moyenne": float(moyenne) if moyenne is not None else None,
                       "admis": moyenne is not None and moyenne >= session.seuil,
                       "mention": mention(moyenne) if moyenne is not None and moyenne >= session.seuil else ""})
    classes_ = sorted([l for l in lignes if l["moyenne"] is not None], key=lambda l: -l["moyenne"])
    rang, precedent = 0, None
    for k, l in enumerate(classes_, 1):
        if l["moyenne"] != precedent:
            rang, precedent = k, l["moyenne"]
        l["rang"] = rang
    notes_ok = [l for l in lignes if l["moyenne"] is not None]
    admis = [l for l in notes_ok if l["admis"]]

    def taux(sous):
        ok = [l for l in sous if l["moyenne"] is not None]
        return round(100 * sum(l["admis"] for l in ok) / len(ok)) if ok else None

    return {
        "lignes": sorted(lignes, key=lambda l: (l.get("rang") or 10 ** 6, l["table"])),
        "synthese": {
            "candidats": len(lignes), "classes": len(notes_ok), "admis": len(admis), "taux": taux(lignes),
            "moyenne": round(sum(l["moyenne"] for l in notes_ok) / len(notes_ok), 2) if notes_ok else None,
            "filles": taux([l for l in lignes if l["sexe"] == "F"]), "garcons": taux([l for l in lignes if l["sexe"] == "M"]),
            "mentions": {nom: sum(l["mention"] == nom for l in admis) for _, nom in MENTIONS},
            "par_classe": [{"classe": nom, "candidats": len(sous), "taux": taux(sous)}
                           for nom, sous in sorted(_grouper(lignes, "classe").items())],
            "par_matiere": [{"epreuve": e.pk, "matiere": e.matiere.nom, "coefficient": float(e.coefficient),
                             "moyenne": round(float(sum(par_matiere[e.pk]) / len(par_matiere[e.pk])), 2) if par_matiere[e.pk] else None,
                             "sous_la_moyenne": sum(v < 10 for v in par_matiere[e.pk]), "notes": len(par_matiere[e.pk])}
                            for e in epreuves],
        },
    }


def _grouper(lignes, cle):
    g = defaultdict(list)
    for l in lignes:
        g[l[cle]].append(l)
    return g


def avancement(session):
    attendu = session.candidats.count() * session.epreuves.count()
    saisi = NoteExamen.objects.filter(epreuve__session=session).exclude(valeur__isnull=True, absent=False).count()
    return {"attendu": attendu, "saisi": saisi}


@transaction.atomic
def publier(session, par):
    av = avancement(session)
    if not av["attendu"]:
        raise ValidationError("Ajoutez des épreuves et placez les candidats avant de publier.")
    if av["saisi"] < av["attendu"]:
        raise ValidationError(f"Il manque {av['attendu'] - av['saisi']} note(s) : la publication attend toutes les copies.")
    session.statut, session.publiee_le = SessionExamen.Statut.PUBLIEE, timezone.now()
    session.save(update_fields=["statut", "publiee_le"])
    from messagerie.services import notifier

    res = resultats(session)
    eleves = {c.pk: c.inscription.eleve for c in session.candidats.select_related("inscription__eleve")}

    def prevenir():
        for l in res["lignes"]:
            verdict = f"admis(e){', mention ' + l['mention'] if l['mention'] else ''}" if l["admis"] else "non admis(e)"
            notifier("evaluation", eleves[l["candidat"]],
                     f"{session.nom} : {eleves[l['candidat']].prenom} obtient {l['moyenne']:.2f}/20, {verdict}. "
                     "Le détail est dans l'application.", cle=f"examen:{session.pk}:{l['candidat']}", par=par)

    transaction.on_commit(prevenir)
    return res


def pour_famille(inscription):
    """Convocations (avant les épreuves) et résultats publiés de l'élève."""
    sortie = []
    for c in (Candidat.objects.filter(inscription=inscription).select_related("session", "salle")
              .order_by("-session__cree_le")):
        s = c.session
        epreuves = list(s.epreuves.select_related("matiere"))
        item = {"id": s.pk, "nom": s.nom, "statut": s.statut, "table": c.numero_table, "salle": c.salle.nom if c.salle else "",
                "epreuves": [{"matiere": e.matiere.nom, "date": e.date, "heure_debut": e.heure_debut,
                              "duree_minutes": e.duree_minutes, "coefficient": float(e.coefficient)} for e in epreuves]}
        if s.statut == SessionExamen.Statut.PUBLIEE:
            res = resultats(s)
            l = next((x for x in res["lignes"] if x["candidat"] == c.pk), None)
            if l:
                item["resultat"] = {"moyenne": l["moyenne"], "admis": l["admis"], "mention": l["mention"], "rang": l.get("rang"),
                                    "classes": res["synthese"]["classes"],
                                    "notes": [{"matiere": e.matiere.nom, "note": l["notes"].get(e.pk), "sur": e.sur} for e in epreuves]}
        sortie.append(item)
    return sortie
