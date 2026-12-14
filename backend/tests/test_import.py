"""Import Excel/CSV des élèves et parents, étapes de démarrage, identité de l'école."""
import io

from django.core.files.uploadedfile import SimpleUploadedFile
from django_tenants.utils import schema_context
from openpyxl import Workbook, load_workbook

from comptes.chiffrement import empreinte_telephone
from finances.models import Echeance
from scolarite.models import Eleve, Inscription, LienResponsable, Responsable

from .test_finances import BaseFinances


def xlsx(lignes):
    wb = Workbook()
    for l in lignes:
        wb.active.append(l)
    f = io.BytesIO()
    wb.save(f)
    return SimpleUploadedFile("eleves.xlsx", f.getvalue())


class ImportTests(BaseFinances):
    ENTETE = ["Prénom", "NOM", "Sexe", "Né(e) le", "Classe", "Lien parent", "Nom parent", "Téléphone parent", "IEN"]

    def envoyer(self, fichier, client=None, **extra):
        return (client or self.dir).post("/api/eleves/import", {"fichier": fichier, **extra}, format="multipart")

    def test_apercu_puis_import_avec_fratrie(self):
        lignes = [self.ENTETE,
                  ["Aminata", "Ndiaye", "F", "12/03/2014", "6e A", "Mère", "Fatou Ndiaye", "77 123 45 67", "SN001"],
                  ["Cheikh", "Ndiaye", "garçon", "2013-11-02", "6ème A", "", "Fatou Ndiaye", "+221 77 123 45 67", ""],
                  ["", "Sans prénom", "F", "", "6e A", "", "", "", ""],
                  ["Fatou", "Sow", "F", "", "6e A", "", "", "", ""],          # déjà dans l'école (BaseFinances)
                  ["Awa", "Diop", "X", "31/02/2014", "Terminale Z", "", "", "", ""]]
        r = self.envoyer(xlsx(lignes))
        self.assertEqual(r.status_code, 200, r.content)
        a = r.json()
        self.assertEqual(a["resume"], {"nouveau": 2, "existe": 1, "erreur": 2})
        statuts = [l["statut"] for l in a["lignes"]]
        self.assertEqual(statuts[:3], ["nouveau", "nouveau", "erreur"])
        self.assertEqual(statuts[3:], ["existe", "erreur"])  # Fatou Sow déjà là ; sexe et date illisibles
        self.assertIn("Terminale Z", a["classes_inconnues"])
        self.assertEqual(a["lignes"][1]["donnees"]["classe"], "6e A")  # « 6ème A » reconnu
        with schema_context(self.ecole_a.schema_name):
            self.assertFalse(Eleve.objects.filter(prenom="Aminata").exists())  # aperçu : rien d'écrit

        r = self.envoyer(xlsx(lignes), confirmer="1")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()["inscriptions"], 2)
        with schema_context(self.ecole_a.schema_name):
            aminata = Eleve.objects.get(prenom="Aminata")
            self.assertEqual((aminata.ien, aminata.sexe, str(aminata.date_naissance)), ("SN001", "F", "2014-03-12"))
            empreinte = empreinte_telephone("77 123 45 67")  # les numéros sont chiffrés : recherche par empreinte
            self.assertEqual(Responsable.objects.filter(telephone_empreinte=empreinte).count(), 1)  # fratrie : un seul parent
            self.assertEqual(LienResponsable.objects.filter(responsable__telephone_empreinte=empreinte).count(), 2)
            insc = Inscription.objects.get(eleve=aminata)
            self.assertTrue(Echeance.objects.filter(inscription=insc).exists())  # frais calculés
        # Réimporter le même fichier : les élèves sont reconnus, pas de doublon
        a = self.envoyer(xlsx(lignes)).json()
        self.assertEqual([l["statut"] for l in a["lignes"]][:2], ["existe", "existe"])

    def test_csv_point_virgule_et_nom_complet(self):
        contenu = "Nom et prénom;Sexe;Classe;Contact\nDIALLO Mamadou Saliou;M;6e A;771112233\n".encode("cp1252")
        a = self.envoyer(SimpleUploadedFile("liste.csv", contenu)).json()
        d = a["lignes"][0]["donnees"]
        self.assertEqual((d["prenom"], d["nom"], d["p1_telephone"]), ("Mamadou Saliou", "DIALLO", "771112233"))

    def test_creer_les_classes_inconnues(self):
        f = [self.ENTETE, ["Ibou", "Fall", "M", "", "CM1 B", "", "", "", ""]]
        r = self.envoyer(xlsx(f), confirmer="1", creer_classes="1")
        self.assertEqual(r.json()["classes"], 1)
        with schema_context(self.ecole_a.schema_name):
            self.assertEqual(Eleve.objects.get(prenom="Ibou").classe.niveau, "CM1")

    def test_droits_et_fichier_invalide(self):
        self.assertEqual(self.envoyer(xlsx([self.ENTETE]), client=self.caisse).status_code, 403)
        r = self.envoyer(SimpleUploadedFile("x.csv", b"a;b\n1;2\n"))
        self.assertEqual(r.status_code, 400)
        self.assertIn("Colonnes non reconnues", str(r.content))

    def test_modele_excel(self):
        r = self.dir.get("/api/eleves/import/modele")
        self.assertEqual(r.status_code, 200)
        wb = load_workbook(io.BytesIO(r.content))
        self.assertEqual(wb.active["C1"].value, "Prénom")
        # Le modèle rempli s'importe tel quel
        a = self.envoyer(SimpleUploadedFile("m.xlsx", r.content)).json()
        self.assertEqual(a["resume"]["nouveau"], 2)


class DemarrageTests(BaseFinances):
    def test_etapes_et_identite(self):
        d = self.dir.get("/api/ecole/demarrage").json()
        faits = {e["code"]: e["fait"] for e in d["etapes"]}
        self.assertTrue(faits["classes"])
        self.assertFalse(faits["identite"])
        r = self.dir.patch("/api/ecole/identite", {"telephone": "33 800 00 00", "couleur_primaire": "#123456"}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(self.dir.get("/api/ecole/config").json()["couleur_primaire"], "#123456")
        self.assertTrue({e["code"]: e["fait"] for e in self.dir.get("/api/ecole/demarrage").json()["etapes"]}["identite"])
        self.assertEqual(self.dir.patch("/api/ecole/identite", {"couleur_primaire": "rouge"}, format="json").status_code, 400)
        self.assertEqual(self.caisse.get("/api/ecole/demarrage").status_code, 403)
