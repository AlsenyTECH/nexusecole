"""
Saisie des notes par photo : l'enseignant photographie sa liste de notes (manuscrite ou imprimée),
le modèle la lit, puis chaque ligne est rapprochée d'un élève de la classe ICI, sur le serveur
(la liste de la classe n'est pas envoyée). Rien n'est enregistré : l'enseignant vérifie et valide.
"""
import base64
import difflib

from scolarite.import_eleves import norm

from . import claude

TYPES = {"image/jpeg", "image/png", "image/webp"}
TAILLE_MAX = 5 * 1024 * 1024

SYSTEME = (
    "Tu lis la photo d'une liste de notes d'élèves (feuille manuscrite, cahier ou tableau imprimé). "
    "Recopie chaque ligne : le nom tel qu'écrit, la note telle qu'écrite (nombre décimal, virgule ou point), "
    "et absent=true si la ligne indique une absence (abs, ABS, absent, —). Ne corrige ni n'invente aucun nom ; "
    "si une note est illisible, mets note=null et lisible=false."
)
SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["sur", "lignes"],
    "properties": {
        "sur": {"type": ["number", "null"], "description": "Barème indiqué sur la feuille, sinon null"},
        "lignes": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["nom", "note", "absent", "lisible"],
            "properties": {"nom": {"type": "string"}, "note": {"type": ["number", "null"]},
                           "absent": {"type": "boolean"}, "lisible": {"type": "boolean"}}}},
    },
}


def _cles(prenom, nom):
    a, b = norm(prenom), norm(nom)
    return {a + b, b + a, b, norm(f"{prenom[:1]}{nom}"), norm(f"{nom}{prenom[:1]}")}


def rapprocher(lignes, inscriptions):
    """Associe chaque nom lu à l'élève le plus proche (et unique) de la classe."""
    candidats = [(i, _cles(i.eleve.prenom, i.eleve.nom)) for i in inscriptions]
    pris, sortie = set(), []
    for l in lignes:
        lu = norm(l["nom"])
        meilleur, score = None, 0.0
        for insc, cles in candidats:
            s = max(difflib.SequenceMatcher(None, lu, c).ratio() for c in cles)
            if s > score:
                meilleur, score = insc, s
        ok = meilleur is not None and score >= 0.72 and meilleur.pk not in pris
        if ok:
            pris.add(meilleur.pk)
        sortie.append({"nom_lu": l["nom"], "note": l["note"], "absent": l["absent"], "lisible": l["lisible"],
                       "inscription": meilleur.pk if ok else None,
                       "eleve": f"{meilleur.eleve.prenom} {meilleur.eleve.nom}" if ok else None,
                       "confiance": round(score, 2)})
    return sortie


def lire(fichier, evaluation, inscriptions, utilisateur=None):
    if fichier.size > TAILLE_MAX:
        raise claude.IAIndisponible("Photo trop lourde (5 Mo au plus).")
    type_ = fichier.content_type if fichier.content_type in TYPES else "image/jpeg"
    donnees = base64.standard_b64encode(fichier.read()).decode()
    contenu = [{"type": "image", "source": {"type": "base64", "media_type": type_, "data": donnees}},
               {"type": "text", "text": f"Évaluation notée sur {evaluation.sur}. Recopie toutes les lignes."}]
    r = claude.generer_json("notes_photo", systeme=SYSTEME, contenu=contenu, schema=SCHEMA, effort="medium",
                            utilisateur=utilisateur)
    lignes = rapprocher(r.get("lignes", []), inscriptions)
    for l in lignes:  # note hors barème : on la laisse à vérifier
        if l["note"] is not None and not 0 <= l["note"] <= evaluation.sur:
            l["lisible"] = False
    return {"sur_lu": r.get("sur"), "lignes": lignes}
