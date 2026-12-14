"""Règles métier des dépenses : seuil de validation, petite caisse, lecture de facture, trésorerie."""
import base64
from collections import defaultdict
from datetime import date

from django.core.exceptions import ValidationError
from django.db.models import Sum
from django.utils import timezone

from .models import ApproPetiteCaisse, Depense, Fournisseur, ReglagesGestion

MOIS = ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."]


def solde_petite_caisse():
    entrees = ApproPetiteCaisse.objects.aggregate(t=Sum("montant"))["t"] or 0
    sorties = Depense.objects.filter(moyen=Depense.Moyen.PETITE_CAISSE, statut=Depense.Statut.VALIDEE).aggregate(t=Sum("montant"))["t"] or 0
    return entrees - sorties


def fournisseur_nomme(nom):
    nom = " ".join((nom or "").split())[:120]
    if not nom:
        return None
    return Fournisseur.objects.filter(nom__iexact=nom).first() or Fournisseur.objects.create(nom=nom)


def enregistrer(par, donnees, justificatif=(None, "")):
    """Crée la dépense. Sous le seuil elle est comptée tout de suite ; au-delà elle attend une seconde personne."""
    reglages = ReglagesGestion.actuels()
    try:
        montant = int(donnees.get("montant") or 0)
    except (TypeError, ValueError):
        montant = 0
    if montant <= 0:
        raise ValidationError("Indiquez le montant de la dépense.")
    libelle = " ".join((donnees.get("libelle") or "").split())[:160]
    if len(libelle) < 3:
        raise ValidationError("Décrivez la dépense en quelques mots.")
    categorie = donnees.get("categorie") or Depense.Categorie.AUTRE
    moyen = donnees.get("moyen") or Depense.Moyen.ESPECES
    if categorie not in Depense.Categorie.values or moyen not in Depense.Moyen.values:
        raise ValidationError("Catégorie ou moyen de paiement inconnu.")
    try:
        jour = date.fromisoformat(str(donnees.get("date"))) if donnees.get("date") else timezone.localdate()
    except ValueError:
        raise ValidationError("Date invalide.")
    if jour > timezone.localdate():
        raise ValidationError("Une dépense ne s'enregistre pas à une date future.")
    if moyen == Depense.Moyen.PETITE_CAISSE:
        if montant > reglages.plafond_petite_caisse:
            raise ValidationError(f"La petite caisse ne règle pas plus de {reglages.plafond_petite_caisse:,} FCFA par dépense."
                                  .replace(",", " "))
        if montant > solde_petite_caisse():
            raise ValidationError("La petite caisse ne contient pas assez : réapprovisionnez-la d'abord.")
    a_valider = montant > reglages.seuil_validation and not par.a_permission("depenses.valider")
    octets, mime = justificatif
    return Depense.objects.create(
        date=jour, libelle=libelle, categorie=categorie, montant=montant, moyen=moyen,
        fournisseur=fournisseur_nomme(donnees.get("fournisseur")), reference=(donnees.get("reference") or "").strip()[:80],
        note=(donnees.get("note") or "").strip()[:300], justificatif=octets, justificatif_mime=mime,
        lue_par_ia=bool(donnees.get("lue_par_ia")) and octets is not None, saisie_par=par,
        statut=Depense.Statut.ATTENTE if a_valider else Depense.Statut.VALIDEE,
        decidee_par=None if a_valider else par, decidee_le=None if a_valider else timezone.now())


def decider(depense, par, accepter, motif=""):
    if depense.statut != Depense.Statut.ATTENTE:
        raise ValidationError("Cette dépense a déjà été traitée.")
    if depense.saisie_par_id == par.pk:
        raise ValidationError("Vous ne pouvez pas valider une dépense que vous avez saisie : une autre personne doit le faire.")
    motif = (motif or "").strip()[:200]
    if not accepter and len(motif) < 5:
        raise ValidationError("Indiquez le motif du refus.")
    depense.statut = Depense.Statut.VALIDEE if accepter else Depense.Statut.REFUSEE
    depense.decidee_par, depense.decidee_le, depense.motif_refus = par, timezone.now(), "" if accepter else motif
    depense.save(update_fields=["statut", "decidee_par", "decidee_le", "motif_refus"])
    return depense


SCHEMA_FACTURE = {
    "type": "object", "additionalProperties": False,
    "required": ["lisible", "fournisseur", "date", "montant", "libelle", "categorie", "reference"],
    "properties": {
        "lisible": {"type": "boolean"},
        "fournisseur": {"type": "string"},
        "date": {"type": "string", "description": "AAAA-MM-JJ, ou vide si absente"},
        "montant": {"type": "integer", "description": "Total TTC à payer, en FCFA, sans décimales"},
        "libelle": {"type": "string", "description": "Objet de la facture en moins de 12 mots"},
        "categorie": {"type": "string", "enum": Depense.Categorie.values},
        "reference": {"type": "string", "description": "Numéro de facture ou de reçu, ou vide"},
    },
}


def lire_facture(octets, mime, utilisateur=None):
    """Photo d'une facture ou d'un reçu → champs proposés, toujours relus par la personne avant l'enregistrement."""
    from ia.claude import generer_json

    categories = "\n".join(f"- {v} : {l}" for v, l in Depense.Categorie.choices)
    r = generer_json(
        "facture", utilisateur=utilisateur, max_tokens=2000,
        systeme=("Tu lis la photo d'une facture, d'un reçu ou d'un ticket remis à une école privée au Sénégal. "
                 "Les montants sont en francs CFA (FCFA), sans centimes. Tu ne devines jamais : un champ illisible reste vide "
                 "(ou 0 pour le montant). Si l'image n'est pas une pièce comptable lisible, réponds lisible=false."),
        contenu=[
            {"type": "image", "source": {"type": "base64", "media_type": mime, "data": base64.b64encode(octets).decode()}},
            {"type": "text", "text": "Relève le fournisseur, la date, le total à payer, l'objet et le numéro de la pièce. "
                                     f"Classe-la dans une de ces catégories :\n{categories}"},
        ],
        schema=SCHEMA_FACTURE)
    try:
        jour = date.fromisoformat(r.get("date") or "")
        if jour > timezone.localdate():
            jour = None
    except ValueError:
        jour = None
    return {"lisible": bool(r.get("lisible")), "fournisseur": (r.get("fournisseur") or "")[:120], "date": jour,
            "montant": max(0, int(r.get("montant") or 0)), "libelle": (r.get("libelle") or "")[:160],
            "categorie": r.get("categorie") if r.get("categorie") in Depense.Categorie.values else "autre",
            "reference": (r.get("reference") or "")[:80]}


def tresorerie(debut, fin):
    """Ce qui entre (paiements des familles) et ce qui sort (dépenses validées), mois par mois."""
    from finances.models import Paiement

    mois = defaultdict(lambda: {"entrees": 0, "sorties": 0})
    for le, montant in Paiement.objects.filter(annule=False, encaisse_le__date__gte=debut, encaisse_le__date__lte=fin) \
            .values_list("encaisse_le", "montant"):
        j = timezone.localtime(le).date()
        mois[(j.year, j.month)]["entrees"] += montant
    valides = Depense.objects.filter(statut=Depense.Statut.VALIDEE, date__gte=debut, date__lte=fin)
    par_categorie = defaultdict(int)
    for jour, montant, categorie in valides.values_list("date", "montant", "categorie"):
        mois[(jour.year, jour.month)]["sorties"] += montant
        par_categorie[categorie] += montant
    lignes, (a, m) = [], (debut.year, debut.month)
    while (a, m) <= (min(fin, timezone.localdate()).year, min(fin, timezone.localdate()).month):
        v = mois[(a, m)]
        lignes.append({"mois": f"{a}-{m:02d}", "libelle": f"{MOIS[m - 1]} {a}", **v, "solde": v["entrees"] - v["sorties"]})
        a, m = (a + 1, 1) if m == 12 else (a, m + 1)
    entrees, sorties = sum(l["entrees"] for l in lignes), sum(l["sorties"] for l in lignes)
    libelles = dict(Depense.Categorie.choices)
    fournisseurs = (valides.filter(fournisseur__isnull=False).values("fournisseur__nom")
                    .annotate(total=Sum("montant")).order_by("-total")[:5])
    return {
        "entrees": entrees, "sorties": sorties, "solde": entrees - sorties, "mois": lignes,
        "categories": sorted(({"categorie": c, "libelle": libelles[c], "total": t,
                               "part": round(100 * t / sorties) if sorties else 0} for c, t in par_categorie.items()),
                             key=lambda x: -x["total"]),
        "fournisseurs": [{"nom": f["fournisseur__nom"], "total": f["total"]} for f in fournisseurs],
        "a_valider": Depense.objects.filter(statut=Depense.Statut.ATTENTE).count(),
        "petite_caisse": solde_petite_caisse(),
    }
