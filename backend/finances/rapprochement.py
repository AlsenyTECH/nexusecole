"""
Rapprochement automatique d'un relevé Wave / Orange Money / Free Money.

Le comptable exporte le relevé du compte marchand de l'école (Excel ou CSV) et l'envoie :
chaque crédit est rapproché d'un élève par le téléphone du payeur (parent connu de l'école)
et le reste dû. Il valide ensuite les propositions : les reçus sont émis comme au guichet.
Un relevé envoyé deux fois ne crée jamais deux reçus (la référence de transaction fait foi).
"""
import re
from collections import defaultdict

from django.core.exceptions import ValidationError

from scolarite.import_eleves import chiffres, norm, texte
from scolarite.models import AnneeScolaire, Eleve, Inscription, Responsable

from .models import Echeance, Paiement

COLONNES = {
    "montant": ["montant", "amount", "credit", "montantfcfa", "montantxof", "somme", "valeur", "montantrecu"],
    "telephone": ["telephone", "tel", "numero", "phone", "mobile", "expediteur", "contrepartie", "payeur", "client",
                  "numeroclient", "numerodutelephone", "msisdn", "de", "from", "sender", "emetteur"],
    "reference": ["reference", "ref", "id", "transactionid", "idtransaction", "transaction", "txid", "numerotransaction"],
    "date": ["date", "datetime", "dateheure", "horodatage", "timestamp", "dateoperation"],
    "nom": ["nom", "name", "nomclient", "nomdupayeur", "titulaire", "contrepartienom"],
}
MAX_LIGNES = 2000


def _colonnes(entete):
    vus = {}
    for i, c in enumerate(entete):
        n = norm(c)
        for champ, syn in COLONNES.items():
            if champ not in vus and (n in syn or any(n.startswith(s) for s in syn if len(s) > 3)):
                vus[champ] = i
                break
    return vus


def _montant(v):
    if isinstance(v, (int, float)):
        return int(v)
    s = re.sub(r"(?i)fcfa|xof|f\b|\s| |\xa0", "", texte(v))
    s = s.replace(",", ".") if s.count(",") == 1 and len(s.split(",")[1]) <= 2 else s.replace(",", "")
    try:
        return int(float(s))
    except ValueError:
        return None


def _annuaire():
    """9 derniers chiffres du téléphone → élèves (parents enregistrés + téléphone du dossier)."""
    par_tel = defaultdict(set)
    for r in Responsable.objects.prefetch_related("liens"):
        d = chiffres(r.telephone)
        if len(d) == 9:
            for lien in r.liens.all():
                par_tel[d].add(lien.eleve_id)
    for pk, tel in Eleve.objects.exclude(telephone_parent="").values_list("pk", "telephone_parent"):
        d = chiffres(tel)
        if len(d) == 9:
            par_tel[d].add(pk)
    return par_tel


def _dus():
    """Inscriptions actives de l'année en cours → reste dû."""
    annee = AnneeScolaire.objects.filter(active=True).first()
    qs = Echeance.objects.filter(inscription__statut=Inscription.Statut.ACTIVE)
    if annee:
        qs = qs.filter(inscription__annee=annee)
    dus = defaultdict(int)
    for e in qs.avec_soldes().filter(reste__gt=0):
        dus[e.inscription_id] += e.reste
    return dus


def analyser(lignes):
    entete_i, cols = None, {}
    for i, l in enumerate(lignes[:15]):
        c = _colonnes(l)
        if "montant" in c and len(c) >= 2:
            entete_i, cols = i, c
            break
    if entete_i is None:
        raise ValidationError("Colonnes introuvables : le relevé doit avoir au moins « Montant » et « Téléphone » (ou « Référence »).")
    if "telephone" not in cols:
        raise ValidationError("Colonne du téléphone du payeur introuvable dans le relevé.")
    corps = lignes[entete_i + 1:]
    if len(corps) > MAX_LIGNES:
        raise ValidationError(f"{MAX_LIGNES} opérations au plus par relevé.")

    annuaire, dus = _annuaire(), _dus()
    inscriptions = {i.pk: i for i in Inscription.objects.filter(pk__in=dus).select_related("eleve", "classe")}
    par_eleve = defaultdict(list)
    for i in inscriptions.values():
        par_eleve[i.eleve_id].append(i)
    refs_connues = set(Paiement.objects.exclude(reference="").filter(annule=False).values_list("reference", flat=True))

    def cell(l, champ):
        i = cols.get(champ)
        return l[i] if i is not None and i < len(l) else None

    resultat, vues = [], set()
    for n, l in enumerate(corps, start=entete_i + 2):
        montant = _montant(cell(l, "montant"))
        ref = texte(cell(l, "reference"))
        tel = chiffres(texte(cell(l, "telephone")))
        ligne = {"ligne": n, "montant": montant, "telephone": tel, "reference": ref, "date": texte(cell(l, "date"))[:19],
                 "nom": texte(cell(l, "nom"))[:80], "candidats": [], "inscription": None}
        if montant is None or montant <= 0:
            continue  # débit, frais ou ligne de total : ignoré
        if ref and (ref in refs_connues or ref in vues):
            ligne["statut"] = "deja"
        else:
            candidats = [i for e in annuaire.get(tel, ()) for i in par_eleve.get(e, ())]
            ligne["candidats"] = [{"inscription": i.pk, "eleve": f"{i.eleve.prenom} {i.eleve.nom}", "classe": i.classe.nom,
                                   "reste": dus[i.pk]} for i in candidats]
            if not candidats:
                ligne["statut"] = "inconnu"
            elif len(candidats) == 1:
                ligne["inscription"] = candidats[0].pk
                ligne["statut"] = "propose" if montant <= dus[candidats[0].pk] else "trop"
            else:
                # Plusieurs enfants : on propose celui dont le reste dû correspond exactement, sinon on laisse choisir
                exacts = [i for i in candidats if dus[i.pk] == montant]
                ligne["inscription"] = exacts[0].pk if len(exacts) == 1 else None
                ligne["statut"] = "propose" if ligne["inscription"] else "choix"
        if ref:
            vues.add(ref)
        resultat.append(ligne)
    bilan = defaultdict(int)
    for x in resultat:
        bilan[x["statut"]] += 1
    return {"lignes": resultat, "bilan": dict(bilan),
            "a_encaisser": sum(x["montant"] for x in resultat if x["statut"] == "propose")}


def appliquer(lignes, *, moyen, par):
    """Encaisse les lignes validées [{inscription, montant, reference}]. Ignore les références déjà encaissées."""
    from .services import encaisser
    if moyen not in Paiement.Moyen.values:
        raise ValidationError("Moyen de paiement inconnu.")
    faits, ignores, erreurs = [], 0, []
    for l in lignes:
        ref = texte(l.get("reference"))[:100]
        if ref and Paiement.objects.filter(reference=ref, annule=False).exists():
            ignores += 1
            continue
        insc = Inscription.objects.filter(pk=l.get("inscription")).first()
        if insc is None:
            erreurs.append({"ligne": l.get("ligne"), "erreur": "Élève non choisi."})
            continue
        try:
            p = encaisser(insc, montant=int(l.get("montant") or 0), moyen=moyen, encaisse_par=par, reference=ref,
                          observation="Rapprochement du relevé " + dict(Paiement.Moyen.choices)[moyen])
            faits.append({"ligne": l.get("ligne"), "numero_recu": p.numero_recu, "paiement": p.pk})
        except ValidationError as e:
            erreurs.append({"ligne": l.get("ligne"), "erreur": e.messages[0]})
    return {"encaisses": faits, "ignores": ignores, "erreurs": erreurs}
