"""Accueil par rôle : chacun ne reçoit que les blocs que ses droits lui ouvrent, avec des chiffres justes."""
from datetime import time

from django.utils import timezone
from django_tenants.utils import schema_context

from comptes.models import Role, Utilisateur
from pedagogie.models import Creneau

from .test_isolation import HOTE_A, MDP
from .test_pedagogie import BasePedagogie


def creneau_du_moment():
    return "matin" if timezone.localtime().hour < 13 else "apres_midi"


class AccueilTests(BasePedagogie):
    def accueil(self, client):
        r = client.get("/api/accueil")
        self.assertEqual(r.status_code, 200, r.content)
        return r.json()

    def test_chaque_role_ne_recoit_que_ses_blocs(self):
        # Sans connexion : refus net (et non une erreur du serveur), ici comme sur les deux autres adresses « pour tout compte »
        anonyme = self.client_pour(HOTE_A)
        for adresse in ("/api/accueil", "/api/tableau-de-bord", "/api/push"):
            self.assertEqual(anonyme.get(adresse).status_code, 401, adresse)
        self.assertEqual(anonyme.post("/api/push", {"endpoint": "https://x.test/a", "keys": {"p256dh": "a", "auth": "b"}},
                                      format="json").status_code, 401)

        d = self.accueil(self.dir)
        for bloc in ("parapheur", "presence", "sans_justificatif", "finances", "ma_caisse", "cahiers"):
            self.assertIn(bloc, d)
        self.assertNotIn("ma_journee", d)  # le directeur n'enseigne pas
        self.assertEqual(set(d["parapheur"]), {"depenses", "admissions", "signalements", "annulations", "total"})
        self.assertEqual((d["eleves_inscrits"], d["classes"], d["filles"]), (3, 1, 2))

        # Enseignant : sa journée et l'appel de ses classes ; ni argent, ni parapheur, ni suivi des cahiers
        p = self.accueil(self.prof_c)
        for bloc in ("presence", "sans_justificatif", "ma_journee"):
            self.assertIn(bloc, p)
        for bloc in ("parapheur", "finances", "ma_caisse", "cahiers", "portail"):
            self.assertNotIn(bloc, p)

        # Caissier : l'argent et sa propre caisse ; il ne signe rien et ne fait pas l'appel
        c = self.accueil(self.caisse)
        for bloc in ("finances", "ma_caisse"):
            self.assertIn(bloc, c)
        for bloc in ("parapheur", "presence", "sans_justificatif", "ma_journee", "cahiers"):
            self.assertNotIn(bloc, c)

        # Parent : aucun bloc de gestion, et aucun effectif de l'école
        with schema_context(self.ecole_a.schema_name):
            Utilisateur.objects.create_user("parent@a.sn", MDP, role=Role.PARENT)
        f = self.accueil(self.auth(HOTE_A, "parent@a.sn"))
        self.assertEqual(set(f), {"jour", "annee", "eleves_inscrits", "classes", "filles"})
        self.assertEqual((f["eleves_inscrits"], f["classes"]), (0, 0))

    def test_parapheur_la_depense_attend_puis_disparait(self):
        r = self.caisse.post("/api/depenses", {"libelle": "Réparation du groupe", "montant": 180_000, "categorie": "entretien",
                                               "fournisseur": "Garage Sow"}, format="json")
        self.assertEqual(r.json()["statut"], "attente")
        depenses = self.accueil(self.dir)["parapheur"]["depenses"]
        self.assertEqual(depenses["total"], 1)
        piece = depenses["pieces"][0]
        self.assertEqual((piece["libelle"], piece["montant"], piece["fournisseur"], piece["a_moi"]),
                         ("Réparation du groupe", 180_000, "Garage Sow", False))
        self.assertNotIn("parapheur", self.accueil(self.caisse))  # qui saisit ne voit pas le parapheur
        self.assertEqual(self.dir.post(f"/api/depenses/{piece['id']}", {"accepter": True}, format="json").status_code, 200)
        apres = self.accueil(self.dir)["parapheur"]
        self.assertEqual((apres["depenses"]["total"], apres["total"]), (0, 0))

    def test_presence_du_moment_et_absences_a_justifier(self):
        jour, creneau = str(timezone.localdate()), creneau_du_moment()
        avant = self.accueil(self.dir)["presence"]
        self.assertEqual((avant["classes"], avant["appels_faits"], avant["taux"]), (1, 0, None))
        r = self.prof_c.post("/api/appel", {"classe": self.sixieme.pk, "date": jour, "creneau": creneau, "eleves": [
            {"inscription": self.i1, "etat": "present"}, {"inscription": self.i2, "etat": "absence"},
            {"inscription": self.i3, "etat": "retard"}]}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        p = self.accueil(self.dir)["presence"]
        self.assertEqual((p["creneau"], p["appels_faits"], p["inscrits"], p["absents"], p["retards"]), (creneau, 1, 3, 1, 1))
        self.assertEqual(p["taux"], round(1 - 1 / 3, 3))
        self.assertEqual(p["par_classe"], [{"id": self.sixieme.pk, "nom": "6e A", "effectif": 3, "fait": True, "absents": 1, "retards": 1}])
        # Un professeur d'une autre classe ne verrait rien ; celui de la classe voit l'absence à justifier (pas le retard)
        s = self.accueil(self.prof_c)["sans_justificatif"]
        self.assertEqual(s["total"], 1)
        self.assertEqual(s["absences"][0]["eleve"], "Modou Fall")
        self.assertEqual(self.prof_c.patch(f"/api/absences/{s['absences'][0]['id']}", {"justifiee": True, "motif": "Malade"},
                                           format="json").status_code, 200)
        self.assertEqual(self.accueil(self.prof_c)["sans_justificatif"]["total"], 0)
        # Surveillant sans classe affectée : périmètre vide
        vide = self.accueil(self.auth(HOTE_A, "surv2@a.sn"))
        self.assertEqual((vide["presence"]["classes"], vide["sans_justificatif"]["total"]), (0, 0))

    def test_finances_de_l_ecole_et_caisse_personnelle(self):
        self.assertEqual(self.payer(self.caisse, self.i1, 25_000).status_code, 201)
        self.assertEqual(self.payer(self.dir, self.i2, 10_000, moyen="wave", reference="W-1").status_code, 201)
        c = self.accueil(self.caisse)
        self.assertEqual((c["ma_caisse"]["nombre"], c["ma_caisse"]["total"]), (1, 25_000))
        self.assertEqual(c["ma_caisse"]["par_moyen"], [{"moyen": "especes", "libelle": "Espèces", "total": 25_000, "nombre": 1}])
        f = c["finances"]
        self.assertEqual((f["encaisse_jour"], f["encaisse_semaine"], f["encaisse_mois"]), (35_000, 35_000, 35_000))
        self.assertEqual(len(f["semaines"]), 6)
        self.assertEqual(([s["total"] for s in f["semaines"][:5]], f["semaines"][-1]["total"]), ([0] * 5, 35_000))
        self.assertEqual(f["familles_en_retard"], 3)
        self.assertGreater(f["impayes"], 0)
        self.assertEqual(len(f["derniers_paiements"]), 2)
        d = self.accueil(self.dir)
        self.assertEqual((d["ma_caisse"]["nombre"], d["ma_caisse"]["total"]), (1, 10_000))  # jamais la caisse des collègues

    def test_journee_de_l_enseignant_et_suivi_des_cahiers(self):
        jour = timezone.localdate()
        with schema_context(self.ecole_a.schema_name):
            Creneau.objects.create(cours=self.maths, jour=jour.isoweekday(), debut=time(8, 0), fin=time(10, 0), salle="S3")
            Creneau.objects.create(cours=self.francais, jour=jour.isoweekday(), debut=time(10, 0), fin=time(12, 0))
        ev = self.evaluation(self.prof_c, self.maths)
        j = self.accueil(self.prof_c)["ma_journee"]
        self.assertEqual(j["nb_cours"], 1)
        self.assertEqual([(c["matiere"], c["classe"], c["debut"], c["salle"], c["cahier_fait"], c["appel_fait"]) for c in j["cours"]],
                         [("Mathématiques", "6e A", "08:00:00", "S3", False, False)])  # pas le cours du collègue
        self.assertEqual([(e["id"], e["notes"], e["effectif"]) for e in j["a_noter"]], [(ev, 0, 3)])
        self.assertEqual(self.accueil(self.dir)["cahiers"], {"cours": 2, "a_jour": 0, "en_retard": 2})

        self.noter(self.prof_c, ev, {self.i1: {"valeur": 12}, self.i2: {"valeur": 9}, self.i3: {"absent": True}})
        r = self.prof_c.post("/api/cahier-de-textes", {"cours": self.maths.pk, "contenu": "Fractions : simplification"}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.prof_c.post("/api/appel", {"classe": self.sixieme.pk, "date": str(jour), "creneau": "matin", "eleves": []}, format="json")
        j = self.accueil(self.prof_c)["ma_journee"]
        self.assertEqual(j["a_noter"], [])
        self.assertEqual((j["cours"][0]["cahier_fait"], j["cours"][0]["appel_fait"]), (True, True))
        self.assertEqual(self.accueil(self.dir)["cahiers"], {"cours": 2, "a_jour": 1, "en_retard": 1})
