"""Règles métier des frais scolaires : génération des échéances, encaissement, annulation."""
from datetime import date

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from .models import CompteurRecu, Echeance, Frais, Imputation, Paiement, Souscription

MOIS = ["", "janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août",
        "septembre", "octobre", "novembre", "décembre"]


def ajouter_mois(d: date, n: int) -> date:
    mois = d.month - 1 + n
    annee, mois = d.year + mois // 12, mois % 12 + 1
    jours = [31, 29 if annee % 4 == 0 and (annee % 100 or annee % 400 == 0) else 28,
             31, 30, 31, 30, 31, 31, 30, 31, 30, 31][mois - 1]
    return date(annee, mois, min(d.day, jours))


def montant_apres_reduction(frais, inscription):
    if frais.categorie == Frais.Categorie.SCOLARITE and inscription.reduction_pct:
        return round(frais.montant * (100 - inscription.reduction_pct) / 100)
    return frais.montant


@transaction.atomic
def generer_echeances(inscription):
    """Crée les échéances d'une inscription depuis la grille. Idempotent : un frais déjà généré est ignoré."""
    deja = set(inscription.echeances.exclude(frais=None).values_list("frais_id", flat=True))
    a_creer = []
    for frais in Frais.objects.filter(annee=inscription.annee, actif=True, obligatoire=True):
        if frais.pk in deja or not frais.concerne(inscription.classe):
            continue
        a_creer += _echeances(inscription, frais)
    Echeance.objects.bulk_create(a_creer)
    return len(a_creer)


def _echeances(inscription, frais, depuis=None):
    """Échéances d'un frais pour une inscription ; `depuis` : seulement les mois à partir de cette date."""
    montant = montant_apres_reduction(frais, inscription)
    if montant == 0:
        return []
    if frais.periodicite == Frais.Periodicite.MENSUEL:
        dates = [ajouter_mois(frais.premiere_echeance, i) for i in range(frais.nombre_echeances)]
        if depuis:
            dates = [d for d in dates if (d.year, d.month) >= (depuis.year, depuis.month)]
        return [Echeance(inscription=inscription, frais=frais, montant=montant, date_limite=d,
                         libelle=f"{frais.libelle} – {MOIS[d.month]} {d.year}") for d in dates]
    limite = max(frais.premiere_echeance, depuis) if depuis else frais.premiere_echeance
    return [Echeance(inscription=inscription, frais=frais, montant=montant, date_limite=limite, libelle=frais.libelle)]


# --------------------------------------------------------------------------- #
# Services à la carte
# --------------------------------------------------------------------------- #
@transaction.atomic
def souscrire(inscription, frais, *, par, depuis=None):
    """Inscrit l'élève à un service : échéances du mois en cours jusqu'à la fin (pas de rattrapage des mois passés)."""
    depuis = depuis or timezone.localdate()
    if frais.obligatoire:
        raise ValidationError("Ce frais est obligatoire : il est déjà dû par tous les élèves concernés.")
    if not frais.actif or frais.annee_id != inscription.annee_id:
        raise ValidationError("Ce service n'est pas proposé pour l'année de l'inscription.")
    if not frais.concerne(inscription.classe):
        raise ValidationError("Ce service n'est pas proposé pour le niveau de l'élève.")
    if Souscription.objects.filter(inscription=inscription, frais=frais, fin__isnull=True).exists():
        raise ValidationError("L'élève est déjà inscrit à ce service.")
    souscription = Souscription.objects.create(inscription=inscription, frais=frais, debut=depuis, par=par)
    # Une souscription précédente (désinscrit puis réinscrit) a peut-être laissé des échéances déjà payées
    existantes = set(inscription.echeances.filter(frais=frais).values_list("date_limite", flat=True))
    Echeance.objects.bulk_create([e for e in _echeances(inscription, frais, depuis) if e.date_limite not in existantes])
    return souscription


@transaction.atomic
def desinscrire(souscription, *, fin=None):
    """
    Arrête un service : les échéances à venir qui n'ont reçu aucun paiement sont retirées ;
    celles déjà échues ou (même partiellement) payées restent dues / acquises.
    """
    if souscription.fin:
        raise ValidationError("Cette souscription est déjà arrêtée.")
    fin = fin or timezone.localdate()
    souscription.fin = fin
    souscription.save(update_fields=["fin"])
    a_retirer = souscription.inscription.echeances.filter(frais=souscription.frais, date_limite__gt=fin, imputations__isnull=True)
    n = a_retirer.count()
    a_retirer.delete()
    return n


def _prochain_numero_recu():
    annee = timezone.localdate().year
    CompteurRecu.objects.get_or_create(annee=annee)
    compteur = CompteurRecu.objects.select_for_update().get(annee=annee)  # sérialise les encaissements
    compteur.dernier += 1
    compteur.save(update_fields=["dernier"])
    return f"R-{annee}-{compteur.dernier:06d}"


@transaction.atomic
def encaisser(inscription, *, montant, moyen, encaisse_par, reference="", observation="", echeances=None):
    """
    Enregistre un paiement et l'impute aux échéances : les plus anciennes d'abord,
    ou uniquement celles choisies (`echeances` : liste d'ids). Refuse tout trop-perçu.
    """
    if montant <= 0:
        raise ValidationError("Le montant doit être positif.")

    # Verrouille les échéances de l'élève : deux caisses ne peuvent pas imputer la même échéance en même temps
    ids_verrouilles = list(
        Echeance.objects.select_for_update().filter(inscription=inscription).values_list("id", flat=True)
    )
    qs = Echeance.objects.filter(id__in=ids_verrouilles).avec_soldes().filter(reste__gt=0).order_by("date_limite", "id")
    if echeances:
        qs = qs.filter(id__in=echeances)
    a_imputer = list(qs)

    reste_total = sum(e.reste for e in a_imputer)
    if reste_total == 0:
        raise ValidationError("Aucune échéance à régler.")
    if montant > reste_total:
        raise ValidationError(f"Le montant dépasse le reste dû ({reste_total} FCFA).")

    paiement = Paiement.objects.create(
        inscription=inscription, numero_recu=_prochain_numero_recu(), montant=montant, moyen=moyen,
        reference=reference, observation=observation, encaisse_par=encaisse_par,
    )
    restant = montant
    imputations = []
    for e in a_imputer:
        part = min(restant, e.reste)
        imputations.append(Imputation(paiement=paiement, echeance=e, montant=part))
        restant -= part
        if restant == 0:
            break
    Imputation.objects.bulk_create(imputations)
    if moyen == Paiement.Moyen.PORTEFEUILLE:
        from carte.services import debiter

        debiter(inscription.eleve, montant, type_="frais", libelle=f"Frais scolaires – reçu {paiement.numero_recu}",
                reference=paiement.numero_recu, par=encaisse_par, achat=False)
    # Reçu envoyé au parent (WhatsApp / SMS) une fois le paiement validé en base
    from django.db import transaction as tx

    from messagerie.services import apres_paiement
    tx.on_commit(lambda: apres_paiement(paiement))
    return paiement


@transaction.atomic
def demander_annulation(paiement, *, motif, par):
    """Première signature : la personne qui a encaissé (ou un caissier) signale l'erreur et donne le motif."""
    paiement = Paiement.objects.select_for_update().get(pk=paiement.pk)
    if paiement.annule:
        raise ValidationError("Ce paiement est déjà annulé.")
    if not (motif or "").strip():
        raise ValidationError("Le motif d'annulation est obligatoire.")
    if paiement.annulation_demandee_le:
        raise ValidationError("L'annulation de ce paiement est déjà demandée : elle attend la validation d'un responsable.")
    paiement.motif_annulation = motif.strip()
    paiement.annulation_demandee_par = par
    paiement.annulation_demandee_le = timezone.now()
    paiement.save(update_fields=["motif_annulation", "annulation_demandee_par", "annulation_demandee_le"])
    return paiement


@transaction.atomic
def annuler_paiement(paiement, *, motif, par):
    """Seconde signature : jamais la personne qui a encaissé, ni celle qui a demandé l'annulation."""
    paiement = Paiement.objects.select_for_update().get(pk=paiement.pk)
    if paiement.annule:
        raise ValidationError("Ce paiement est déjà annulé.")
    if paiement.encaisse_par_id == par.pk:
        raise ValidationError("Vous avez encaissé ce paiement : une autre personne doit valider son annulation.")
    if paiement.annulation_demandee_par_id == par.pk:
        raise ValidationError("Vous avez demandé cette annulation : une autre personne doit la valider.")
    motif = (motif or "").strip() or paiement.motif_annulation
    if not motif:
        raise ValidationError("Le motif d'annulation est obligatoire.")
    paiement.annule = True
    paiement.motif_annulation = motif
    paiement.annule_par = par
    paiement.annule_le = timezone.now()
    paiement.save(update_fields=["annule", "motif_annulation", "annule_par", "annule_le"])
    if paiement.moyen == Paiement.Moyen.PORTEFEUILLE:  # l'argent revient sur la carte
        from carte.services import crediter

        crediter(paiement.inscription.eleve, paiement.montant, type_="remboursement",
                 libelle=f"Annulation du reçu {paiement.numero_recu}", reference=paiement.numero_recu, par=par)
    return paiement


def situation(inscription):
    echeances = list(inscription.echeances.avec_soldes())
    aujourd_hui = timezone.localdate()
    total = sum(e.montant for e in echeances)
    paye = sum(e.paye for e in echeances)
    en_retard = sum(e.reste for e in echeances if e.date_limite < aujourd_hui)
    return {"total": total, "paye": paye, "reste": total - paye, "en_retard": en_retard, "echeances": echeances}


# --------------------------------------------------------------------------- #
# Échéancier souple
# --------------------------------------------------------------------------- #
def plan_echelonnement(total, nombre, premiere, intervalle_mois=1):
    """Répartit `total` en `nombre` échéances (arrondies à 500 FCFA, l'écart sur la dernière)."""
    if not 1 <= nombre <= 24:
        raise ValidationError("Entre 1 et 24 échéances.")
    if not 1 <= intervalle_mois <= 6:
        raise ValidationError("Intervalle entre 1 et 6 mois.")
    part = (total // nombre) // 500 * 500 or total // nombre
    montants = [part] * (nombre - 1) + [total - part * (nombre - 1)]
    return [{"libelle": f"Échéancier {i + 1}/{nombre}", "montant": m, "date_limite": ajouter_mois(premiere, i * intervalle_mois)}
            for i, m in enumerate(montants) if m > 0]


@transaction.atomic
def reechelonner(inscription, *, nombre, premiere, intervalle_mois=1):
    """
    Réétale tout ce qui reste dû en `nombre` nouvelles échéances. La somme due est conservée au franc près ;
    les parts déjà payées restent acquises (l'échéance partiellement payée est ramenée à ce qui a été payé).
    """
    from carte.models import DemandeRecharge

    ids = list(Echeance.objects.select_for_update().filter(inscription=inscription).values_list("id", flat=True))
    ouvertes = [e for e in Echeance.objects.filter(id__in=ids).avec_soldes() if e.reste > 0]
    if not ouvertes:
        raise ValidationError("Rien à réétaler : tout est payé.")
    if DemandeRecharge.objects.filter(echeance__in=ouvertes, statut=DemandeRecharge.Statut.EN_ATTENTE).exists():
        raise ValidationError("Un paiement en ligne est en cours sur une de ces échéances : réessayez plus tard.")
    total = sum(e.reste for e in ouvertes)
    plan = plan_echelonnement(total, nombre, premiere, intervalle_mois)
    for e in ouvertes:
        if e.paye == 0 and not e.imputations.exists() and not e.demandes_mobiles.exists():
            e.delete()
        else:
            Echeance.objects.filter(pk=e.pk).update(montant=e.paye)
    nouvelles = [Echeance.objects.create(inscription=inscription, frais=None, **p) for p in plan]
    return total, nouvelles


# --------------------------------------------------------------------------- #
# Clôture de caisse à l'aveugle et contrôle des anomalies
# --------------------------------------------------------------------------- #
def especes_attendues(caissier, debut, fin):
    """Espèces que le caissier doit avoir en main : frais encaissés + recharges de porte-monnaie au guichet."""
    from django.db.models import Count, Sum

    from carte.models import Mouvement

    p = Paiement.objects.filter(encaisse_par=caissier, moyen=Paiement.Moyen.ESPECES, annule=False,
                                encaisse_le__gt=debut, encaisse_le__lte=fin).aggregate(t=Sum("montant"), n=Count("id"))
    r = Mouvement.objects.filter(par=caissier, type=Mouvement.Type.RECHARGE, moyen="especes",
                                 le__gt=debut, le__lte=fin).aggregate(t=Sum("montant"), n=Count("id"))
    return (p["t"] or 0) + (r["t"] or 0), (p["n"] or 0) + (r["n"] or 0)


@transaction.atomic
def cloturer_caisse(caissier, *, declare, observation=""):
    from datetime import datetime, time as heure

    from .models import ClotureCaisse

    derniere = ClotureCaisse.objects.select_for_update().filter(caissier=caissier).order_by("-le").first()
    maintenant = timezone.now()
    debut_du_jour = timezone.make_aware(datetime.combine(timezone.localdate(), heure.min))
    debut = derniere.le if derniere and derniere.le > debut_du_jour - timezone.timedelta(days=31) else debut_du_jour
    attendu, n = especes_attendues(caissier, debut, maintenant)
    return ClotureCaisse.objects.create(caissier=caissier, debut=debut, declare=declare, attendu=attendu,
                                        nombre_operations=n, observation=(observation or "").strip()[:200])


def recus_manquants(annee=None):
    """Numéros de reçus sautés : le compteur est transactionnel, un trou signale une suppression en base."""
    annee = annee or timezone.localdate().year
    compteur = CompteurRecu.objects.filter(annee=annee).first()
    if not compteur:
        return []
    prefixe = f"R-{annee}-"
    presents = {int(n[len(prefixe):]) for n in Paiement.objects.filter(numero_recu__startswith=prefixe)
                .values_list("numero_recu", flat=True) if n[len(prefixe):].isdigit()}
    return [f"{prefixe}{i:06d}" for i in range(1, compteur.dernier + 1) if i not in presents][:50]


# --------------------------------------------------------------------------- #
# Guichet
# --------------------------------------------------------------------------- #
def ma_caisse(caissier, jour=None):
    """
    Ce que la personne a elle-même encaissé aujourd'hui (jamais la caisse des collègues).

    Sans le droit de voir la caisse (frais.rapports ou caisse.superviser), les espèces ne sont pas chiffrées :
    la clôture se fait à l'aveugle, le montant attendu ne doit donc pas s'afficher au guichet. Le total général
    est masqué lui aussi, sinon il suffirait d'en retirer les paiements mobiles.
    """
    from django.db.models import Count, Min, Sum

    from .models import ClotureCaisse

    jour = jour or timezone.localdate()
    masquees = not (caissier.a_permission("frais.rapports") or caissier.a_permission("caisse.superviser"))
    miens = Paiement.objects.filter(encaisse_par=caissier, encaisse_le__date=jour, annule=False)
    libelles = dict(Paiement.Moyen.choices)
    par_moyen = list(miens.values("moyen").annotate(total=Sum("montant"), nombre=Count("id")).order_by("-total", "moyen"))
    return {
        "nombre": sum(m["nombre"] for m in par_moyen),
        "total": None if masquees else sum(m["total"] for m in par_moyen),
        "especes_masquees": masquees,
        "par_moyen": [{"moyen": m["moyen"], "libelle": libelles.get(m["moyen"], m["moyen"]), "nombre": m["nombre"],
                       "total": None if masquees and m["moyen"] == Paiement.Moyen.ESPECES else m["total"]} for m in par_moyen],
        "premier_recu": miens.aggregate(d=Min("encaisse_le"))["d"],
        "derniere_cloture": ClotureCaisse.objects.filter(caissier=caissier).order_by("-le").values_list("le", flat=True).first(),
        "derniers": [{"id": x.id, "numero_recu": x.numero_recu, "eleve": str(x.inscription.eleve), "montant": x.montant,
                      "moyen": x.get_moyen_display(), "encaisse_le": x.encaisse_le}
                     for x in miens.select_related("inscription__eleve")[:5]],
    }


def file_du_guichet(utilisateur, jour=None, limite=8):
    """
    Qui est attendu au guichet : les élèves dont une échéance tombe cette semaine (du lundi au dimanche) ;
    s'il n'y en a aucune, les retards les plus récents. Limité aux classes que la personne voit.
    """
    from datetime import timedelta

    from scolarite.models import Inscription
    from scolarite.perimetre import filtrer

    jour = jour or timezone.localdate()
    lundi = jour - timedelta(days=jour.weekday())
    ouvertes = filtrer(Echeance.objects.filter(inscription__statut=Inscription.Statut.ACTIVE), utilisateur, "inscription__classe") \
        .avec_soldes().filter(reste__gt=0)
    periode = "semaine"
    lignes = list(ouvertes.filter(date_limite__gte=lundi, date_limite__lte=lundi + timedelta(days=6))
                  .values_list("inscription_id", "reste", "date_limite"))
    if not lignes:
        periode = "retards"
        lignes = list(ouvertes.filter(date_limite__lt=jour).values_list("inscription_id", "reste", "date_limite"))
    # Par élève : ce qu'il doit, et la date qui compte (la première de la semaine, ou le retard le plus récent)
    dus = {}
    for inscription, reste, limite_le in lignes:
        du, le = dus.get(inscription, (0, limite_le))
        dus[inscription] = (du + reste, min(le, limite_le) if periode == "semaine" else max(le, limite_le))
    if periode == "semaine":
        ordre = sorted(dus.items(), key=lambda x: (x[1][1], -x[1][0], x[0]))
    else:
        ordre = sorted(dus.items(), key=lambda x: (-x[1][1].toordinal(), -x[1][0], x[0]))
    fiches = Inscription.objects.select_related("eleve", "classe").in_bulk([i for i, _ in ordre[:limite]])
    return {
        "periode": periode, "eleves": len(dus), "montant": sum(du for du, _ in dus.values()),
        "lignes": [{"inscription": i, "eleve": f"{fiches[i].eleve.prenom} {fiches[i].eleve.nom}", "matricule": fiches[i].eleve.matricule,
                    "classe": fiches[i].classe.nom, "du": du, "date": le} for i, (du, le) in ordre[:limite]],
    }
