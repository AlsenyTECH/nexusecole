"""
Calcul de la paie au Sénégal : IPRES, CSS, IPM, impôt sur le revenu, TRIMF, CFCE.

Le barème ci-dessous reprend les taux en usage (Code général des impôts, IPRES, CSS). Il est entièrement
modifiable par école (Réglages de la paie) : les taux changent, et l'accident du travail ou l'IPM dépendent
de chaque établissement. Un bulletin reste un document à faire vérifier par le comptable de l'école.
"""
from copy import deepcopy
from decimal import Decimal

BAREME = {
    "ipres_general": {"salarie": 5.6, "employeur": 8.4, "plafond": 432_000},
    "ipres_cadre": {"salarie": 2.4, "employeur": 3.6, "plafond": 1_296_000},
    "css_famille": {"employeur": 7.0, "plafond": 63_000},
    "css_accident": {"employeur": 1.0, "plafond": 63_000},
    "ipm": {"salarie": 0.0, "employeur": 0.0, "plafond": 250_000},
    "cfce": {"employeur": 3.0},
    "retenue_vacataire": 5.0,  # retenue à la source sur les vacations (prestataires)
    "abattement": {"taux": 30.0, "plafond_annuel": 900_000},
    # Impôt sur le revenu : (jusqu'à, taux %) sur le revenu annuel après abattement
    "tranches": [[630_000, 0], [1_500_000, 20], [4_000_000, 30], [8_000_000, 35], [13_500_000, 37], [None, 40]],
    # Réduction pour charges de famille : parts → (taux %, minimum, maximum) par an
    "reduction_parts": {"1": [0, 0, 0], "1.5": [10, 100_000, 300_000], "2": [15, 200_000, 650_000],
                        "2.5": [20, 300_000, 1_100_000], "3": [25, 400_000, 1_650_000], "3.5": [30, 500_000, 2_030_000],
                        "4": [35, 600_000, 2_490_000], "4.5": [40, 700_000, 2_755_000], "5": [45, 800_000, 3_180_000]},
    # TRIMF : (salaire brut annuel jusqu'à, montant annuel)
    "trimf": [[599_999, 900], [999_999, 3_600], [1_999_999, 4_800], [6_999_999, 12_000], [11_999_999, 18_000], [None, 36_000]],
}
# Ce que l'école peut régler depuis l'écran (le reste du barème se modifie par l'assistance)
REGLABLES = [
    ("ipres_general.salarie", "IPRES régime général — part du salarié (%)"),
    ("ipres_general.employeur", "IPRES régime général — part de l'employeur (%)"),
    ("ipres_general.plafond", "IPRES régime général — plafond mensuel (FCFA)"),
    ("ipres_cadre.salarie", "IPRES cadres — part du salarié (%)"),
    ("ipres_cadre.employeur", "IPRES cadres — part de l'employeur (%)"),
    ("css_famille.employeur", "CSS prestations familiales — employeur (%)"),
    ("css_accident.employeur", "CSS accidents du travail — employeur (%)"),
    ("css_famille.plafond", "CSS — plafond mensuel (FCFA)"),
    ("ipm.salarie", "IPM — part du salarié (%)"),
    ("ipm.employeur", "IPM — part de l'employeur (%)"),
    ("ipm.plafond", "IPM — plafond mensuel (FCFA)"),
    ("cfce.employeur", "CFCE — employeur (%)"),
    ("retenue_vacataire", "Retenue à la source sur les vacations (%)"),
]


def bareme(personnalise=None):
    b = deepcopy(BAREME)
    for cle, valeur in (personnalise or {}).items():
        if isinstance(valeur, dict) and isinstance(b.get(cle), dict):
            b[cle].update(valeur)
        else:
            b[cle] = valeur
    b["css_accident"]["plafond"] = b["css_famille"]["plafond"]
    return b


def lire(b, chemin):
    v = b
    for partie in chemin.split("."):
        v = v[partie]
    return v


def ecrire(personnalise, chemin, valeur):
    parties = chemin.split(".")
    if len(parties) == 1:
        personnalise[chemin] = valeur
    else:
        personnalise.setdefault(parties[0], {})[parties[1]] = valeur


def _pct(base, taux):
    return int(round(base * taux / 100))


def impot_annuel(brut_imposable_annuel, parts, b):
    abattement = min(_pct(brut_imposable_annuel, b["abattement"]["taux"]), b["abattement"]["plafond_annuel"])
    revenu = max(0, brut_imposable_annuel - abattement)
    impot, bas = 0, 0
    for haut, taux in b["tranches"]:
        if haut is None or revenu <= haut:
            impot += (revenu - bas) * taux / 100
            break
        impot += (haut - bas) * taux / 100
        bas = haut
    cle = str(Decimal(str(parts)).normalize())
    taux, mini, maxi = b["reduction_parts"].get(cle, [0, 0, 0])
    reduction = min(max(impot * taux / 100, mini), maxi) if taux else 0
    return max(0, int(round(impot - reduction)))


def trimf_annuelle(brut_annuel, b):
    for haut, montant in b["trimf"]:
        if haut is None or brut_annuel <= haut:
            return montant
    return 0


def calculer(employe, *, heures=0, heures_prevues=0, heures_absence=0, primes=0, retenue=0, personnalise=None):
    """
    → {brut, net, charges_patronales, lignes: [{code, libelle, base, taux, salarie, employeur}], alertes}
    Vacataire : heures × taux horaire, moins la retenue à la source. Permanent : salaire de base, cotisations et impôt.
    """
    b = bareme(personnalise)
    lignes, alertes = [], []

    def ligne(code, libelle, base=0, taux=None, salarie=0, employeur=0, gain=0):
        lignes.append({"code": code, "libelle": libelle, "base": int(base), "taux": taux, "gain": int(gain),
                       "salarie": int(salarie), "employeur": int(employeur)})

    if employe.a_l_heure:
        vacation = int(round(float(heures) * employe.taux_horaire))
        brut = vacation + primes
        ligne("vacation", f"Vacations : {float(heures):g} h × {employe.taux_horaire:,} FCFA".replace(",", " "), gain=vacation)
        if primes:
            ligne("primes", "Primes", gain=primes)
        source = _pct(brut, b["retenue_vacataire"])
        if source:
            ligne("retenue_source", "Retenue à la source", brut, b["retenue_vacataire"], salarie=source)
        if not employe.taux_horaire:
            alertes.append("Taux horaire non renseigné")
        patronales = 0
    else:
        ligne("base", "Salaire de base", gain=employe.salaire_base)
        deduction = 0
        if heures_absence and heures_prevues:
            deduction = int(round(employe.salaire_base * float(heures_absence) / float(heures_prevues)))
            ligne("absences", f"Absences non justifiées : {float(heures_absence):g} h sur {float(heures_prevues):g} h", gain=-deduction)
        if primes:
            ligne("primes", "Primes", gain=primes)
        brut = max(0, employe.salaire_base - deduction + primes)
        if not employe.salaire_base:
            alertes.append("Salaire de base non renseigné")

        def cotisation(code, libelle, regle):
            base = min(brut, regle["plafond"]) if regle.get("plafond") else brut
            s, e = _pct(base, regle.get("salarie", 0)), _pct(base, regle.get("employeur", 0))
            if s or e:
                ligne(code, libelle, base, regle.get("salarie") or regle.get("employeur"), salarie=s, employeur=e)

        cotisation("ipres_general", "IPRES — régime général", b["ipres_general"])
        if employe.cadre:
            cotisation("ipres_cadre", "IPRES — régime complémentaire des cadres", b["ipres_cadre"])
        cotisation("css_famille", "CSS — prestations familiales", b["css_famille"])
        cotisation("css_accident", "CSS — accidents du travail", b["css_accident"])
        cotisation("ipm", "IPM — assurance maladie", b["ipm"])
        cotisation("cfce", "CFCE — contribution forfaitaire de l'employeur", b["cfce"])
        ir = int(round(impot_annuel(brut * 12, employe.parts, b) / 12))
        if ir:
            ligne("ir", f"Impôt sur le revenu ({float(employe.parts):g} part{'s' if employe.parts > 1 else ''})", brut, None, salarie=ir)
        trimf = int(round(trimf_annuelle(brut * 12, b) / 12)) if brut else 0
        if trimf:
            ligne("trimf", "TRIMF", brut, None, salarie=trimf)
        if employe.indemnite_transport:
            ligne("transport", "Indemnité de transport (non soumise)", gain=employe.indemnite_transport)
        patronales = sum(l["employeur"] for l in lignes)

    if retenue:
        ligne("retenue", "Avance ou retenue", salarie=retenue)
    if alerte := employe.alerte_cumul():
        alertes.append(alerte)
    net = sum(l["gain"] for l in lignes) - sum(l["salarie"] for l in lignes)
    return {"brut": brut, "net": net, "charges_patronales": patronales, "lignes": lignes, "alertes": alertes}
