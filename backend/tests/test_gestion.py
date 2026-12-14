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

    def test_deux_vues_de_tresorerie_distinctes(self):
        # La prévision de l'accueil et la trésorerie de l'école ne doivent pas se masquer l'une l'autre.
        self.assertIn("historique", self.dir.get("/api/ia/tresorerie").json())
        self.assertNotIn("historique", self.dir.get("/api/tresorerie").json())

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


class PaieTests(BaseFinances):
    """Mois de référence : novembre 2026 (lundi 2 → lundi 30), entièrement dans l'année scolaire de test."""

    MOIS = "2026-11"

    def setUp(self):
        super().setUp()
        from datetime import time

        from comptes.models import Utilisateur
        from pedagogie.models import Cours, Creneau, Matiere
        with schema_context(self.ecole_a.schema_name):
            self.u_prof = Utilisateur.objects.get(email="prof@a.sn")
            Utilisateur.objects.filter(pk=self.u_prof.pk).update(prenom="Awa", nom="Diop")
            maths = Matiere.objects.create(nom="Mathématiques")
            cours = Cours.objects.create(classe=self.sixieme, matiere=maths, enseignant=self.u_prof)
            Creneau.objects.create(cours=cours, jour=1, debut=time(8), fin=time(10))  # lundi : 2 h
            Creneau.objects.create(cours=cours, jour=3, debut=time(8), fin=time(9))   # mercredi : 1 h
        self.employes = {e["nom_complet"]: e for e in self.dir.get("/api/rh/employes").json()["employes"]}
        self.prof_id = self.employes["Awa Diop"]["id"]

    def test_droits_et_fiches(self):
        self.assertEqual(self.caisse.get("/api/rh/employes").status_code, 403)
        self.assertEqual(self.caisse.get(f"/api/paie?mois={self.MOIS}").status_code, 403)
        self.assertEqual(len(self.employes), 4)  # directeur, caissier, secrétaire, enseignant : fiches créées d'office
        self.assertEqual(self.dir.get("/api/rh/employes").json()["employes"].__len__(), 4)  # idempotent
        r = self.dir.post("/api/rh/employes", {"prenom": "Ousmane", "nom": "Ba", "fonction": "Gardien", "contrat": "cdi",
                                               "salaire_base": 90_000, "parts": 7}, format="json")
        self.assertEqual(r.status_code, 400)  # parts fiscales hors barème
        r = self.dir.patch(f"/api/rh/employes/{self.prof_id}", {"cumul_requis": True}, format="json")
        self.assertEqual(r.json()["alerte_cumul"], "Autorisation de cumul à fournir")
        r = self.dir.patch(f"/api/rh/employes/{self.prof_id}", {"cumul_reference": "N° 0421/MFP", "cumul_expire": "2020-01-01"},
                           format="json")
        self.assertEqual(r.json()["alerte_cumul"], "Autorisation de cumul expirée")

    def test_etat_mensuel_absences_et_vacations(self):
        self.dir.patch(f"/api/rh/employes/{self.prof_id}", {"contrat": "vacataire", "taux_horaire": 4_000}, format="json")
        r = self.dir.post("/api/rh/employes", {"prenom": "Sokhna", "nom": "Fall", "fonction": "Enseignante", "contrat": "vacataire",
                                               "taux_horaire": 3_500}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        remplacante = r.json()["id"]
        ligne = lambda: next(l for l in self.dir.get(f"/api/rh/etat?mois={self.MOIS}").json()["employes"] if l["employe"] == self.prof_id)
        # Novembre 2026 : 5 lundis (2 h) + 4 mercredis (1 h) = 14 h
        self.assertEqual((ligne()["heures_prevues"], ligne()["a_payer"], ligne()["jours_sans_appel"]), (14.0, 56_000, 9))
        # Une semaine de vacances retire un lundi et un mercredi
        j = self.dir.post("/api/rh/jours-sans-cours", {"debut": "2026-11-09", "fin": "2026-11-14", "libelle": "Congés"}, format="json")
        self.assertEqual(ligne()["heures_prevues"], 11.0)
        self.assertEqual(self.dir.delete(f"/api/rh/jours-sans-cours/{j.json()['id']}").status_code, 204)
        # Absence du lundi 16 (heures déduites de l'emploi du temps), remplacée
        r = self.dir.post("/api/rh/absences", {"employe": self.prof_id, "date": "2026-11-16", "motif": "Malade", "justifiee": True,
                                               "remplacant": remplacante}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual((r.json()["heures"], r.json()["heures_remplacees"]), (2.0, 2.0))
        self.assertEqual((ligne()["heures_faites"], ligne()["a_payer"], ligne()["jours_sans_appel"]), (12.0, 48_000, 8))
        # L'appel fait par le professeur vaut pointage ce jour-là
        prof = self.auth(HOTE_A, "prof@a.sn")
        r = prof.post("/api/appel", {"classe": self.sixieme.pk, "date": "2026-11-18", "creneau": "matin", "eleves": []}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(ligne()["jours_sans_appel"], 7)
        etat = self.dir.get(f"/api/rh/etat?mois={self.MOIS}").json()["employes"]
        self.assertEqual(next(l for l in etat if l["employe"] == remplacante)["a_payer"], 7_000)
        # Bulletins : vacataires payés à l'heure, retenue à la source de 5 %
        self.assertEqual(self.dir.post("/api/paie", {"mois": self.MOIS}, format="json").json()["bulletins"], 5)
        paie = self.dir.get(f"/api/paie?mois={self.MOIS}").json()
        b = next(x for x in paie["bulletins"] if x["employe"] == self.prof_id)
        self.assertEqual((b["heures"], b["brut"], b["net"]), (12.0, 48_000, 45_600))
        self.assertEqual(next(a for a in paie["a_reverser"] if a["code"] == "retenue_source")["montant"], 2_400 + 350)

    def test_bulletin_permanent_cotisations_et_paiement(self):
        r = self.dir.post("/api/rh/employes", {"prenom": "Ousmane", "nom": "Ba", "fonction": "Censeur", "contrat": "cdi",
                                               "salaire_base": 300_000, "indemnite_transport": 20_000, "parts": 2.5,
                                               "moyen_paiement": "wave"}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.dir.post("/api/paie", {"mois": self.MOIS}, format="json")
        b = next(x for x in self.dir.get(f"/api/paie?mois={self.MOIS}").json()["bulletins"] if x["employe"] == r.json()["id"])
        d = self.dir.get(f"/api/paie/bulletins/{b['id']}").json()
        lignes = {l["code"]: l for l in d["lignes"]}
        self.assertEqual((lignes["ipres_general"]["salarie"], lignes["ipres_general"]["employeur"]), (16_800, 25_200))
        self.assertEqual(lignes["css_famille"]["employeur"], 4_410)   # 7 % de 63 000
        self.assertEqual(lignes["css_accident"]["employeur"], 630)    # 1 % de 63 000
        self.assertEqual(lignes["cfce"]["employeur"], 9_000)
        self.assertEqual(lignes["ir"]["salarie"], 19_500)             # 534 000 − 300 000 de réduction (2,5 parts) sur 12 mois
        self.assertEqual(lignes["trimf"]["salarie"], 1_000)
        self.assertEqual(d["net"], 300_000 + 20_000 - 16_800 - 19_500 - 1_000)
        self.assertEqual(d["charges_patronales"], 25_200 + 4_410 + 630 + 9_000)
        # Prime et avance, puis validation : le bulletin est figé
        d = self.dir.patch(f"/api/paie/bulletins/{b['id']}", {"primes": 30_000, "retenue": 50_000}, format="json").json()
        self.assertEqual(d["brut"], 330_000)
        self.assertEqual(self.dir.post(f"/api/paie/bulletins/{b['id']}/payer", {"moyen": "wave", "reference": "TX1"},
                                       format="json").status_code, 400)  # pas encore validé
        self.assertEqual(self.dir.post(f"/api/paie/bulletins/{b['id']}/valider").json()["statut"], "valide")
        self.assertEqual(self.dir.patch(f"/api/paie/bulletins/{b['id']}", {"primes": 0}, format="json").status_code, 400)
        self.dir.post("/api/paie", {"mois": self.MOIS}, format="json")  # recalcul : le bulletin validé ne bouge pas
        self.assertEqual(self.dir.get(f"/api/paie/bulletins/{b['id']}").json()["net"], d["net"])
        self.assertEqual(self.dir.post(f"/api/paie/bulletins/{b['id']}/payer", {"moyen": "wave"}, format="json").status_code, 400)
        r = self.dir.post(f"/api/paie/bulletins/{b['id']}/payer", {"moyen": "wave", "reference": "TX-778"}, format="json")
        self.assertEqual(r.json()["statut"], "paye")
        self.assertEqual(self.dir.post(f"/api/paie/bulletins/{b['id']}/payer", {"moyen": "wave", "reference": "TX-778"},
                                       format="json").status_code, 400)  # jamais payé deux fois
        # Le salaire versé apparaît dans les dépenses, donc dans la trésorerie
        with schema_context(self.ecole_a.schema_name):
            dep = Depense.objects.get(categorie="salaires")
            self.assertEqual((dep.montant, dep.statut, dep.reference), (d["net"], "validee", "TX-778"))
        # Taux propres à l'école : l'IPM s'ajoute aux nouveaux calculs
        r = self.dir.put("/api/paie/reglages", {"taux": {"ipm.salarie": 3, "ipm.employeur": 3}}, format="json")
        self.assertEqual(next(t for t in r.json()["taux"] if t["cle"] == "ipm.salarie")["valeur"], 3)
        self.assertEqual(self.dir.put("/api/paie/reglages", {"taux": {"tranches": 1}}, format="json").status_code, 400)
        self.dir.post("/api/paie", {"mois": "2026-12"}, format="json")
        b2 = next(x for x in self.dir.get("/api/paie?mois=2026-12").json()["bulletins"] if x["employe"] == b["employe"])
        self.assertEqual({l["code"]: l for l in self.dir.get(f"/api/paie/bulletins/{b2['id']}").json()["lignes"]}["ipm"]["salarie"], 7_500)
