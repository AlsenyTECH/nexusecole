"""Lot J : dépenses, petite caisse, trésorerie, recouvrement."""
from datetime import date, timedelta
from unittest import mock

from django.utils import timezone
from django_tenants.utils import schema_context

from finances import calendrier
from gestion.models import Depense

from .test_finances import BaseFinances
from .test_isolation import HOTE_A

PIXEL = ("data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==")


class DepensesTests(BaseFinances):
    def depense(self, client, **extra):
        return client.post("/api/depenses", {"libelle": "Rames de papier", "montant": 12_000, "categorie": "fournitures",
                                             "fournisseur": "Papeterie Touba", **extra}, format="json")

    def test_seuil_quatre_yeux_et_tresorerie(self):
        r = self.depense(self.caisse)
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()["statut"], "validee")  # sous le seuil : comptée tout de suite
        r = self.depense(self.caisse, libelle="Réparation du groupe", montant=180_000, categorie="entretien",
                         justificatif=PIXEL)
        self.assertEqual(r.json()["statut"], "attente")
        grosse = r.json()["id"]
        self.assertTrue(r.json()["justificatif"])
        self.assertEqual(self.caisse.get(f"/api/depenses/{grosse}").json()["image"], PIXEL)
        # Le caissier ne valide pas, et ne voit pas la trésorerie
        self.assertEqual(self.caisse.post(f"/api/depenses/{grosse}", {"accepter": True}, format="json").status_code, 403)
        self.assertEqual(self.caisse.get("/api/tresorerie").status_code, 403)
        avant = self.dir.get("/api/tresorerie").json()
        self.assertEqual((avant["sorties"], avant["a_valider"]), (12_000, 1))
        # Refus sans motif impossible ; validation par le directeur
        self.assertEqual(self.dir.post(f"/api/depenses/{grosse}", {"accepter": False}, format="json").status_code, 400)
        self.assertEqual(self.dir.post(f"/api/depenses/{grosse}", {"accepter": True}, format="json").json()["statut"], "validee")
        self.assertEqual(self.dir.post(f"/api/depenses/{grosse}", {"accepter": True}, format="json").status_code, 400)
        insc = self.inscrire()
        self.payer(self.caisse, insc, 25_000)
        t = self.dir.get("/api/tresorerie").json()
        self.assertEqual((t["entrees"], t["sorties"], t["solde"]), (25_000, 192_000, -167_000))
        self.assertEqual(t["categories"][0]["categorie"], "entretien")
        self.assertEqual(t["fournisseurs"][0]["nom"], "Papeterie Touba")
        # Une dépense comptée ne se retire que par une personne habilitée
        self.assertEqual(self.caisse.delete(f"/api/depenses/{grosse}").status_code, 403)
        self.assertEqual(self.dir.delete(f"/api/depenses/{grosse}").status_code, 204)
        # Le directeur saisit au-delà du seuil sans attente (il est habilité à valider)
        self.assertEqual(self.depense(self.dir, montant=300_000).json()["statut"], "validee")
        # Le directeur ne valide pas ce qu'il a lui-même saisi en attente (cas d'un rôle qui perd puis retrouve le droit)
        with schema_context(self.ecole_a.schema_name):
            d = Depense.objects.get(libelle="Rames de papier", montant=300_000)
            Depense.objects.filter(pk=d.pk).update(statut="attente")
        self.assertEqual(self.dir.post(f"/api/depenses/{d.pk}", {"accepter": True}, format="json").status_code, 400)

    def test_petite_caisse(self):
        r = self.depense(self.caisse, moyen="petite_caisse", montant=3_000)
        self.assertEqual(r.status_code, 400)  # caisse vide
        self.assertEqual(self.caisse.post("/api/petite-caisse", {"montant": 20_000}, format="json").status_code, 403)
        self.assertEqual(self.dir.post("/api/petite-caisse", {"montant": 20_000}, format="json").json()["solde"], 20_000)
        self.assertEqual(self.depense(self.caisse, moyen="petite_caisse", montant=3_000).status_code, 201)
        self.assertEqual(self.depense(self.caisse, moyen="petite_caisse", montant=30_000).status_code, 400)  # plafond
        pc = self.dir.get("/api/petite-caisse").json()
        self.assertEqual(pc["solde"], 17_000)
        self.assertEqual([m["montant"] for m in pc["mouvements"]], [20_000, -3_000])
        # Qui ne fait que saisir ne voit que ses dépenses
        self.depense(self.dir, libelle="Loyer de décembre", categorie="loyer", montant=40_000)
        self.assertEqual(len(self.caisse.get("/api/depenses").json()["depenses"]), 1)
        self.assertEqual(len(self.dir.get("/api/depenses").json()["depenses"]), 2)

    def test_lecture_de_facture_par_ia(self):
        r = self.caisse.post("/api/depenses/lire-facture", {"image": PIXEL}, format="json")
        self.assertEqual(r.status_code, 503)  # pas de clé : message clair, la saisie à la main reste possible
        lu = {"lisible": True, "fournisseur": "SENELEC", "date": "2026-11-28", "montant": 84_500,
              "libelle": "Facture d'électricité novembre", "categorie": "eau_electricite", "reference": "F-2231"}
        with mock.patch("ia.claude.generer_json", return_value=lu) as appel:
            r = self.caisse.post("/api/depenses/lire-facture", {"image": PIXEL}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual((r.json()["montant"], r.json()["categorie"], r.json()["date"]), (84_500, "eau_electricite", "2026-11-28"))
        self.assertEqual(appel.call_args.kwargs["contenu"][0]["type"], "image")
        self.assertEqual(self.caisse.post("/api/depenses/lire-facture", {"image": "data:text/plain;base64,QUJD"},
                                          format="json").status_code, 400)


class RecouvrementTests(BaseFinances):
    def test_classement_par_risque(self):
        a, b = self.inscrire(), self.inscrire(self.eleve2)
        self.payer(self.caisse, a, 25_000)  # Fatou a soldé l'inscription (en retard), il lui reste une mensualité échue
        r = self.dir.get("/api/finances/recouvrement").json()
        self.assertEqual([l["inscription"] for l in r["eleves"]], [b, a])  # Modou n'a rien payé : il passe devant
        modou, fatou = r["eleves"]
        self.assertGreater(modou["score"], fatou["score"])
        self.assertIn("aucune échéance soldée cette année", modou["signaux"])
        self.assertEqual(r["total"], modou["montant"] + fatou["montant"])
        self.assertIn("favorable", r["moment"])
        with schema_context(self.ecole_a.schema_name):
            type(self.eleve2).objects.filter(pk=self.eleve2.pk).update(telephone_parent="77 555 44 33")
        self.assertEqual(self.dir.post("/api/messages/relances", {"inscriptions": [b]}, format="json").json()["messages"], 1)
        r = self.dir.get("/api/finances/recouvrement").json()
        self.assertEqual(r["eleves"][0]["relances"], 1)
        self.assertNotIn(b, r["a_relancer"])  # déjà relancé aujourd'hui
        self.assertEqual(self.client_pour(HOTE_A).get("/api/finances/recouvrement").status_code, 401)

    def test_calendrier_des_fetes(self):
        # Calendrier tabulaire : exact à un ou deux jours près
        self.assertLessEqual(abs((calendrier.hegire_vers_gregorien(1446, 12, 10) - date(2025, 6, 6)).days), 2)  # Tabaski 2025
        self.assertLessEqual(abs((calendrier.hegire_vers_gregorien(1446, 10, 1) - date(2025, 3, 30)).days), 2)  # Korité 2025
        avant = calendrier.fenetre(date(2025, 5, 28))
        self.assertEqual((avant["favorable"], avant["fete"]), (False, "la Tabaski"))
        self.assertGreater(avant["prochain"], date(2025, 6, 10))
        self.assertTrue(calendrier.fenetre(date(2025, 9, 27))["favorable"])
        milieu = calendrier.fenetre(date(2025, 10, 14))
        self.assertEqual((milieu["favorable"], milieu["prochain"]), (False, date(2025, 10, 25)))
