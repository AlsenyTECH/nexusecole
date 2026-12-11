"""
Appréciations du conseil de classe : proposées pour toute la classe, relues et corrigées par
l'enseignant ou le directeur avant le conseil (jamais publiées sans relecture).

Version par règles (toujours disponible) et version IA (plus nuancée). L'IA ne reçoit aucun nom :
chaque élève devient « E1, E2… » avec son sexe (accords), ses moyennes, son rang et ses absences.
"""
from pedagogie.models import Appreciation, Periode
from pedagogie.services import resultats_classe

from . import claude

MAX_LONGUEUR = 300


def _precedente(periode):
    return Periode.objects.filter(annee=periode.annee, fin__lt=periode.debut).order_by("-fin").first()


def profils(classe, periode):
    """Profils pseudonymisés : (cle, inscription, profil) – le profil ne contient ni nom ni identifiant."""
    res = resultats_classe(classe, periode)
    avant = _precedente(periode)
    moy_avant = {}
    if avant:
        moy_avant = {r["inscription"]: r["moyenne"] for r in resultats_classe(classe, avant)["eleves"]}
    from scolarite.models import Inscription
    sexes = dict(Inscription.objects.filter(pk__in=[r["inscription"] for r in res["eleves"]]).values_list("pk", "eleve__sexe"))
    sortie = []
    for i, r in enumerate(res["eleves"], start=1):
        matieres = [m for m in r["matieres"] if m["moyenne"] is not None]
        sortie.append((f"E{i}", r["inscription"], {
            "sexe": sexes.get(r["inscription"], ""), "moyenne": r["moyenne"], "rang": r["rang"], "effectif": res["effectif"],
            "moyenne_periode_precedente": moy_avant.get(r["inscription"]),
            "points_forts": [m["matiere"] for m in sorted(matieres, key=lambda m: -m["moyenne"])[:2] if m["moyenne"] >= res["bareme"] * 0.6],
            "points_faibles": [m["matiere"] for m in sorted(matieres, key=lambda m: m["moyenne"])[:2] if m["moyenne"] < res["bareme"] / 2],
            "absences": r["absences"], "absences_non_justifiees": r["absences"] - r["absences_justifiees"], "retards": r["retards"],
        }))
    return res, sortie


def par_regles(p, bareme):
    m = p["moyenne"]
    if m is None:
        return "Résultats insuffisants pour apprécier le travail de la période."
    e = "e" if p["sexe"] == "F" else ""
    r = m / bareme * 20
    if r >= 16:
        base = "Excellent trimestre, travail sérieux et régulier. Félicitations."
    elif r >= 14:
        base = "Très bon travail, continuez ainsi."
    elif r >= 12:
        base = "Bon ensemble, des efforts constants qui portent leurs fruits."
    elif r >= 10:
        base = "Résultats corrects mais fragiles : il faut fournir davantage d'efforts."
    elif r >= 8:
        base = f"Période difficile : un travail plus soutenu est indispensable. Élève à encourager{' et à accompagner' if not e else ', à accompagner'}."
    else:
        base = "Résultats très insuffisants : un sursaut est nécessaire, un suivi avec la famille est souhaité."
    ajouts = []
    prec = p["moyenne_periode_precedente"]
    if prec is not None:
        if m - prec >= 1:
            ajouts.append("Nette progression, bravo.")
        elif prec - m >= 1:
            ajouts.append("Résultats en baisse par rapport à la période précédente.")
    if p["points_faibles"] and r >= 10:
        ajouts.append(f"Attention en {' et '.join(p['points_faibles'])}.")
    if p["absences_non_justifiees"] >= 3:
        ajouts.append("Trop d'absences non justifiées.")
    elif p["retards"] >= 5:
        ajouts.append("Veiller à la ponctualité.")
    return " ".join([base, *ajouts])[:MAX_LONGUEUR]


SYSTEME = (
    "Tu rédiges les appréciations générales de bulletins scolaires pour un établissement d'Afrique de l'Ouest "
    "francophone (système sénégalais, notes sur le barème indiqué). Pour chaque élève (identifié par une clé "
    "comme E1), écris une appréciation en français, 1 à 2 phrases, 220 caractères au plus, au ton d'un conseil "
    "de classe : bienveillant, précis, exigeant si nécessaire. Appuie-toi uniquement sur les données fournies "
    "(moyenne, rang, évolution, matières fortes ou faibles, absences) ; n'invente rien. Accorde au féminin si "
    "sexe = F. N'écris jamais de nom ni la clé de l'élève, et ne cite pas la moyenne chiffrée. Varie les formulations."
)

SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["appreciations"],
    "properties": {"appreciations": {"type": "array", "items": {
        "type": "object", "additionalProperties": False, "required": ["cle", "texte"],
        "properties": {"cle": {"type": "string"}, "texte": {"type": "string"}}}}},
}


def proposer(classe, periode, *, avec_ia, utilisateur=None):
    """Renvoie {inscription: texte} et la source utilisée."""
    import json
    res, liste = profils(classe, periode)
    regles = {insc: par_regles(p, res["bareme"]) for _, insc, p in liste}
    if not avec_ia or not liste:
        return regles, Appreciation.Source.REGLES
    donnees = {"bareme": res["bareme"], "classe_niveau": classe.niveau, "periode": periode.nom,
               "moyenne_de_la_classe": res["statistiques"]["moyenne_classe"], "eleves": {cle: p for cle, _, p in liste}}
    sortie = claude.generer_json("appreciations", systeme=SYSTEME, contenu=json.dumps(donnees, ensure_ascii=False),
                                 schema=SCHEMA, effort="low", utilisateur=utilisateur)
    par_cle = {a["cle"]: a["texte"].strip()[:MAX_LONGUEUR] for a in sortie.get("appreciations", [])}
    textes = {insc: par_cle.get(cle) or regles[insc] for cle, insc, _ in liste}
    return textes, Appreciation.Source.IA
