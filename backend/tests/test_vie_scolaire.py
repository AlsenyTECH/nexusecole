"""Lot I : remise à la sortie, santé, discipline, signalements anonymes, notifications en cascade."""
from datetime import timedelta
from unittest import mock

from django.utils import timezone
from django_tenants.utils import schema_context

from comptes.models import Role, Utilisateur
from messagerie import push, services as messages
from messagerie.models import AbonnementPush, Message
from viescolaire.models import CodeSortie, DossierSante, Signalement

from .test_familles import BaseFamilles
from .test_isolation import HOTE_A, MDP


class BaseVie(BaseFamilles):
    def setUp(self):
        super().setUp()
        self.enfant = self.nouvel_eleve(responsables=[
            {"lien": "mere", "nom": "Ndiaye", "prenom": "Khady", "telephone": "77 123 45 67",
             "acces": {"email": "maman@a.sn", "mot_de_passe": MDP}},
            {"lien": "pere", "nom": "Ndiaye", "prenom": "Omar", "telephone": "76 000 00 00"}])
        self.id = self.enfant["id"]
        with schema_context(self.ecole_a.schema_name):
            from scolarite.models import Eleve
            Utilisateur.objects.create_user("surv@a.sn", MDP, role=Role.SURVEILLANT)
            self.inscription = self.inscrire(Eleve.objects.get(pk=self.id))
        self.surv = self.auth(HOTE_A, "surv@a.sn")
        self.maman = self.auth(HOTE_A, "maman@a.sn")
        self.prof = self.auth(HOTE_A, "prof@a.sn")

    def messages(self, **filtres):
        with schema_context(self.ecole_a.schema_name):
            return list(Message.objects.filter(**filtres))


class SortiesTests(BaseVie):
    def test_parent_autorise_parent_interdit_et_message(self):
        fiche = self.surv.get(f"/api/sorties/eleves/{self.id}").json()
        self.assertEqual(len(fiche["responsables"]), 2)
        mere = next(r for r in fiche["responsables"] if r["lien"] == "Mère")
        pere = next(r for r in fiche["responsables"] if r["lien"] == "Père")
        # Décision de justice : le père ne peut plus récupérer l'enfant
        lien = next(l for l in self.secret.get(f"/api/eleves/{self.id}/responsables").json() if l["lien"] == "pere")
        self.assertEqual(self.secret.patch(f"/api/liens-responsables/{lien['id']}", {"peut_recuperer": False},
                                           format="json").status_code, 200)
        fiche = self.surv.get(f"/api/sorties/eleves/{self.id}").json()
        self.assertEqual([r["nom"] for r in fiche["interdits"]], ["Omar Ndiaye"])
        r = self.surv.post("/api/sorties/remises", {"eleve": self.id, "mode": "responsable", "responsable": pere["responsable"]},
                           format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("PAS autorisé", r.json()["detail"])
        r = self.surv.post("/api/sorties/remises", {"eleve": self.id, "mode": "responsable", "responsable": mere["responsable"]},
                           format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()["remis_a"], "Khady Ndiaye")
        m = self.messages(type="sortie")
        self.assertEqual(len(m), 1)
        self.assertIn("a été remise à Khady Ndiaye (mère)", m[0].texte)
        # Le refus est tracé ; un enseignant n'a pas accès au portail
        self.assertTrue(any(a["action"] == "sortie_refusee" for a in self.dir.get("/api/journal-actions").json()["results"]))
        self.assertEqual(self.prof.get(f"/api/sorties/eleves/{self.id}").status_code, 403)

    def test_personne_autorisee_sortie_autonome_et_exception(self):
        url = f"/api/eleves/{self.id}/personnes-autorisees"
        self.assertEqual(self.surv.post(url, {"nom": "X"}, format="json").status_code, 403)
        p = self.secret.post(url, {"nom": "Awa Diop", "lien": "Tante", "telephone": "70 111 22 33", "piece": "1 234 1990 00001",
                                   "valable_jusqu": str(timezone.localdate() - timedelta(days=1))}, format="json")
        self.assertEqual(p.status_code, 201, p.content)
        pid = p.json()["id"]
        # Téléphone et pièce chiffrés en base
        with schema_context(self.ecole_a.schema_name):
            from django.db import connection
            with connection.cursor() as c:
                c.execute("select telephone, piece from viescolaire_personneautorisee where id=%s", [pid])
                self.assertTrue(all(v.startswith("nx1:") for v in c.fetchone()))
        corps = {"eleve": self.id, "mode": "personne", "personne": pid}
        self.assertEqual(self.surv.post("/api/sorties/remises", corps, format="json").status_code, 400)  # autorisation expirée
        self.secret.patch(f"/api/personnes-autorisees/{pid}", {"valable_jusqu": None}, format="json")
        self.assertEqual(self.surv.post("/api/sorties/remises", corps, format="json").status_code, 201)
        # Sortie autonome : seulement si les parents l'ont autorisée
        seul = {"eleve": self.id, "mode": "seul"}
        self.assertEqual(self.surv.post("/api/sorties/remises", seul, format="json").status_code, 400)
        self.assertEqual(self.secret.patch(f"/api/eleves/{self.id}", {"sortie_autonome": True}, format="json").status_code, 200)
        self.assertEqual(self.surv.post("/api/sorties/remises", seul, format="json").status_code, 201)
        # Exception : nom et accord obligatoires, message urgent, action journalisée
        exc = {"eleve": self.id, "mode": "exception", "remis_a": "Voisin Moussa"}
        self.assertEqual(self.surv.post("/api/sorties/remises", exc, format="json").status_code, 400)
        exc["observation"] = "Accord de la mère par téléphone à 16 h 50"
        self.assertEqual(self.surv.post("/api/sorties/remises", exc, format="json").status_code, 201)
        self.assertTrue(self.messages(type="sortie", urgent=True))
        journal = self.surv.get("/api/sorties/remises").json()
        self.assertEqual((len(journal["remises"]), journal["exceptions"]), (3, 1))

    def test_code_a_usage_unique(self):
        url = f"/api/famille/enfants/{self.id}/codes-sortie"
        self.assertEqual(self.maman.post(f"/api/famille/enfants/{self.eleve.pk}/codes-sortie", {"porteur": "X"},
                                         format="json").status_code, 404)  # pas son enfant
        r = self.maman.post(url, {"porteur": "Tonton Ibou", "lien": "Oncle"}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        code = r.json()["code"]
        self.assertRegex(code, r"^\d{6}$")
        with schema_context(self.ecole_a.schema_name):
            c = CodeSortie.objects.get()
            self.assertNotIn(code, c.empreinte)
            self.assertEqual(len(c.empreinte), 64)
        faux = f"{(int(code) + 1) % 10**6:06d}"
        corps = {"eleve": self.id, "mode": "code"}
        self.assertEqual(self.surv.post("/api/sorties/remises", {**corps, "code": faux}, format="json").status_code, 400)
        # Le code d'un élève ne vaut pas pour un autre
        self.assertEqual(self.surv.post("/api/sorties/remises", {"eleve": self.eleve.pk, "mode": "code", "code": code},
                                        format="json").status_code, 400)
        r = self.surv.post("/api/sorties/remises", {**corps, "code": code}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()["remis_a"], "Tonton Ibou")
        self.assertEqual(self.surv.post("/api/sorties/remises", {**corps, "code": code}, format="json").status_code, 400)  # déjà utilisé
        s = self.maman.get(f"/api/famille/enfants/{self.id}/sorties").json()
        self.assertEqual((len(s["remises"]), s["codes"][0]["utilise_le"] is not None), (1, True))

    def test_codes_bloques_apres_trop_d_erreurs_et_parent_interdit(self):
        url = f"/api/famille/enfants/{self.id}/codes-sortie"
        code = self.maman.post(url, {"porteur": "Tonton Ibou"}, format="json").json()["code"]
        for _ in range(5):
            r = self.surv.post("/api/sorties/remises", {"eleve": self.id, "mode": "code", "code": "000000" if code != "000000" else "111111"},
                               format="json")
            self.assertEqual(r.status_code, 400)
        r = self.surv.post("/api/sorties/remises", {"eleve": self.id, "mode": "code", "code": code}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("bloqués", r.json()["detail"])
        # Un parent à qui l'école ne remet plus l'enfant ne peut pas non plus créer de code
        lien = next(l for l in self.secret.get(f"/api/eleves/{self.id}/responsables").json() if l["lien"] == "mere")
        self.secret.patch(f"/api/liens-responsables/{lien['id']}", {"peut_recuperer": False}, format="json")
        self.assertEqual(self.maman.post(url, {"porteur": "Quelqu'un"}, format="json").status_code, 403)


class SanteTests(BaseVie):
    def test_dossier_chiffre_alerte_et_infirmerie(self):
        url = f"/api/eleves/{self.id}/sante"
        self.assertEqual(self.secret.get(url).status_code, 403)  # le secrétariat ne lit pas le dossier médical
        self.assertEqual(self.dir.put(url, {"niveau": "vital"}, format="json").status_code, 400)  # consigne obligatoire
        r = self.dir.put(url, {"niveau": "vital", "alerte": "Allergie à l'arachide : ne rien servir qui en contient",
                               "allergies": "Arachide (choc anaphylactique en 2024)", "maladies": "Asthme",
                               "conduite": "Stylo d'adrénaline dans le cartable"}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        with schema_context(self.ecole_a.schema_name):
            from django.db import connection
            with connection.cursor() as c:
                c.execute("select alerte, allergies, maladies from viescolaire_dossiersante")
                self.assertTrue(all(v.startswith("nx1:") for v in c.fetchone()))
            self.assertEqual(DossierSante.objects.get().maladies, "Asthme")
        # Seule la consigne courte sort du dossier : fiche élève, portail
        alerte = self.secret.get(f"/api/eleves/{self.id}").json()["alerte_sante"]
        self.assertEqual(alerte["niveau"], "vital")
        self.assertNotIn("Asthme", str(self.secret.get(f"/api/eleves/{self.id}").json()))
        self.assertEqual(self.surv.get(f"/api/sorties/eleves/{self.id}").json()["alerte_sante"]["niveau"], "vital")
        self.assertIsNone(self.secret.get(f"/api/eleves/{self.eleve.pk}").json()["alerte_sante"])
        # Infirmerie : le parent est prévenu, sans le motif médical dans le message
        r = self.dir.post("/api/infirmerie", {"eleve": self.id, "motif": "Crise d'asthme en EPS", "soins": "Ventoline", "suite": "parents"},
                          format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertTrue(r.json()["parents_prevenus"])
        m = self.messages(type="sante")[0]
        self.assertTrue(m.urgent)
        self.assertNotIn("asthme", m.texte.lower())
        self.assertEqual(len(self.dir.get("/api/infirmerie").json()), 1)
        self.assertEqual(self.surv.post("/api/infirmerie", {"eleve": self.id, "motif": "Fièvre"}, format="json").status_code, 403)
        # Le parent relit le dossier de son enfant ; consultation par l'école journalisée
        d = self.maman.get(f"/api/famille/enfants/{self.id}/sante").json()
        self.assertEqual((d["maladies"], len(d["visites"])), ("Asthme", 1))
        self.dir.get(url)
        self.assertTrue(any(a["action"] == "dossier_sante_consulte" for a in self.dir.get("/api/journal-actions").json()["results"]))


class DisciplineTests(BaseVie):
    def test_incidents_merites_et_perimetre(self):
        r = self.dir.post("/api/discipline", {"eleve": self.id, "nature": "incident", "categorie": "bagarre", "gravite": 3},
                           format="json")
        self.assertEqual(r.status_code, 400)  # incident sérieux sans description
        r = self.dir.post("/api/discipline", {"eleve": self.id, "nature": "incident", "categorie": "bagarre", "gravite": 3,
                                               "description": "Bagarre dans la cour à la récréation de 10 h",
                                               "sanction": "convocation"}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual((r.json()["points"], r.json()["parents_informes"]), (-6, True))
        incident = r.json()["id"]
        r = self.dir.post("/api/discipline", {"eleve": self.id, "nature": "merite", "categorie": "entraide"}, format="json")
        self.assertEqual((r.status_code, r.json()["points"]), (201, 1))
        self.assertEqual(self.dir.post("/api/discipline", {"eleve": self.id, "nature": "merite", "categorie": "bagarre"},
                                        format="json").status_code, 400)
        d = self.dir.get(f"/api/discipline?eleve={self.id}").json()
        self.assertEqual((d["points"], d["incidents"], d["merites"]), (-5, 1, 1))
        m = self.messages(type="discipline")
        self.assertEqual(len(m), 2)
        self.assertTrue(any("contact avec l'école" in x.texte and x.urgent for x in m))
        # Le parent voit le bilan de son enfant ; la caisse n'a pas accès
        v = self.maman.get(f"/api/famille/enfants/{self.id}/vie-scolaire").json()
        self.assertEqual((v["points"], len(v["faits"])), (-5, 2))
        self.assertEqual(self.caisse.get("/api/discipline").status_code, 403)
        # Le surveillant et l'enseignant sans classe attribuée ne voit rien et ne peut rien saisir pour cet élève
        self.assertEqual(self.surv.get("/api/discipline").json()["faits"], [])
        self.assertEqual(self.prof.get("/api/discipline").json()["faits"], [])
        self.assertEqual(self.prof.post("/api/discipline", {"eleve": self.id, "nature": "merite", "categorie": "entraide"},
                                        format="json").status_code, 400)
        # Retrait : l'auteur ou la direction
        self.assertEqual(self.dir.delete(f"/api/discipline/{incident}").status_code, 204)
        self.assertEqual(self.dir.get(f"/api/discipline?eleve={self.id}").json()["points"], 1)


class SignalementTests(BaseVie):
    def test_depot_anonyme_suivi_et_traitement(self):
        anonyme = self.client_pour(HOTE_A)
        self.assertIn("harcelement", anonyme.get("/api/signalements").json()["categories"])
        self.assertEqual(anonyme.post("/api/signalements", {"categorie": "harcelement", "texte": "court"}, format="json").status_code, 400)
        r = anonyme.post("/api/signalements", {"categorie": "harcelement", "lieu": "Cour, derrière la cantine",
                                               "texte": "Un groupe de 4e s'en prend tous les jours à un élève de 6e A."}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        code = r.json()["code"]
        with schema_context(self.ecole_a.schema_name):
            s = Signalement.objects.get()
            self.assertNotEqual(s.empreinte, code)
            from django.db import connection
            with connection.cursor() as c:
                c.execute("select texte from viescolaire_signalement")
                self.assertTrue(c.fetchone()[0].startswith("nx1:"))
        # Réservé aux personnes habilitées
        self.assertEqual(self.surv.get("/api/signalements/gestion").status_code, 403)
        liste = self.dir.get("/api/signalements/gestion").json()
        self.assertEqual((liste["nouveaux"], len(liste["signalements"])), (1, 1))
        sid = liste["signalements"][0]["id"]
        self.dir.post(f"/api/signalements/gestion/{sid}", {"reponse": "À vérifier avec le surveillant général", "interne": True}, format="json")
        r = self.dir.post(f"/api/signalements/gestion/{sid}", {"reponse": "Merci. Peux-tu nous dire à quelle heure cela se passe ?"},
                          format="json")
        self.assertEqual((r.status_code, r.json()["statut"], len(r.json()["echanges"])), (200, "en_cours", 2))
        # L'auteur suit avec son code : il lit la réponse, pas la note interne, et peut répondre
        self.assertEqual(anonyme.post("/api/signalements/suivi", {"code": "AAAA-BBBB-CCCC-DDDD"}, format="json").status_code, 400)
        suivi = anonyme.post("/api/signalements/suivi", {"code": code.lower()}, format="json").json()
        self.assertEqual([e["texte"][:5] for e in suivi["echanges"]], ["Merci"])
        self.assertIsNone(suivi["id"])
        suivi = anonyme.post("/api/signalements/suivi", {"code": code, "message": "À la récréation de 10 h."}, format="json").json()
        self.assertEqual(len(suivi["echanges"]), 2)
        self.assertEqual(self.dir.post(f"/api/signalements/gestion/{sid}", {"statut": "clos"}, format="json").json()["statut"], "clos")
        self.assertEqual(anonyme.post("/api/signalements/suivi", {"code": code, "message": "Encore moi"}, format="json").status_code, 400)


class CascadeTests(BaseVie):
    def test_application_d_abord_puis_telephone(self):
        # Clé du serveur : stable, point P-256 non compressé (65 octets)
        infos = self.maman.get("/api/push").json()
        self.assertEqual(infos["cle_publique"], push.cle_publique())
        self.assertEqual(len(infos["cle_publique"]), 87)
        self.assertEqual(self.maman.post("/api/push", {"endpoint": "http://x"}, format="json").status_code, 400)
        abo = {"endpoint": "https://push.exemple/abc", "keys": {"p256dh": "B" * 87, "auth": "A" * 22}}
        self.assertEqual(self.maman.post("/api/push", abo, format="json").status_code, 201)
        mere = next(r for r in self.surv.get(f"/api/sorties/eleves/{self.id}").json()["responsables"] if r["lien"] == "Mère")
        with mock.patch("pywebpush.webpush") as envoi:
            self.surv.post("/api/sorties/remises", {"eleve": self.id, "mode": "responsable", "responsable": mere["responsable"]},
                           format="json")
        self.assertEqual(envoi.call_count, 1)
        m = self.messages(type="sortie")[0]
        self.assertEqual((m.canal, m.statut, m.pousse_le is not None), ("app", "envoye", True))  # pas de SMS : gratuit
        # Non lue au-delà du délai : le message part par téléphone (ici la boîte d'envoi, sans fournisseur)
        with schema_context(self.ecole_a.schema_name):
            self.assertEqual(messages.escalader(), 0)
            Message.objects.filter(pk=m.pk).update(cree_le=timezone.now() - timedelta(hours=1))
            self.assertEqual(messages.escalader(), 1)
            self.assertEqual(Message.objects.get(pk=m.pk).canal, "whatsapp")
        # Lue dans l'application : plus d'escalade
        with mock.patch("pywebpush.webpush"):
            self.dir.post("/api/infirmerie", {"eleve": self.id, "motif": "Mal de tête", "suite": "classe"}, format="json")
        n = self.maman.get("/api/famille/notifications").json()
        self.assertEqual((n["non_lus"], len(n["messages"])), (2, 2))
        self.assertEqual(self.maman.post("/api/famille/notifications").json()["lus"], 2)
        with schema_context(self.ecole_a.schema_name):
            Message.objects.update(cree_le=timezone.now() - timedelta(hours=1))
            self.assertEqual(messages.escalader(), 0)
        # Urgent : application ET téléphone tout de suite
        with mock.patch("pywebpush.webpush"):
            self.dir.post("/api/infirmerie", {"eleve": self.id, "motif": "Chute dans l'escalier", "suite": "evacue"}, format="json")
        u = self.messages(urgent=True)[0]
        self.assertEqual((u.canal, u.pousse_le is not None), ("whatsapp", True))
        # Abonnement révoqué par le navigateur : supprimé, et le message passe par le téléphone
        from pywebpush import WebPushException
        with mock.patch("pywebpush.webpush", side_effect=WebPushException("parti", response=mock.Mock(status_code=410))):
            self.surv.post("/api/sorties/remises", {"eleve": self.id, "mode": "responsable", "responsable": mere["responsable"]},
                           format="json")
        with schema_context(self.ecole_a.schema_name):
            self.assertFalse(AbonnementPush.objects.exists())
            self.assertEqual(Message.objects.filter(type="sortie").first().canal, "whatsapp")
