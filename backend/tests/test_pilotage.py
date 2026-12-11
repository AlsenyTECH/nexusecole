"""Lot G : recherche globale (Ctrl+K) et tableau de bord du promoteur."""
from .test_ia import BaseIA


class RechercheTests(BaseIA):
    def test_recherche_par_nom_matricule_et_perimetre(self):
        r = self.dir.get("/api/recherche", {"q": "awa ba"}).json()
        self.assertEqual([e["nom"] for e in r["eleves"]], ["Awa Ba"])
        self.assertEqual(self.dir.get("/api/recherche", {"q": "A-102"}).json()["eleves"][0]["matricule"], "A-102")
        self.assertEqual(self.dir.get("/api/recherche", {"q": "6e"}).json()["classes"][0]["nom"], self.sixieme.nom)
        self.assertEqual(self.dir.get("/api/recherche", {"q": "a"}).json()["eleves"], [])  # 2 caractères au moins
        # Le professeur ne voit que les élèves de ses classes, et jamais les parents
        prof = self.prof_c.get("/api/recherche", {"q": "awa"}).json()
        self.assertEqual(len(prof["eleves"]), 1)
        self.assertEqual(prof["parents"], [])


class PilotageTests(BaseIA):
    def test_tableau_du_promoteur(self):
        d = self.dir.get("/api/pilotage").json()
        self.assertEqual(d["effectif"], 3)
        self.assertEqual(len(d["classes"]), 1)
        c = d["classes"][0]
        self.assertEqual(c["effectif"], 3)
        self.assertEqual(c["assiduite"], 1.0)
        self.assertIn("moyenne", c)
        self.assertIsNotNone(d["reussite"])
        self.assertIn("recouvrement", d["finances"])
        self.assertEqual(len(d["finances"]["mois"]), 12)
        self.assertEqual(self.prof_c.get("/api/pilotage").status_code, 403)
