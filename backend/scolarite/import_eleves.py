"""
Import des élèves et de leurs parents depuis Excel (.xlsx) ou CSV.

Deux temps, sans état côté serveur : le même fichier est envoyé
1. pour l'aperçu (rien n'est écrit) : colonnes reconnues, chaque ligne avec son statut et ses erreurs ;
2. avec « confirmer=1 » : les lignes valides sont créées (élève, parents, inscription dans la classe et échéances).

Les colonnes sont reconnues par leur intitulé, quelle que soit la casse ou l'accentuation (« Prénom », « prenom »,
« PRENOMS », « Date de naissance », « Né(e) le »…). Les frères et sœurs partagent le même parent (même téléphone).
"""
import csv
import io
import re
import unicodedata
from datetime import date, datetime

from django.db import transaction
from django.http import HttpResponse
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from clients.models import Module
from comptes.permissions import AbonnementValide, permission

from . import services
from .models import AnneeScolaire, Classe, Eleve, Inscription, LienResponsable, Responsable

TAILLE_MAX = 5 * 1024 * 1024
LIGNES_MAX = 3000

# champ → intitulés acceptés (normalisés : minuscules, sans accents ni ponctuation)
SYNONYMES = {
    "matricule": ["matricule", "numero", "nmatricule", "numeromatricule"],
    "ien": ["ien", "identifiantnational", "identifianteleve", "identifiantnationaldeleleve"],
    "prenom": ["prenom", "prenoms", "prenomeleve", "prenomsdeleleve", "prenomdeleleve"],
    "nom": ["nom", "nomeleve", "nomdeleleve", "nomdefamille"],
    "nom_complet": ["nomcomplet", "prenometnom", "nomprenom", "nometprenom", "eleve", "nomsetprenoms", "prenomsetnom"],
    "sexe": ["sexe", "genre", "sx", "fg", "mf"],
    "date_naissance": ["datedenaissance", "datenaissance", "nele", "neele", "nee", "ddn", "naissance"],
    "lieu_naissance": ["lieudenaissance", "lieunaissance", "lieu", "nea", "neea"],
    "classe": ["classe", "classes", "niveauclasse", "salle"],
    "adresse": ["adresse", "quartier", "domicile"],
    "nationalite": ["nationalite"],
    "p1_lien": ["lien", "lienparent", "parentlien", "lienparente", "parente", "qualite"],
    "p1_prenom": ["prenomparent", "parentprenom", "prenomdupere", "prenomtuteur", "prenomduparent"],
    "p1_nom": ["nomparent", "parentnom", "nomduparent", "parent", "tuteur", "nomtuteur", "parentoututeur", "nomdupere",
               "parenttuteur", "parents", "nomduparentoututeur", "nomparenttuteur", "responsable", "nomresponsable"],
    "p1_telephone": ["telephone", "tel", "telephoneparent", "telparent", "parenttelephone", "contact", "portable",
                     "telephonedupere", "telephoneduparent", "numerodetelephone", "telephonetuteur"],
    "p1_email": ["email", "mail", "emailparent", "courriel", "parentemail"],
    "p2_lien": ["lienparent2", "parent2lien", "lien2"],
    "p2_prenom": ["prenomparent2", "parent2prenom", "prenomdelamere"],
    "p2_nom": ["nomparent2", "parent2nom", "parent2", "nomdelamere", "mere"],
    "p2_telephone": ["telephoneparent2", "telparent2", "parent2telephone", "telephone2", "tel2", "telephonedelamere"],
}
LIBELLES = {
    "matricule": "Matricule", "ien": "IEN", "prenom": "Prénom", "nom": "Nom", "nom_complet": "Nom complet", "sexe": "Sexe",
    "date_naissance": "Date de naissance", "lieu_naissance": "Lieu de naissance", "classe": "Classe", "adresse": "Adresse",
    "nationalite": "Nationalité", "p1_lien": "Parent – lien", "p1_prenom": "Parent – prénom", "p1_nom": "Parent – nom",
    "p1_telephone": "Parent – téléphone", "p1_email": "Parent – e-mail", "p2_lien": "Parent 2 – lien",
    "p2_prenom": "Parent 2 – prénom", "p2_nom": "Parent 2 – nom", "p2_telephone": "Parent 2 – téléphone",
}
MODELE = ["Matricule", "IEN", "Prénom", "Nom", "Sexe", "Date de naissance", "Lieu de naissance", "Classe",
          "Lien parent", "Prénom parent", "Nom parent", "Téléphone parent", "Email parent",
          "Lien parent 2", "Prénom parent 2", "Nom parent 2", "Téléphone parent 2"]
LIENS = {"pere": "pere", "papa": "pere", "p": "pere", "mere": "mere", "maman": "mere", "m": "mere", "tuteur": "tuteur",
         "tutrice": "tuteur", "tuteurlegal": "tuteur", "t": "tuteur", "oncle": "autre", "tante": "autre",
         "grandpere": "autre", "grandmere": "autre", "frere": "autre", "soeur": "autre", "autre": "autre"}


def norm(v):
    v = unicodedata.normalize("NFKD", str(v or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]", "", v)


def texte(v):
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return re.sub(r"\s+", " ", str(v)).strip()


def chiffres(tel):
    d = re.sub(r"\D", "", tel or "")
    return d[-9:] if len(d) >= 9 else d


# --------------------------------------------------------------------------- #
# Lecture du fichier
# --------------------------------------------------------------------------- #
def lire(fichier):
    """Renvoie la liste des lignes (listes de cellules), entête comprise."""
    if fichier.size > TAILLE_MAX:
        raise ValidationError({"fichier": "Fichier trop volumineux (5 Mo au plus)."})
    nom = (fichier.name or "").lower()
    contenu = fichier.read()
    if nom.endswith((".xlsx", ".xlsm")) or contenu[:2] == b"PK":
        from openpyxl import load_workbook
        try:
            classeur = load_workbook(io.BytesIO(contenu), read_only=True, data_only=True)
        except Exception:
            raise ValidationError({"fichier": "Classeur Excel illisible. Enregistrez-le au format .xlsx ou .csv."})
        feuille = classeur.worksheets[0]
        lignes = [list(r) for r in feuille.iter_rows(values_only=True)]
    elif nom.endswith((".csv", ".txt")):
        for enc in ("utf-8-sig", "cp1252", "latin-1"):
            try:
                brut = contenu.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        try:
            dialecte = csv.Sniffer().sniff(brut[:4000], delimiters=";,\t")
        except csv.Error:
            class dialecte(csv.excel):  # noqa: N801
                delimiter = ";"
        lignes = list(csv.reader(io.StringIO(brut), dialecte))
    elif nom.endswith(".xls"):
        raise ValidationError({"fichier": "Ancien format Excel (.xls) : ouvrez-le et « Enregistrer sous » .xlsx."})
    else:
        raise ValidationError({"fichier": "Envoyez un fichier Excel (.xlsx) ou CSV."})
    lignes = [r for r in lignes if any(texte(c) for c in r)]
    if len(lignes) > LIGNES_MAX + 1:
        raise ValidationError({"fichier": f"{LIGNES_MAX} élèves au plus par import : découpez le fichier."})
    return lignes


def reconnaitre(entete):
    """Associe chaque champ à l'indice de sa colonne. L'entête peut ne pas être sur la première ligne."""
    index = {}
    for i, titre in enumerate(entete):
        n = norm(titre)
        if not n:
            continue
        for champ, noms in SYNONYMES.items():
            if champ not in index and n in noms:
                index[champ] = i
                break
    # Second passage : « Nom du parent / tuteur » … reconnu par inclusion
    for i, titre in enumerate(entete):
        n = norm(titre)
        if i in index.values() or not n:
            continue
        if "parent" in n or "tuteur" in n or "pere" in n:
            cible = ("p2_" if "2" in n or "mere" in n else "p1_")
            for suffixe, motif in (("telephone", "tel"), ("prenom", "prenom"), ("nom", "nom"), ("email", "mail"), ("lien", "lien")):
                if motif in n and cible + suffixe not in index:
                    index[cible + suffixe] = i
                    break
            else:
                if cible + "nom" not in index:  # « Parent / tuteur » : le nom de la personne
                    index[cible + "nom"] = i
        elif "telephone" in n and "p1_telephone" not in index:
            index["p1_telephone"] = i
    return index


def trouver_entete(lignes):
    for k, ligne in enumerate(lignes[:10]):
        idx = reconnaitre(ligne)
        if ("nom" in idx or "nom_complet" in idx) and len(idx) >= 2:
            return k, idx
    raise ValidationError({"fichier": "Colonnes non reconnues : la première ligne doit contenir au moins « Prénom » et « Nom ». "
                                      "Téléchargez le modèle pour voir les intitulés attendus."})


def lire_date(v):
    if v in (None, ""):
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    if isinstance(v, (int, float)) and 1000 < v < 80000:  # numéro de série Excel
        from datetime import timedelta
        return date(1899, 12, 30) + timedelta(days=int(v))
    s = texte(v)
    for f in ("%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%Y-%m-%d", "%d/%m/%y", "%Y/%m/%d"):
        try:
            d = datetime.strptime(s[:10], f).date()
            return d
        except ValueError:
            continue
    raise ValueError(s)


def lire_sexe(v):
    n = norm(v)
    if n in ("f", "fille", "feminin", "femme", "fem"):
        return "F"
    if n in ("m", "g", "garcon", "masculin", "homme", "masc"):
        return "M"
    return None


def cle_classe(nom):
    return norm(nom).replace("ieme", "e").replace("eme", "e")


# --------------------------------------------------------------------------- #
# Analyse
# --------------------------------------------------------------------------- #
def analyser(lignes):
    debut, idx = trouver_entete(lignes)
    annee = AnneeScolaire.objects.filter(active=True).first()
    classes = {cle_classe(c.nom): c for c in Classe.objects.filter(annee=annee)} if annee else {}
    par_ien = {e.ien: e for e in Eleve.objects.exclude(ien="")}
    par_matricule = {e.matricule: e for e in Eleve.objects.all()}
    par_identite = {(norm(e.prenom), norm(e.nom), e.date_naissance): e for e in Eleve.objects.all()}
    par_nom = {}
    for e in Eleve.objects.all():
        par_nom.setdefault((norm(e.prenom), norm(e.nom)), []).append(e)
    vus_ien, vus_matricule, vus_identite = set(), set(), set()
    res, classes_inconnues = [], {}

    def cellule(ligne, champ):
        i = idx.get(champ)
        return ligne[i] if i is not None and i < len(ligne) else None

    for num, ligne in enumerate(lignes[debut + 1:], start=debut + 2):
        d, erreurs, alertes = {}, [], []
        for champ in idx:
            if champ not in ("date_naissance",):
                d[champ] = texte(cellule(ligne, champ))
        if not d.get("prenom") and d.get("nom_complet"):
            # « DIALLO Mamadou » ou « Mamadou DIALLO » : le mot en majuscules est le nom
            mots = d["nom_complet"].split()
            majuscules = [m for m in mots if m.isupper() and len(m) > 1]
            if majuscules and len(majuscules) < len(mots):
                d["nom"] = " ".join(majuscules)
                d["prenom"] = " ".join(m for m in mots if m not in majuscules)
            elif len(mots) >= 2:
                d["prenom"], d["nom"] = " ".join(mots[:-1]), mots[-1]
        d.pop("nom_complet", None)
        if not d.get("prenom"):
            erreurs.append("Prénom manquant")
        if not d.get("nom"):
            erreurs.append("Nom manquant")
        d["nom"] = d.get("nom", "").upper() if d.get("nom", "").islower() else d.get("nom", "")
        sexe = lire_sexe(d.get("sexe"))
        if sexe is None:
            erreurs.append("Sexe à préciser (F ou M)" if d.get("sexe") else "Sexe manquant (F ou M)")
        d["sexe"] = sexe or ""
        try:
            naissance = lire_date(cellule(ligne, "date_naissance"))
            d["date_naissance"] = naissance.isoformat() if naissance else ""
            if naissance and not (1990 <= naissance.year <= date.today().year - 2):
                alertes.append("Date de naissance inhabituelle")
        except ValueError as e:
            erreurs.append(f"Date de naissance illisible « {e} » (attendu JJ/MM/AAAA)")
            naissance, d["date_naissance"] = None, ""
        d["ien"] = d.get("ien", "").replace(" ", "").upper()
        if d["ien"] and not d["ien"].isalnum():
            erreurs.append("IEN invalide")
        if d.get("classe"):
            c = classes.get(cle_classe(d["classe"]))
            if c:
                d["classe_id"], d["classe"] = c.pk, c.nom
            else:
                classes_inconnues[cle_classe(d["classe"])] = d["classe"]
                alertes.append(f"Classe « {d['classe']} » inconnue")
        for p in ("p1", "p2"):
            lien = norm(d.get(f"{p}_lien"))
            if d.get(f"{p}_nom") or d.get(f"{p}_telephone"):
                d[f"{p}_lien"] = LIENS.get(lien, "pere" if p == "p1" and not lien else "mere" if p == "p2" and not lien else "autre")
                if not d.get(f"{p}_nom"):
                    d[f"{p}_nom"] = d.get("nom", "")
                if not chiffres(d.get(f"{p}_telephone")):
                    alertes.append(f"{'Parent 2' if p == 'p2' else 'Parent'} sans téléphone : non rattaché")

        statut = "erreur" if erreurs else "nouveau"
        existant = (par_ien.get(d["ien"]) if d["ien"] else None) or \
            (par_matricule.get(d.get("matricule")) if d.get("matricule") else None) or \
            (par_identite.get((norm(d.get("prenom")), norm(d.get("nom")), naissance)) if naissance else None) or \
            next((e for e in par_nom.get((norm(d.get("prenom")), norm(d.get("nom"))), [])
                  if e.date_naissance is None or naissance is None), None)
        if not erreurs and existant:
            statut, d["eleve_id"] = "existe", existant.pk
            alertes.append(f"Déjà dans l'école ({existant.matricule})")
        identite = (norm(d.get("prenom")), norm(d.get("nom")), d["date_naissance"])
        if statut == "nouveau":
            if (d["ien"] and d["ien"] in vus_ien) or (d.get("matricule") and d["matricule"] in vus_matricule) or \
                    (d["date_naissance"] and identite in vus_identite):
                statut = "erreur"
                erreurs.append("Doublon dans le fichier")
            if d.get("matricule") and d["matricule"] in par_matricule:
                statut = "erreur"
                erreurs.append("Matricule déjà attribué à un autre élève")
        vus_ien.add(d["ien"]) if d["ien"] else None
        vus_matricule.add(d.get("matricule")) if d.get("matricule") else None
        vus_identite.add(identite) if d["date_naissance"] else None
        res.append({"ligne": num, "statut": statut, "donnees": d, "erreurs": erreurs, "alertes": alertes})

    return {
        "colonnes": [{"champ": c, "libelle": LIBELLES[c], "entete": texte(lignes[debut][i])} for c, i in sorted(idx.items(), key=lambda x: x[1])],
        "lignes": res,
        "annee": str(annee) if annee else None,
        "classes_inconnues": sorted(classes_inconnues.values()),
        "resume": {s: sum(1 for r in res if r["statut"] == s) for s in ("nouveau", "existe", "erreur")},
    }


# --------------------------------------------------------------------------- #
# Import
# --------------------------------------------------------------------------- #
@transaction.atomic
def importer(analyse, request, creer_classes=False, inscrire=True):
    from finances.services import generer_echeances

    tenant = request.tenant
    annee = AnneeScolaire.objects.filter(active=True).first()
    forfait = tenant.forfait
    a_creer = [r for r in analyse["lignes"] if r["statut"] == "nouveau"]
    if forfait and forfait.max_eleves is not None:
        if Eleve.objects.filter(actif=True).count() + len(a_creer) > forfait.max_eleves:
            raise ValidationError({"detail": f"Le forfait {forfait.nom} est limité à {forfait.max_eleves} élèves : "
                                             "importez moins d'élèves ou passez au forfait supérieur."})
    classes = {cle_classe(c.nom): c for c in Classe.objects.filter(annee=annee)} if annee else {}
    parents = {chiffres(r.telephone): r for r in Responsable.objects.all() if chiffres(r.telephone)}
    peut_parents = request.user.a_permission("responsables.gerer")
    peut_inscrire = inscrire and annee and request.user.a_permission("inscriptions.gerer")
    frais = tenant.a_module(Module.FRAIS)
    compte = {"eleves": 0, "parents": 0, "parents_existants": 0, "inscriptions": 0, "classes": 0}

    for r in a_creer:
        d = r["donnees"]
        eleve = Eleve.objects.create(
            matricule=d.get("matricule") or services.matricule_suivant(), ien=d.get("ien", ""), prenom=d["prenom"],
            nom=d["nom"], sexe=d["sexe"], date_naissance=d["date_naissance"] or None,
            lieu_naissance=d.get("lieu_naissance", ""), adresse=d.get("adresse", ""),
            nationalite=d.get("nationalite") or "Sénégalaise", date_entree=date.today())
        compte["eleves"] += 1
        if peut_parents:
            for p in ("p1", "p2"):
                tel = chiffres(d.get(f"{p}_telephone"))
                if not tel:
                    continue
                resp = parents.get(tel)
                if resp is None:
                    resp = Responsable.objects.create(prenom=d.get(f"{p}_prenom", ""), nom=d.get(f"{p}_nom") or d["nom"],
                                                      telephone=d[f"{p}_telephone"], email=d.get(f"{p}_email", ""))
                    parents[tel] = resp
                    compte["parents"] += 1
                else:
                    compte["parents_existants"] += 1
                if not LienResponsable.objects.filter(eleve=eleve, responsable=resp).exists():
                    LienResponsable.objects.create(eleve=eleve, responsable=resp, lien=d.get(f"{p}_lien") or "autre",
                                                   contact_principal=not eleve.liens.exists())
        if peut_inscrire and d.get("classe"):
            classe = classes.get(cle_classe(d["classe"]))
            if classe is None and creer_classes:
                niveau = re.match(r"^\s*(\S+)", d["classe"]).group(1)
                classe = Classe.objects.create(annee=annee, nom=d["classe"], niveau=niveau)
                classes[cle_classe(classe.nom)] = classe
                compte["classes"] += 1
            if classe:
                insc = Inscription.objects.create(eleve=eleve, classe=classe)
                eleve.classe = classe
                eleve.save(update_fields=["classe"])
                if frais:
                    generer_echeances(insc)
                compte["inscriptions"] += 1
    return compte


class ImportElevesView(APIView):
    """POST multipart {fichier, confirmer?, creer_classes?, inscrire?} : aperçu, puis import des lignes valides."""

    module_requis = Module.SCOLARITE
    parser_classes = [MultiPartParser, FormParser]
    permission_classes = [AbonnementValide, permission("eleves.gerer", "eleves.gerer")]

    def post(self, request):
        fichier = request.FILES.get("fichier")
        if not fichier:
            raise ValidationError({"fichier": "Aucun fichier reçu."})
        analyse = analyser(lire(fichier))
        oui = lambda k, defaut=False: str(request.data.get(k, defaut)).lower() in ("1", "true", "oui")  # noqa: E731
        if not oui("confirmer"):
            return Response(analyse)
        if not analyse["resume"]["nouveau"]:
            raise ValidationError({"detail": "Aucun nouvel élève à importer."})
        if oui("creer_classes") and not request.user.a_permission("scolarite.parametrer"):
            raise PermissionDenied("Créer des classes demande le droit de paramétrer la scolarité.")
        compte = importer(analyse, request, creer_classes=oui("creer_classes"), inscrire=oui("inscrire", True))
        from comptes.securite import journaliser
        journaliser(request, "eleves.import", objet=fichier.name, **compte)
        return Response(compte, status=201)


class ModeleImportView(APIView):
    """Classeur Excel modèle, avec deux exemples et une feuille d'explications."""

    module_requis = Module.SCOLARITE
    permission_classes = [AbonnementValide, permission("eleves.gerer", "eleves.gerer")]

    def get(self, request):
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill
        from openpyxl.worksheet.datavalidation import DataValidation

        wb = Workbook()
        ws = wb.active
        ws.title = "Élèves"
        ws.append(MODELE)
        ws.append(["", "", "Aminata", "NDIAYE", "F", "12/03/2014", "Dakar", "6e A", "Mère", "Fatou", "NDIAYE", "77 123 45 67",
                   "", "Père", "Moussa", "NDIAYE", "76 555 44 33"])
        ws.append(["", "", "Cheikh", "MBAYE", "M", "02/11/2013", "Thiès", "5e A", "Père", "Ibrahima", "MBAYE", "78 222 11 00",
                   "", "", "", "", ""])
        for cellule in ws[1]:
            cellule.font = Font(bold=True, color="FFFFFF")
            cellule.fill = PatternFill("solid", fgColor="0F766E")
        for i, largeur in enumerate([12, 14, 16, 16, 7, 16, 16, 10, 12, 16, 16, 16, 22, 12, 16, 16, 16]):
            ws.column_dimensions[chr(65 + i)].width = largeur
        ws.freeze_panes = "A2"
        dv = DataValidation(type="list", formula1='"F,M"', allow_blank=True)
        ws.add_data_validation(dv)
        dv.add("E2:E3000")
        liens = DataValidation(type="list", formula1='"Père,Mère,Tuteur,Autre"', allow_blank=True)
        ws.add_data_validation(liens)
        liens.add("I2:I3000")
        liens.add("N2:N3000")
        aide = wb.create_sheet("Mode d'emploi")
        for ligne in [
            ["Remplissez la feuille « Élèves » : une ligne par élève, puis importez le fichier dans NexusEcole."],
            ["Obligatoire : Prénom, Nom, Sexe (F ou M). Le reste est facultatif."],
            ["Matricule : laissez vide pour qu'il soit attribué automatiquement."],
            ["IEN : identifiant national de l'élève (PLANETE), si vous l'avez."],
            ["Date de naissance : JJ/MM/AAAA."],
            ["Classe : écrite comme dans NexusEcole (ex. « 6e A ») ; l'élève y est inscrit et ses frais sont calculés."],
            ["Frères et sœurs : mettez le même téléphone de parent, il ne sera créé qu'une fois."],
            ["Les colonnes peuvent être dans n'importe quel ordre ; vos propres fichiers (export d'un autre logiciel) "
             "sont aussi acceptés si les intitulés sont proches."],
        ]:
            aide.append(ligne)
        aide.column_dimensions["A"].width = 120
        flux = io.BytesIO()
        wb.save(flux)
        r = HttpResponse(flux.getvalue(), content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        r["Content-Disposition"] = 'attachment; filename="modele-import-eleves.xlsx"'
        return r
