"""Guichet : la caisse du jour sans révéler les espèces attendues, la file des échéances, le compte de l'élève."""
from django.utils import timezone
from django_tenants.utils import schema_context

from finances.models import Echeance
from scolarite.models import LienResponsable, Responsable

from .test_finances import BaseFinances
from .test_isolation import HOTE_A, MDP


class GuichetTests(BaseFinances):
    def compte(self, email, nom_role, permissions):
        """Un agent dont le rôle sur mesure n'a que les droits cités."""
        role = self.dir.post("/api/roles", {"nom": nom_role, "permissions": permissions}, format="json").json()["id"]
        r = self.dir.post("/api/personnel", {"email": email, "prenom": "Awa", "role_ecole": role, "mot_de_passe": MDP}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        return self.auth(HOTE_A, email)

    def guichet(self, client):
        r = client.get("/api/finances/guichet")
        self.assertEqual(r.status_code, 200, r.content)
        return r.json()

    def test_reserve_a_qui_encaisse(self):
        self.assertEqual(self.client_pour(HOTE_A).get("/api/finances/guichet").status_code, 401)
        self.assertEqual(self.auth(HOTE_A, "prof@a.sn").get("/api/finances/guichet").status_code, 403)
        self.assertEqual(self.auth(HOTE_A, "secret@a.sn").get("/api/finances/guichet").status_code, 403)  # voit les frais, n'encaisse pas
        g = self.guichet(self.caisse)
        self.assertEqual(set(g), {"ma_caisse", "file", "recu_aux_familles"})
        self.assertEqual((g["ma_caisse"]["nombre"], g["ma_caisse"]["total"], g["ma_caisse"]["par_moyen"]), (0, 0, []))
        self.assertIsNone(g["ma_caisse"]["derniere_cloture"])
        self.assertTrue(g["recu_aux_familles"])

    def test_les_especes_restent_masquees_a_qui_cloture_a_l_aveugle(self):
        guichetier = self.compte("guichet@a.sn", "Guichetier", ["eleves.voir", "classes.toutes", "frais.voir", "frais.encaisser"])
        insc = self.inscrire()
        for client in (guichetier, self.caisse):
            self.assertEqual(self.payer(client, insc, 10_000).status_code, 201)
            self.assertEqual(self.payer(client, insc, 5_000).status_code, 201)
            self.assertEqual(self.payer(client, insc, 7_000, moyen="wave", reference="WV-1").status_code, 201)

        # Le guichetier clôture à l'aveugle : ni le total des espèces, ni le total général (on en déduirait les espèces)
        c = self.guichet(guichetier)["ma_caisse"]
        self.assertEqual((c["nombre"], c["total"], c["especes_masquees"]), (3, None, True))
        self.assertEqual({m["moyen"]: (m["nombre"], m["total"]) for m in c["par_moyen"]}, {"especes": (2, None), "wave": (1, 7_000)})
        self.assertEqual(len(c["derniers"]), 3)  # ses propres reçus, un par un, il les connaît
        self.assertIsNotNone(c["premier_recu"])
        self.assertIsNone(self.guichet(guichetier)["file"])  # la liste des retards demande le droit sur les impayés
        # Même règle sur l'accueil
        r = guichetier.get("/api/accueil").json()["ma_caisse"]
        self.assertEqual((r["total"], r["especes_masquees"]), (None, True))

        # Le comptable a le droit de voir la caisse : tout est chiffré, et seulement ses propres encaissements
        c = self.guichet(self.caisse)["ma_caisse"]
        self.assertEqual((c["nombre"], c["total"], c["especes_masquees"]), (3, 22_000, False))
        self.assertEqual({m["moyen"]: m["total"] for m in c["par_moyen"]}, {"especes": 15_000, "wave": 7_000})

        # Après la clôture, le guichet rappelle quand elle a eu lieu
        self.assertEqual(guichetier.post("/api/finances/clotures", {"declare": 15_000}, format="json").status_code, 201)
        self.assertIsNotNone(self.guichet(guichetier)["ma_caisse"]["derniere_cloture"])

    def test_file_les_echeances_de_la_semaine_sinon_les_retards_recents(self):
        a, b = self.inscrire(), self.inscrire(self.eleve2)
        self.payer(self.caisse, b, 40_000)  # Modou ne doit plus que sa dernière mensualité échue
        f = self.guichet(self.caisse)["file"]
        # Aucune échéance cette semaine : les retards, le plus gros d'abord à date égale
        self.assertEqual((f["periode"], f["eleves"], f["montant"]), ("retards", 2, 55_000 + 15_000))
        self.assertEqual([(x["inscription"], x["eleve"], x["matricule"], x["classe"], x["du"]) for x in f["lignes"]],
                         [(a, "Fatou Sow", "A-100", "6e A", 55_000), (b, "Modou Fall", "A-101", "6e A", 15_000)])

        # Une échéance tombe aujourd'hui : la file ne montre plus que la semaine
        jour = timezone.localdate()
        with schema_context(self.ecole_a.schema_name):
            prochaine = Echeance.objects.filter(inscription_id=b, date_limite__gt=jour).order_by("date_limite").first()
            Echeance.objects.filter(pk=prochaine.pk).update(date_limite=jour)
        f = self.guichet(self.caisse)["file"]
        self.assertEqual((f["periode"], f["eleves"], f["montant"]), ("semaine", 1, 15_000))
        self.assertEqual([(x["inscription"], x["du"], x["date"]) for x in f["lignes"]], [(b, 15_000, jour.isoformat())])

    def test_le_compte_de_l_eleve_et_le_telephone_du_responsable_selon_les_droits(self):
        insc = self.inscrire()
        s = self.caisse.get(f"/api/inscriptions/{insc}/situation").json()
        self.assertEqual((s["eleve_id"], s["nom"], s["matricule"], s["responsable"]), (self.eleve.pk, "Fatou Sow", "A-100", None))
        with schema_context(self.ecole_a.schema_name):
            mere = Responsable.objects.create(prenom="Aïda", nom="Sow", telephone="771234567")
            LienResponsable.objects.create(eleve=self.eleve, responsable=mere, lien="mere", contact_principal=True)
        s = self.caisse.get(f"/api/inscriptions/{insc}/situation").json()
        self.assertEqual(s["responsable"], {"nom": "Aïda Sow", "telephone": "771234567"})
        # Sans le droit de voir les élèves, on encaisse sans le téléphone des parents
        sans = self.compte("caisse2@a.sn", "Caisse seule", ["frais.voir", "frais.encaisser"])
        s = sans.get(f"/api/inscriptions/{insc}/situation").json()
        self.assertEqual((s["nom"], s["responsable"]), ("Fatou Sow", None))
        # Avec ce droit mais sans cette classe dans son périmètre : pas de téléphone non plus
        hors = self.compte("caisse3@a.sn", "Caisse d'un autre cycle", ["eleves.voir", "frais.voir", "frais.encaisser"])
        s = hors.get(f"/api/inscriptions/{insc}/situation").json()
        self.assertEqual((s["nom"], s["responsable"]), ("Fatou Sow", None))
