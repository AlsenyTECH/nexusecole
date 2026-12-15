"""Lot K : transport scolaire (lignes, conduite, pointages, alertes, clôture)."""
from django_tenants.utils import schema_context

from carte.services import carte_de, qr_carte
from comptes.models import Role, RoleEcole, Utilisateur
from messagerie.models import Message
from scolarite.models import Eleve
from transport import services
from transport.models import Pointage, Trajet

from .test_finances import BaseFinances
from .test_isolation import HOTE_A, MDP


class TransportTests(BaseFinances):
    def setUp(self):
        super().setUp()
        with schema_context(self.ecole_a.schema_name):
            role = RoleEcole.objects.get(nom="Chauffeur / accompagnateur")
            self.chauffeur = Utilisateur.objects.create_user("car1@a.sn", MDP, role=Role.PERSONNEL, role_ecole=role)
            Utilisateur.objects.create_user("car2@a.sn", MDP, role=Role.PERSONNEL, role_ecole=role)
            Eleve.objects.filter(pk__in=[self.eleve.pk, self.eleve2.pk]).update(telephone_parent="771234567")
            self.qr = qr_carte(carte_de(self.eleve))
        self.car = self.auth(HOTE_A, "car1@a.sn")
        self.autre = self.auth(HOTE_A, "car2@a.sn")
        r = self.dir.post("/api/transport/lignes", {
            "nom": "Ligne Nord", "vehicule": "Car 1", "chauffeur": self.chauffeur.pk,
            "arrets": [{"nom": "Parcelles", "heure_matin": "06:45", "latitude": 14.7645, "longitude": -17.4140},
                       {"nom": "Liberté 6", "heure_matin": "07:05", "latitude": 14.7247, "longitude": -17.4622}]}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.ligne = r.json()
        self.a1, self.a2 = (a["id"] for a in self.ligne["arrets"])
        self.i1, self.i2 = self.inscrire(), self.inscrire(self.eleve2)
        for insc, arret in ((self.i1, self.a1), (self.i2, self.a2)):
            r = self.dir.post("/api/transport/eleves", {"inscription": insc, "arret": arret}, format="json")
            self.assertEqual(r.status_code, 201, r.content)

    def depart(self, sens="matin"):
        r = self.car.post("/api/transport/mes-lignes", {"ligne": self.ligne["id"], "sens": sens}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        return r.json()

    def messages(self):
        with schema_context(self.ecole_a.schema_name):
            return list(Message.objects.filter(type="transport").order_by("pk").values_list("texte", flat=True))

    def test_chacun_son_car(self):
        self.assertEqual([l["nom"] for l in self.car.get("/api/transport/mes-lignes").json()], ["Ligne Nord"])
        self.assertEqual(self.autre.get("/api/transport/mes-lignes").json(), [])
        t = self.depart()
        self.assertEqual(self.autre.get(f"/api/transport/trajets/{t['id']}").status_code, 403)
        self.assertEqual(self.autre.post(f"/api/transport/trajets/{t['id']}/pointer", {"eleve": self.eleve.pk},
                                         format="json").status_code, 403)
        # Le chauffeur ne paramètre rien ; un enseignant n'a aucun accès
        self.assertEqual(self.car.get("/api/transport/lignes").status_code, 403)
        self.assertEqual(self.auth(HOTE_A, "prof@a.sn").get("/api/transport/mes-lignes").status_code, 403)

    def test_ramassage_du_matin(self):
        t = self.depart()
        self.assertEqual([a["nom"] for a in t["arrets"]], ["Parcelles", "Liberté 6"])
        self.assertEqual(t["prochain"], self.a1)
        url = f"/api/transport/trajets/{t['id']}"
        with self.captureOnCommitCallbacks(execute=True):
            r = self.car.post(f"{url}/pointer", {"code": self.qr}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()["pointage"]["type"], "montee")
        self.assertEqual(r.json()["a_bord"], 1)
        self.assertEqual(r.json()["prochain"], self.a2)  # l'arrêt 1 est servi : tout le monde y est monté
        # Le car est encore loin de Liberté 6 : pas d'alerte ; puis il s'approche : une alerte, une seule
        self.assertEqual(self.car.post(f"{url}/position", {"latitude": 14.7645, "longitude": -17.4140}, format="json").json()["prevenus"], 0)
        proche = {"latitude": 14.7290, "longitude": -17.4590}
        self.assertEqual(self.car.post(f"{url}/position", proche, format="json").json()["prevenus"], 1)
        self.assertEqual(self.car.post(f"{url}/position", proche, format="json").json()["prevenus"], 0)
        # Le second élève n'est pas à l'arrêt
        with self.captureOnCommitCallbacks(execute=True):
            r = self.car.post(f"{url}/pointer", {"eleve": self.eleve2.pk, "type": "absent"}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertIsNone(r.json()["prochain"])
        # Clôture : tour du car obligatoire, puis refus tant qu'un élève est noté à bord
        self.assertEqual(self.car.post(f"{url}/terminer", {}, format="json").status_code, 400)
        r = self.car.post(f"{url}/terminer", {"car_verifie": True}, format="json")
        self.assertEqual(r.status_code, 409)
        self.assertEqual([x["id"] for x in r.json()["a_bord"]], [self.eleve.pk])
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.car.post(f"{url}/arrivee", {}, format="json").json()["descendus"], 1)
        r = self.car.post(f"{url}/terminer", {"car_verifie": True}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()["statut"], "termine")
        self.assertEqual(self.car.post(f"{url}/pointer", {"eleve": self.eleve.pk}, format="json").status_code, 400)
        textes = self.messages()
        self.assertEqual(len(textes), 4, textes)
        self.assertIn("est montée dans le car", textes[0])
        self.assertIn("arrive dans environ", textes[1])
        self.assertIn("n'était pas à l'arrêt Liberté 6", textes[2])
        self.assertIn("bien arrivée à l'école", textes[3])
        suivi = self.dir.get("/api/transport/suivi").json()["lignes"][0]["trajets"][0]
        self.assertEqual((suivi["montes"], suivi["descendus"], suivi["absents"], suivi["a_bord"]), (1, 1, 1, 0))

    def test_retour_du_soir_et_descente_oubliee(self):
        t = self.depart("soir")
        self.assertEqual([a["nom"] for a in t["arrets"]], ["Liberté 6", "Parcelles"])  # ordre inversé le soir
        url = f"/api/transport/trajets/{t['id']}"
        for e in (self.eleve, self.eleve2):
            self.assertEqual(self.car.post(f"{url}/pointer", {"eleve": e.pk}, format="json").status_code, 200)
        r = self.car.post(f"{url}/pointer", {"eleve": self.eleve2.pk}, format="json")  # second passage = descente
        self.assertEqual(r.json()["pointage"]["type"], "descente")
        # Erreur de saisie : le chauffeur annule la descente
        self.assertEqual(self.car.delete(f"/api/transport/pointages/{r.json()['pointage']['id']}").status_code, 204)
        r = self.car.post(f"{url}/terminer", {"car_verifie": True}, format="json")
        self.assertEqual(r.status_code, 409)
        self.assertEqual(len(r.json()["a_bord"]), 2)
        r = self.car.post(f"{url}/terminer", {"car_verifie": True, "forcer": True}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        with schema_context(self.ecole_a.schema_name):
            self.assertEqual(Pointage.objects.filter(trajet_id=t["id"], type="descente", force=True).count(), 2)
            self.assertEqual(Trajet.objects.get(pk=t["id"]).statut, "termine")

    def test_eleve_qui_n_est_pas_sur_la_ligne(self):
        with schema_context(self.ecole_a.schema_name):
            intrus = Eleve.objects.create(matricule="A-200", prenom="Awa", nom="Diop", sexe="F")
        t = self.depart()
        url = f"/api/transport/trajets/{t['id']}/pointer"
        r = self.car.post(url, {"eleve": intrus.pk}, format="json")
        self.assertEqual(r.status_code, 409)
        self.assertTrue(r.json()["confirmer"])
        r = self.car.post(url, {"eleve": intrus.pk, "forcer": True}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual([e["id"] for e in r.json()["autres"]], [intrus.pk])

    def test_arret_sans_position_et_vue_des_parents(self):
        arrets = [{"id": self.a1, "nom": "Parcelles"}, {"id": self.a2, "nom": "Liberté 6"}]  # positions retirées
        self.assertEqual(self.dir.patch(f"/api/transport/lignes/{self.ligne['id']}", {"arrets": arrets}, format="json").status_code, 200)
        t = self.depart()
        url = f"/api/transport/trajets/{t['id']}"
        r = self.car.post(f"{url}/arret", {"arret": self.a1}, format="json")  # le car quitte Parcelles
        self.assertEqual(r.json()["prevenus"], 1)
        self.assertIn("vient de quitter l'arrêt Parcelles", self.messages()[-1])
        # Le chauffeur enregistre la position de l'arrêt où il se trouve
        r = self.car.post(f"{url}/arret", {"arret": self.a2, "fixer_position": True, "latitude": 14.72, "longitude": -17.46}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        with schema_context(self.ecole_a.schema_name):
            vue = services.pour_famille(self.eleve2)
            self.assertEqual(vue["affectation"]["arret"], "Liberté 6")
            self.assertEqual(vue["en_route"]["etat"], "a_prendre")
            self.assertIsNone(services.pour_famille(Eleve.objects.create(matricule="A-300", prenom="X", nom="Y"))["affectation"])
        # Un arrêt qui a des élèves ne se supprime pas
        r = self.dir.patch(f"/api/transport/lignes/{self.ligne['id']}", {"arrets": [arrets[0]]}, format="json")
        self.assertEqual(r.status_code, 400)
