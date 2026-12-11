"""Planification des évaluations : règles de conflit, suggestions depuis l'emploi du temps, planificateur des compositions."""
from datetime import time, timedelta

from django.utils import timezone
from django_tenants.utils import schema_context

from pedagogie.models import Cours, Creneau, Evaluation, Matiere, Periode
from scolarite.models import Classe

from .test_isolation import HOTE_A
from .test_pedagogie import BasePedagogie


def prochain(jour_semaine, apres=7):
    """Prochaine date (au moins `apres` jours plus tard) tombant le jour donné (1 = lundi)."""
    d = timezone.localdate() + timedelta(days=apres)
    while d.isoweekday() != jour_semaine:
        d += timedelta(days=1)
    return d


class ReglesTests(BasePedagogie):
    def setUp(self):
        super().setUp()
        with schema_context(self.ecole_a.schema_name):
            Periode.objects.filter(pk=self.t1.pk).update(fin=timezone.localdate() + timedelta(days=90))
            self.t1.refresh_from_db()
        self.mardi = prochain(2)

    def poser(self, client, cours, jour, debut, fin, titre="Devoir", **extra):
        return client.post("/api/evaluations", {"cours": cours.pk, "periode": self.t1.pk, "type": "devoir", "titre": titre,
                                                "date": str(jour), "heure_debut": debut, "heure_fin": fin, **extra},
                           format="json")

    def test_chevauchement_et_maximum_par_jour(self):
        self.assertEqual(self.poser(self.prof_c, self.maths, self.mardi, "08:00", "10:00").status_code, 201)
        r = self.poser(self.prof2_c, self.francais, self.mardi, "09:00", "11:00")
        self.assertEqual(r.status_code, 400)
        self.assertIn("Chevauche", r.json()["detail"])
        self.assertEqual(self.poser(self.prof2_c, self.francais, self.mardi, "10:00", "12:00").status_code, 201)
        r = self.poser(self.prof_c, self.maths, self.mardi, "15:00", "16:00", titre="Interro")
        self.assertEqual(r.status_code, 400)
        self.assertIn("maximum 2 par jour", r.json()["detail"])
        # La direction peut passer outre, pas l'enseignant
        self.assertEqual(self.poser(self.prof_c, self.maths, self.mardi, "15:00", "16:00", forcer=True).status_code, 400)
        r = self.dir.post("/api/evaluations", {"cours": self.maths.pk, "periode": self.t1.pk, "titre": "Interro",
                                               "date": str(self.mardi), "heure_debut": "15:00", "heure_fin": "16:00",
                                               "forcer": True}, format="json")
        self.assertEqual(r.status_code, 201, r.content)

    def test_dimanche_ferie_et_heures(self):
        r = self.prof_c.post("/api/evaluations/verifier", {"cours": self.maths.pk, "date": str(prochain(7))}, format="json")
        self.assertIn("dimanche", r.json()["bloquants"][0])
        self.assertEqual(self.poser(self.prof_c, self.maths, self.mardi, "10:00", "09:00").status_code, 400)
        self.assertEqual(self.poser(self.prof_c, self.maths, self.mardi, "10:00", None).status_code, 400)

    def test_passe_seulement_en_alerte(self):
        hier = timezone.localdate() - timedelta(days=1)
        for i in range(3):  # notes saisies après coup : jamais bloqué
            self.assertEqual(self.poser(self.prof_c, self.maths, hier, None, None, titre=f"D{i}").status_code, 201)

    def test_alertes_semaine_et_delai(self):
        with schema_context(self.ecole_a.schema_name):
            Creneau.objects.create(cours=self.maths, jour=2, debut=time(8), fin=time(10))
        v = self.prof_c.post("/api/evaluations/verifier", {"cours": self.maths.pk, "date": str(self.mardi),
                                                           "heure_debut": "14:00", "heure_fin": "15:00"}, format="json").json()
        self.assertEqual(v["bloquants"], [])
        self.assertTrue(any("séance" in a for a in v["alertes"]))

    def test_suggestions_depuis_l_emploi_du_temps(self):
        with schema_context(self.ecole_a.schema_name):
            Creneau.objects.create(cours=self.maths, jour=2, debut=time(8), fin=time(10), salle="S1")
            Creneau.objects.create(cours=self.maths, jour=4, debut=time(15), fin=time(16))
        s = self.prof_c.get(f"/api/evaluations/suggestions?cours={self.maths.pk}").json()
        self.assertTrue(s)
        self.assertTrue(all(x["heure_debut"] in ("08:00", "15:00") for x in s))
        premier = s[0]
        self.assertEqual(self.poser(self.prof_c, self.maths, premier["date"], premier["heure_debut"],
                                    premier["heure_fin"]).status_code, 201)
        # Le créneau pris n'est plus proposé
        dates = [(x["date"], x["heure_debut"]) for x in self.prof_c.get(f"/api/evaluations/suggestions?cours={self.maths.pk}").json()]
        self.assertNotIn((premier["date"], premier["heure_debut"]), dates)

    def test_calendrier_filtre_et_famille(self):
        self.poser(self.prof_c, self.maths, self.mardi, "08:00", "10:00", programme="Fractions")
        r = self.dir.get(f"/api/evaluations?classe={self.sixieme.pk}&debut={self.mardi}&fin={self.mardi}").json()
        lignes = r["results"] if isinstance(r, dict) else r
        self.assertEqual([(e["matiere_nom"], e["heure_debut"], e["classe_nom"]) for e in lignes],
                         [("Mathématiques", "08:00:00", "6e A")])


class CompositionsTests(BasePedagogie):
    def setUp(self):
        super().setUp()
        with schema_context(self.ecole_a.schema_name):
            Periode.objects.filter(pk=self.t1.pk).update(fin=timezone.localdate() + timedelta(days=90))
            self.t1.refresh_from_db()
            self.cinquieme = Classe.objects.create(annee=self.annee, nom="6e B", niveau="6e")
            anglais = Matiere.objects.create(nom="Anglais")
            for m in Matiere.objects.filter(nom__in=["Mathématiques", "Français"]):
                Cours.objects.create(classe=self.cinquieme, matiere=m, coefficient=2)
            Cours.objects.create(classe=self.sixieme, matiere=anglais, coefficient=1)
        self.lundi = prochain(1, apres=14)

    def demande(self, **extra):
        return {"periode": self.t1.pk, "niveaux": ["6e"], "debut": str(self.lundi), "fin": str(self.lundi + timedelta(days=4)),
                "plages": [["08:00", "11:00"], ["15:00", "17:00"]], **extra}

    def test_planifier_puis_appliquer(self):
        r = self.dir.post("/api/compositions/planifier", self.demande(), format="json")
        self.assertEqual(r.status_code, 200, r.content)
        p = r.json()
        self.assertTrue(p["ok"], p)
        # Épreuves communes au niveau : maths et français une seule fois pour les deux classes
        maths = [e for e in p["epreuves"] if e["matiere"] == "Mathématiques"]
        self.assertEqual(len(maths), 1)
        self.assertEqual(len(maths[0]["cours"]), 2)
        # Matière lourde (coef 4) le matin, en 3 h
        self.assertEqual((maths[0]["heure_debut"], maths[0]["heure_fin"]), ("08:00", "11:00"))
        # Une classe ne compose pas deux fois en même temps
        vus = set()
        for e in p["epreuves"]:
            for c in e["cours"]:
                cle = (c["classe"], e["date"], e["heure_debut"])
                self.assertNotIn(cle, vus)
                vus.add(cle)
        self.assertEqual(self.caisse.post("/api/compositions/planifier", self.demande(), format="json").status_code, 403)
        r = self.dir.post("/api/compositions/appliquer", {"periode": self.t1.pk, "epreuves": p["epreuves"]}, format="json")
        self.assertEqual(r.json()["crees"], 5)
        # Relancer remplace les compositions encore sans notes
        self.dir.post("/api/compositions/appliquer", {"periode": self.t1.pk, "epreuves": p["epreuves"]}, format="json")
        with schema_context(self.ecole_a.schema_name):
            self.assertEqual(Evaluation.objects.filter(type="composition").count(), 5)
        fam = self.dir.get(f"/api/evaluations?type=composition&classe={self.sixieme.pk}").json()
        self.assertEqual(len(fam["results"] if isinstance(fam, dict) else fam), 3)

    def test_diagnostic_si_trop_peu_de_place(self):
        d = self.demande(fin=str(self.lundi), max_par_jour=1)
        p = self.dir.post("/api/compositions/planifier", d, format="json").json()
        self.assertFalse(p["ok"])
        self.assertIn("épreuves pour 1 places", p["diagnostic"][0])

    def test_jours_feries_exclus(self):
        from datetime import date

        from pedagogie import planification
        with schema_context(self.ecole_a.schema_name):
            dem = planification.Demande(periode=Periode(debut=date(2026, 12, 20), fin=date(2027, 1, 10)), classes=[],
                                        debut=date(2026, 12, 21), fin=date(2027, 1, 2), plages=[])
            jours = planification.jours_ouvres(dem)
        self.assertNotIn(date(2026, 12, 25), jours)
        self.assertNotIn(date(2027, 1, 1), jours)
        self.assertIn(date(2026, 12, 24), jours)


class AccesTests(BasePedagogie):
    def test_parametres_de_planification(self):
        r = self.dir.patch("/api/pedagogie/parametres", {"max_evaluations_jour": 3}, format="json")
        self.assertEqual(r.json()["max_evaluations_jour"], 3)
        self.assertEqual(self.auth(HOTE_A, "dir@a.sn").get("/api/pedagogie/parametres").json()["delai_annonce_jours"], 3)
