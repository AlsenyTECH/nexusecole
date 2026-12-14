"""Lot H2 : annulation à deux signatures, clôture de caisse à l'aveugle, anomalies."""
from django.db import connection
from django_tenants.utils import schema_context

from comptes.models import Role, Utilisateur
from finances.models import Paiement

from .test_finances import BaseFinances
from .test_isolation import HOTE_A, MDP


class QuatreYeuxTests(BaseFinances):
    def test_on_n_annule_pas_seul_son_propre_encaissement(self):
        insc = self.inscrire()
        pid = self.payer(self.dir, insc, 30_000).json()["id"]
        r = self.dir.post(f"/api/paiements/{pid}/annuler", {"motif": "Erreur de montant"}, format="json")
        self.assertEqual(r.status_code, 202, r.content)  # devient une demande
        self.assertFalse(r.json()["annule"])
        self.assertIsNotNone(r.json()["annulation_demandee_le"])
        # Seconde tentative par la même personne : refusée
        self.assertEqual(self.dir.post(f"/api/paiements/{pid}/annuler", {}, format="json").status_code, 400)
        en_attente = self.dir.get("/api/paiements", {"annulation_demandee": 1}).json()
        self.assertEqual([p["id"] for p in en_attente.get("results", en_attente)], [pid])
        # Un second directeur valide, avec le motif de la demande
        with schema_context(self.ecole_a.schema_name):
            Utilisateur.objects.create_user("dir2@a.sn", MDP, role=Role.DIRECTEUR)
        r = self.auth(HOTE_A, "dir2@a.sn").post(f"/api/paiements/{pid}/annuler", {}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual((r.json()["annule"], r.json()["motif_annulation"]), (True, "Erreur de montant"))

    def test_le_caissier_demande_le_directeur_valide(self):
        insc = self.inscrire()
        pid = self.payer(self.caisse, insc, 5_000).json()["id"]
        self.assertEqual(self.caisse.post(f"/api/paiements/{pid}/demander-annulation", {}, format="json").status_code, 400)
        r = self.caisse.post(f"/api/paiements/{pid}/demander-annulation", {"motif": "Doublon"}, format="json")
        self.assertEqual(r.status_code, 202, r.content)
        self.assertEqual(self.caisse.post(f"/api/paiements/{pid}/demander-annulation", {"motif": "x"}, format="json").status_code, 400)
        self.assertEqual(self.caisse.post(f"/api/paiements/{pid}/annuler", {"motif": "x"}, format="json").status_code, 403)
        r = self.dir.post(f"/api/paiements/{pid}/annuler", {}, format="json")
        self.assertEqual((r.status_code, r.json()["annule"]), (200, True))


class ClotureEtAnomaliesTests(BaseFinances):
    def test_cloture_a_l_aveugle(self):
        insc = self.inscrire()
        self.payer(self.caisse, insc, 25_000)
        self.payer(self.caisse, insc, 10_000)
        self.payer(self.caisse, insc, 7_000, moyen="wave", reference="WV-1")  # pas des espèces
        r = self.caisse.post("/api/finances/clotures", {"declare": 30_000}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertNotIn("attendu", r.json())  # le caissier ne voit pas ce qui était attendu
        self.assertNotIn("ecart", r.json())
        self.assertEqual(self.caisse.get("/api/finances/clotures").status_code, 403)
        cl = self.dir.get("/api/finances/clotures").json()[0]
        self.assertEqual((cl["declare"], cl["attendu"], cl["ecart"], cl["nombre_operations"]), (30_000, 35_000, -5_000, 2))
        # Clôture suivante : seulement ce qui a été encaissé depuis
        self.payer(self.caisse, insc, 2_000)
        self.caisse.post("/api/finances/clotures", {"declare": 2_000}, format="json")
        self.assertEqual(self.dir.get("/api/finances/clotures").json()[0]["ecart"], 0)
        self.assertEqual(self.caisse.post("/api/finances/clotures", {"declare": "abc"}, format="json").status_code, 400)

    def test_anomalies_et_recus_manquants(self):
        insc = self.inscrire()
        ids = [self.payer(self.caisse, insc, 5_000).json()["id"] for _ in range(4)]
        for pid in ids[:2]:
            self.dir.post(f"/api/paiements/{pid}/annuler", {"motif": "Erreur"}, format="json")
        self.caisse.post("/api/finances/clotures", {"declare": 9_000}, format="json")  # 10 000 attendus
        with schema_context(self.ecole_a.schema_name):  # quelqu'un supprime un reçu directement en base
            p = Paiement.objects.get(pk=ids[3])
            with connection.cursor() as c:
                c.execute("DELETE FROM finances_imputation WHERE paiement_id = %s", [p.pk])
                c.execute("DELETE FROM finances_paiement WHERE id = %s", [p.pk])
            numero = p.numero_recu
        self.assertEqual(self.caisse.get("/api/finances/anomalies").status_code, 403)
        a = self.dir.get("/api/finances/anomalies").json()
        self.assertEqual(a["recus_manquants"], [numero])
        caissier = next(c for c in a["caissiers"] if c["encaissements"])
        self.assertEqual((caissier["annules"], caissier["manque"]), (2, 1_000))
        self.assertTrue(any("annulés" in x for x in caissier["alertes"]))
        self.assertTrue(any("manquants" in x for x in caissier["alertes"]))
