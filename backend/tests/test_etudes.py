"""Lot L : cahier de textes et examens blancs (placement, anonymat, résultats, publication)."""
from datetime import timedelta
from unittest import mock

from django.utils import timezone
from django_tenants.utils import schema_context

from comptes.models import Role, Utilisateur
from pedagogie.models import Cours, Matiere
from scolarite.models import Eleve

from .test_finances import BaseFinances
from .test_isolation import HOTE_A, MDP


class EtudesTests(BaseFinances):
    def setUp(self):
        super().setUp()
        with schema_context(self.ecole_a.schema_name):
            prof = Utilisateur.objects.get(email="prof@a.sn")
            Utilisateur.objects.create_user("prof2@a.sn", MDP, role=Role.ENSEIGNANT)
            self.maths = Matiere.objects.create(nom="Maths")
            self.francais = Matiere.objects.create(nom="Français")
            self.cours = Cours.objects.create(classe=self.sixieme, matiere=self.maths, coefficient=4, enseignant=prof)
            Cours.objects.create(classe=self.sixieme, matiere=self.francais, coefficient=2)
            self.eleve3 = Eleve.objects.create(matricule="A-102", prenom="Awa", nom="Ba", sexe="F")
        self.prof = self.auth(HOTE_A, "prof@a.sn")
        self.prof2 = self.auth(HOTE_A, "prof2@a.sn")
        self.inscriptions = [self.inscrire(e) for e in (self.eleve, self.eleve2, self.eleve3)]

    # ------------------------------------------------------------ cahier de textes
    def test_cahier_de_textes_de_l_enseignant_au_visa(self):
        demain = (timezone.localdate() + timedelta(days=1)).isoformat()
        r = self.prof.post("/api/cahier-de-textes", {"cours": self.cours.pk, "contenu": "Fractions : simplification",
                                                     "devoirs": "Exercices 4 à 7 page 32", "pour_le": demain}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        seance = r.json()["id"]
        # Un collègue ne remplit pas le cahier d'un cours qui n'est pas le sien, et ne le voit pas
        r = self.prof2.post("/api/cahier-de-textes", {"cours": self.cours.pk, "contenu": "Intrus"}, format="json")
        self.assertEqual(r.status_code, 403)
        self.assertEqual(self.prof2.get("/api/cahier-de-textes").json()["seances"], [])
        # Pas de séance écrite à l'avance, pas de séance vide
        self.assertEqual(self.prof.post("/api/cahier-de-textes", {"cours": self.cours.pk, "contenu": "Demain",
                                                                  "date": demain}, format="json").status_code, 400)
        self.assertEqual(self.prof.post("/api/cahier-de-textes", {"cours": self.cours.pk, "contenu": " "},
                                        format="json").status_code, 400)
        # La direction voit tout, repère les cahiers en retard, et vise ; l'enseignant ne vise pas
        d = self.dir.get("/api/cahier-de-textes").json()
        self.assertEqual(len(d["seances"]), 1)
        self.assertEqual([c["matiere"] for c in d["en_retard"]], ["Français"])
        self.assertEqual(self.prof.patch(f"/api/cahier-de-textes/{seance}", {"viser": True}, format="json").status_code, 403)
        self.assertTrue(self.dir.patch(f"/api/cahier-de-textes/{seance}", {"viser": True}, format="json").json()["vise"])
        # Une séance visée ne se modifie plus
        self.assertEqual(self.prof.patch(f"/api/cahier-de-textes/{seance}", {"contenu": "Autre"}, format="json").status_code, 400)
        self.assertEqual(self.prof.delete(f"/api/cahier-de-textes/{seance}").status_code, 400)
        # La caisse n'a rien à y faire
        self.assertEqual(self.caisse.get("/api/cahier-de-textes").status_code, 403)

    # ------------------------------------------------------------ examens blancs
    def session(self):
        r = self.dir.post("/api/examens", {"nom": "BFEM blanc", "type": "bfem", "classes": [self.sixieme.pk]}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        s = r.json()
        self.assertEqual(sorted(e["matiere_nom"] for e in s["epreuves"]), ["Français", "Maths"])  # reprises des cours
        r = self.dir.patch(f"/api/examens/{s['id']}", {"salles": [{"nom": "Salle 1", "places": 2},
                                                                 {"nom": "Salle 2", "places": 5}]}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        r = self.dir.post(f"/api/examens/{s['id']}/placer")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual((r.json()["candidats"], r.json()["sans_place"]), (3, 0))
        return r.json()["session"]

    def test_placement_alphabetique_et_anonymat(self):
        s = self.session()
        self.assertEqual([x["occupes"] for x in s["salles"]], [2, 1])
        placement = self.dir.get(f"/api/examens/{s['id']}/placement").json()
        self.assertEqual([p["nom"] for p in placement], ["Ba Awa", "Fall Modou", "Sow Fatou"])
        self.assertEqual([p["table"] for p in placement], [1, 2, 3])
        self.assertEqual(len({p["anonymat"] for p in placement}), 3)
        # Le correcteur ne voit ni les noms ni le placement ni les résultats
        self.assertEqual(self.prof.get(f"/api/examens/{s['id']}/placement").status_code, 403)
        self.assertEqual(self.prof.get(f"/api/examens/{s['id']}/resultats").status_code, 403)
        maths = next(e for e in s["epreuves"] if e["matiere_nom"] == "Maths")
        feuille = self.prof.get(f"/api/epreuves/{maths['id']}/notes").json()
        self.assertTrue(feuille["anonyme"])
        self.assertEqual({l["nom"] for l in feuille["lignes"]}, {""})
        self.assertEqual(sorted(l["repere"] for l in feuille["lignes"]), sorted(p["anonymat"] for p in placement))
        # Pas assez de places : les candidats en trop sont signalés
        self.dir.patch(f"/api/examens/{s['id']}", {"salles": [{"nom": "Salle 1", "places": 2}]}, format="json")
        self.assertEqual(self.dir.post(f"/api/examens/{s['id']}/placer").json()["sans_place"], 1)
        # La caisse n'organise pas les examens ; l'enseignant non plus
        self.assertEqual(self.caisse.get("/api/examens").status_code, 403)
        self.assertEqual(self.prof.post("/api/examens", {"nom": "X", "classes": [self.sixieme.pk]}, format="json").status_code, 403)

    def test_notes_resultats_et_publication(self):
        s = self.session()
        placement = {p["nom"]: p for p in self.dir.get(f"/api/examens/{s['id']}/placement").json()}
        ep = {e["matiere_nom"]: e["id"] for e in s["epreuves"]}

        def saisir(matiere, notes, client=None):
            feuille = (client or self.prof).get(f"/api/epreuves/{ep[matiere]}/notes").json()["lignes"]
            par_repere = {l["repere"]: l["candidat"] for l in feuille}
            corps = [{"candidat": par_repere[placement[nom]["anonymat"]], **({"absent": True} if v == "abs" else {"valeur": v})}
                     for nom, v in notes.items()]
            return (client or self.prof).put(f"/api/epreuves/{ep[matiere]}/notes", {"notes": corps}, format="json")

        self.assertEqual(saisir("Maths", {"Ba Awa": 16, "Fall Modou": 8, "Sow Fatou": 12}).status_code, 200)
        self.assertEqual(saisir("Maths", {"Ba Awa": 25}).status_code, 400)  # hors barème
        # Publication refusée tant qu'il manque des copies
        r = self.dir.post(f"/api/examens/{s['id']}/publier")
        self.assertEqual(r.status_code, 400)
        self.assertIn("3 note", r.json()["detail"])
        self.assertEqual(saisir("Français", {"Ba Awa": 13, "Fall Modou": "abs", "Sow Fatou": 6}).status_code, 200)
        res = self.dir.get(f"/api/examens/{s['id']}/resultats").json()
        par_nom = {l["nom"]: l for l in res["lignes"]}
        self.assertEqual(par_nom["Ba Awa"]["moyenne"], 15.0)        # (16×4 + 13×2) / 6
        self.assertEqual(par_nom["Ba Awa"]["mention"], "Bien")
        self.assertEqual(par_nom["Sow Fatou"]["moyenne"], 10.0)     # (12×4 + 6×2) / 6
        self.assertEqual(par_nom["Fall Modou"]["moyenne"], 5.33)    # absent en français = zéro
        self.assertFalse(par_nom["Fall Modou"]["admis"])
        self.assertEqual([l["rang"] for l in res["lignes"]], [1, 2, 3])
        syn = res["synthese"]
        self.assertEqual((syn["admis"], syn["taux"], syn["filles"], syn["garcons"]), (2, 67, 100, 0))
        self.assertEqual(syn["mentions"]["Bien"], 1)
        with mock.patch("messagerie.services.notifier") as notifier, self.captureOnCommitCallbacks(execute=True):
            r = self.dir.post(f"/api/examens/{s['id']}/publier")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(notifier.call_count, 3)
        self.assertIn("mention Bien", " ".join(c.args[2] for c in notifier.call_args_list))
        # Publiée : notes verrouillées, anonymat levé, placement figé
        feuille = self.prof.get(f"/api/epreuves/{ep['Maths']}/notes").json()
        self.assertEqual(self.prof.put(f"/api/epreuves/{ep['Maths']}/notes", {"notes": [
            {"candidat": feuille["lignes"][0]["candidat"], "valeur": 10}]}, format="json").status_code, 400)
        self.assertEqual({l["nom"] for l in feuille["lignes"]}, {"Ba Awa", "Fall Modou", "Sow Fatou"})
        self.assertFalse(self.prof.get(f"/api/epreuves/{ep['Maths']}/notes").json()["anonyme"])
        self.assertEqual(self.dir.post(f"/api/examens/{s['id']}/placer").status_code, 400)
        self.assertEqual(self.dir.delete(f"/api/examens/{s['id']}").status_code, 400)
