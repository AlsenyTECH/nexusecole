"""Lot M : préinscription en ligne (page publique, suivi par code, traitement, création du dossier)."""
from django.core.cache import cache
from django_tenants.utils import schema_context

from admissions.models import Candidature
from scolarite.models import Eleve

from .test_finances import BaseFinances
from .test_isolation import HOTE_A, HOTE_B

DEMANDE = {"prenom": "Khadija", "nom": "Diop", "sexe": "F", "date_naissance": "2015-03-02", "niveau": "6e",
           "ecole_origine": "École Les Poussins", "parent_nom": "Mariama Diop", "parent_lien": "mere",
           "parent_telephone": "77 123 45 67", "message": "Elle a une sœur en 5e."}


class AdmissionsTests(BaseFinances):
    def setUp(self):
        super().setUp()
        cache.clear()
        self.public = self.client_pour(HOTE_A)
        self.secret = self.auth(HOTE_A, "secret@a.sn")

    def test_de_la_demande_au_dossier_eleve(self):
        # Fermées par défaut : rien ne s'affiche, rien ne se dépose
        self.assertFalse(self.public.get("/api/admissions/public").json()["ouvertes"])
        self.assertEqual(self.public.post("/api/admissions/public", DEMANDE, format="json").status_code, 400)
        r = self.secret.put("/api/admissions", {"ouvertes": True, "message": "Test d'entrée le 15 juin."}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        page = self.public.get("/api/admissions/public").json()
        self.assertEqual((page["ouvertes"], page["niveaux"]), (True, ["6e"]))
        # Demande incomplète ou niveau inconnu
        self.assertEqual(self.public.post("/api/admissions/public", {**DEMANDE, "parent_telephone": "12"}, format="json").status_code, 400)
        self.assertEqual(self.public.post("/api/admissions/public", {**DEMANDE, "niveau": "CM2"}, format="json").status_code, 400)
        r = self.public.post("/api/admissions/public", DEMANDE, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        code = r.json()["code"]
        # Renvoyée deux fois : une seule demande
        self.assertEqual(self.public.post("/api/admissions/public", DEMANDE, format="json").json(), {"code": code, "deja": True})
        # La famille suit sa demande avec son code ; elle ne voit ni la note interne ni le téléphone
        suivi = self.public.post("/api/admissions/suivi", {"code": code.lower()}, format="json").json()
        self.assertEqual(suivi["statut"], "nouvelle")
        self.assertNotIn("note", suivi)
        self.assertNotIn("parent_telephone", suivi)
        self.assertEqual(self.public.post("/api/admissions/suivi", {"code": "ZZZZZZZZ"}, format="json").status_code, 400)
        # Le secrétariat traite ; la caisse n'y a pas accès ; l'école voisine ne voit rien
        self.assertEqual(self.caisse.get("/api/admissions").status_code, 403)
        self.assertEqual(self.client_pour(HOTE_B).post("/api/admissions/suivi", {"code": code}, format="json").status_code, 400)
        liste = self.secret.get("/api/admissions").json()
        self.assertEqual(liste["compte"]["nouvelle"], 1)
        c = liste["candidatures"][0]
        self.assertEqual(c["parent_telephone"], "771234567")
        r = self.secret.patch(f"/api/admissions/{c['id']}", {"statut": "acceptee", "note": "Bon dossier",
                                                           "reponse": "Venez au secrétariat avec l'extrait de naissance."}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertIn("extrait", self.public.post("/api/admissions/suivi", {"code": code}, format="json").json()["reponse"])
        # Création du dossier : l'élève et son parent existent, la demande est close
        r = self.secret.post(f"/api/admissions/{c['id']}")
        self.assertEqual(r.status_code, 201, r.content)
        with schema_context(self.ecole_a.schema_name):
            eleve = Eleve.objects.get(pk=r.json()["eleve"])
            self.assertEqual((eleve.prenom, eleve.nom, eleve.ancien_etablissement), ("Khadija", "Diop", "École Les Poussins"))
            self.assertEqual(eleve.liens.get().responsable.nom, "Diop")
            self.assertEqual(Candidature.objects.get().statut, "inscrite")
        self.assertEqual(self.secret.post(f"/api/admissions/{c['id']}").status_code, 400)
        self.assertEqual(self.secret.patch(f"/api/admissions/{c['id']}", {"statut": "refusee"}, format="json").status_code, 400)
