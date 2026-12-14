"""Lot H : données sensibles chiffrées au repos (AES-256-GCM) et recherche des numéros par empreinte."""
from django.db import connection
from django_tenants.utils import schema_context

from comptes.chiffrement import chiffrer, dechiffrer, empreinte_telephone
from scolarite.models import Eleve, Responsable

from .test_finances import BaseFinances


class ChiffrementTests(BaseFinances):
    def brut(self, table, champ, pk):
        with connection.cursor() as c:
            c.execute(f'SELECT "{champ}" FROM "{table}" WHERE id = %s', [pk])
            return c.fetchone()[0]

    def test_donnees_sensibles_illisibles_en_base_lisibles_dans_l_application(self):
        r = self.dir.post(f"/api/eleves/{self.eleve.pk}/responsables",
                          {"nom": "Ndiaye", "prenom": "Awa", "telephone": "77 555 12 34", "adresse": "Pikine",
                           "profession": "Infirmière", "lien": "mere"}, format="json")
        self.assertIn(r.status_code, (200, 201), r.content)
        r = self.dir.patch(f"/api/eleves/{self.eleve.pk}", {"informations_medicales": "Asthme, Ventoline"}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()["informations_medicales"], "Asthme, Ventoline")
        with schema_context(self.ecole_a.schema_name):
            resp = Responsable.objects.get(nom="Ndiaye", prenom="Awa")
            self.assertEqual((resp.telephone, resp.adresse, resp.profession), ("77 555 12 34", "Pikine", "Infirmière"))
            for champ in ("telephone", "adresse", "profession"):
                self.assertTrue(self.brut("scolarite_responsable", champ, resp.pk).startswith("nx1:"))
            sante = self.brut("scolarite_eleve", "informations_medicales", self.eleve.pk)
            self.assertNotIn("Asthme", sante)
            # Le chiffré est lié à son champ : recopié ailleurs, il ne se déchiffre pas
            self.assertEqual(dechiffrer(sante, "scolarite.Eleve.adresse"), "")
            self.assertEqual(dechiffrer(sante, "scolarite.Eleve.informations_medicales"), "Asthme, Ventoline")
        # Même texte, chiffrés différents (nonce aléatoire)
        with schema_context(self.ecole_a.schema_name):
            self.assertNotEqual(chiffrer("x", "c"), chiffrer("x", "c"))

    def test_recherche_par_numero_complet(self):
        self.dir.post(f"/api/eleves/{self.eleve.pk}/responsables",
                      {"nom": "Ndiaye", "prenom": "Awa", "telephone": "77 555 12 34", "lien": "mere"}, format="json")
        # Même numéro, autre écriture (indicatif, sans espaces)
        r = self.dir.get("/api/recherche", {"q": "+221775551234"}).json()
        self.assertEqual([e["id"] for e in r["eleves"]], [self.eleve.pk])
        self.assertEqual([p["nom"] for p in r["parents"]], ["Awa Ndiaye"])
        r = self.dir.get("/api/responsables", {"q": "775551234"}).json()
        self.assertEqual([p["nom"] for p in r.get("results", r)], ["Ndiaye"])
        self.assertEqual(self.dir.get("/api/recherche", {"q": "77 555 99 99"}).json()["eleves"], [])

    def test_empreintes_propres_a_chaque_ecole(self):
        with schema_context(self.ecole_a.schema_name):
            a = empreinte_telephone("77 555 12 34")
        with schema_context(self.ecole_b.schema_name):
            b = empreinte_telephone("77 555 12 34")
        self.assertNotEqual(a, b)


class RegistreCDPTests(BaseFinances):
    def test_registre_des_traitements(self):
        r = self.dir.get("/api/conformite/registre")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertGreaterEqual(len(r.json()["traitements"]), 5)
        self.assertGreaterEqual(r.json()["volumes"]["eleves"], 2)
        self.assertEqual(self.caisse.get("/api/conformite/registre").status_code, 403)
