"""
Calendrier du portefeuille des familles au Sénégal : quand relancer, quand s'abstenir.

Les fêtes musulmanes suivent le calendrier lunaire : on les calcule par le calendrier hégirien tabulaire,
exact à un ou deux jours près (la date réelle dépend de l'observation de la lune). C'est suffisant ici :
on ne s'en sert que pour repérer les semaines où les familles ont de grosses dépenses.
"""
from datetime import date, timedelta
from math import ceil

# (nom, mois hégirien, jour, jours « serrés » avant, jours après)
FETES = [
    ("la Tabaski", 12, 10, 21, 5),
    ("la Korité", 10, 1, 10, 3),
    ("le Magal de Touba", 2, 18, 7, 3),
    ("le Gamou", 3, 12, 5, 2),
]
JOUR_SALAIRES = 25  # la plupart des salaires tombent entre le 25 et le 5


def hegire_vers_gregorien(annee, mois, jour):
    jj = jour + ceil(29.5 * (mois - 1)) + (annee - 1) * 354 + (3 + 11 * annee) // 30 + 1948439
    return date.fromordinal(jj - 1721425)


def annee_hegirienne(jour):
    return int((jour.toordinal() + 1721425 - 1948439) / 354.367) + 1


def fetes_autour(jour):
    """Fêtes dont la période « serrée » touche les 60 jours autour de `jour` : [(nom, date, début, fin)]."""
    h = annee_hegirienne(jour)
    trouvees = []
    for a in (h - 1, h, h + 1):
        for nom, mois, j, avant, apres in FETES:
            d = hegire_vers_gregorien(a, mois, j)
            if abs((d - jour).days) <= 60:
                trouvees.append((nom, d, d - timedelta(days=avant), d + timedelta(days=apres)))
    return sorted(trouvees, key=lambda f: f[1])


def fenetre(jour):
    """
    Dit si `jour` est un bon moment pour relancer une famille, et sinon quand le faire.
    → {favorable, raison, prochain (date conseillée), fete (nom ou None)}
    """
    for nom, d, debut, fin in fetes_autour(jour):
        if debut <= jour <= fin:
            apres = fin + timedelta(days=1)
            return {"favorable": False, "fete": nom, "prochain": _vers_salaires(apres),
                    "raison": f"Les familles préparent {nom} (vers le {d.day}/{d.month}) : une relance maintenant a peu de chances d'aboutir."}
    if jour.day >= JOUR_SALAIRES or jour.day <= 5:
        return {"favorable": True, "fete": None, "prochain": jour,
                "raison": "Les salaires viennent de tomber : c'est le meilleur moment du mois pour relancer."}
    return {"favorable": False, "fete": None, "prochain": _vers_salaires(jour),
            "raison": f"Milieu de mois : les relances aboutissent mieux à partir du {JOUR_SALAIRES}, quand les salaires tombent."}


def _vers_salaires(jour):
    """Premier jour, à partir de `jour`, situé dans la fenêtre des salaires et hors période de fête."""
    for _ in range(90):
        if (jour.day >= JOUR_SALAIRES or jour.day <= 5) and not any(debut <= jour <= fin for _, _, debut, fin in fetes_autour(jour)):
            return jour
        jour += timedelta(days=1)
    return jour
