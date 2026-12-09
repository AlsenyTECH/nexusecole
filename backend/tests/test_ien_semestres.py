"""IEN (identifiant national de l'élève, PLANETE) et découpage semestriel par défaut au Sénégal."""
from django_tenants.utils import schema_context

from clients.models import Ecole
from pedagogie.models import Parametres
from scolarite.models import Eleve

from .test_finances import BaseFinances
from .test_isolation import HOTE_A


class IenTests(BaseFinances):
    def test_saisie_normalisee_et_unique(self):
        r = self.dir.patch(f"/api/eleves/{self.eleve.pk}", {"ien": " 12a 345 "}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()["ien"], "12A345")
        # Un IEN appartient à un seul élève
        r = self.dir.patch(f"/api/eleves/{self.eleve2.pk}", {"ien": "12a345"}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("ien", r.json())
        # Que des chiffres et des lettres
        self.assertEqual(self.dir.patch(f"/api/eleves/{self.eleve2.pk}", {"ien": "12-34"}, format="json").status_code, 400)

    def test_facultatif_plusieurs_eleves_sans_ien(self):
        with schema_context(self.ecole_a.schema_name):
            avant = Eleve.objects.filter(ien="").count()
        r = self.dir.post("/api/eleves", {"prenom": "Awa", "nom": "Ba", "sexe": "F"}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()["ien"], "")
        with schema_context(self.ecole_a.schema_name):
            self.assertEqual(Eleve.objects.filter(ien="").count(), avant + 1)

    def test_recherche_et_filtre_sans_ien(self):
        self.dir.patch(f"/api/eleves/{self.eleve.pk}", {"ien": "SN2026001"}, format="json")
        r = self.dir.get("/api/eleves?q=2026001")
        self.assertEqual([e["id"] for e in r.json()["results"]], [self.eleve.pk])
        ids = [e["id"] for e in self.dir.get("/api/eleves?sans_ien=1").json()["results"]]
        self.assertIn(self.eleve2.pk, ids)
        self.assertNotIn(self.eleve.pk, ids)


class DecoupageParPaysTests(BaseFinances):
    def test_semestres_par_defaut_au_senegal(self):
        with schema_context(self.ecole_a.schema_name):
            Parametres.objects.all().delete()
        r = self.dir.get("/api/pedagogie/parametres")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual((r.json()["decoupage"], r.json()["decoupage_officiel"]), ("semestre", "semestre"))
        r = self.dir.post("/api/periodes/generer", {"annee": self.annee.pk}, format="json")
        self.assertEqual([x["nom"] for x in r.json()], ["1er semestre", "2e semestre"])

    def test_trimestres_ailleurs_et_choix_de_l_ecole_respecte(self):
        Ecole.objects.filter(pk=self.ecole_a.pk).update(pays="ML")
        with schema_context(self.ecole_a.schema_name):
            Parametres.objects.all().delete()
        dir_ml = self.auth(HOTE_A, "dir@a.sn")
        self.assertEqual(dir_ml.get("/api/pedagogie/parametres").json()["decoupage"], "trimestre")
        # Une école déjà réglée garde son choix, même si le pays en conseille un autre
        Ecole.objects.filter(pk=self.ecole_a.pk).update(pays="SN")
        j = self.auth(HOTE_A, "dir@a.sn").get("/api/pedagogie/parametres").json()
        self.assertEqual((j["decoupage"], j["decoupage_officiel"]), ("trimestre", "semestre"))

    def test_dans_un_schema_context_le_pays_est_retrouve(self):
        with schema_context(self.ecole_a.schema_name):
            Parametres.objects.all().delete()
            self.assertEqual(Parametres.actuels().decoupage, "semestre")
