"""Lot sécurité : TOTP (RFC 4226/6238), double authentification, mot de passe oublié, journal, export CDP."""
import io
import os
import re
import zipfile
from unittest import mock

from django.core import mail
from django.core.management import call_command
from django.test import SimpleTestCase
from django_tenants.utils import schema_context

from comptes import securite
from comptes.models import JournalAction, Utilisateur

from .test_finances import BaseFinances
from .test_isolation import HOTE_A, MDP


class TotpRfcTests(SimpleTestCase):
    SECRET_RFC = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"  # « 12345678901234567890 » en base32

    def test_vecteurs_rfc4226(self):
        attendus = ["755224", "287082", "359152", "969429", "338314", "254676", "287922", "162583", "399871", "520489"]
        self.assertEqual([securite.hotp(self.SECRET_RFC, i) for i in range(10)], attendus)

    def test_vecteurs_rfc6238_sur_six_chiffres(self):
        # Annexe B de la RFC 6238 (SHA-1), tronqués aux 6 derniers chiffres
        for t, code in ((59, "287082"), (1111111109, "081804"), (1234567890, "005924"), (2000000000, "279037")):
            self.assertEqual(securite.totp(self.SECRET_RFC, t), code)

    def test_fenetre_de_tolerance(self):
        s = securite.nouveau_secret()
        t = 1_800_000_000
        self.assertTrue(securite.verifier_totp(s, securite.totp(s, t - 30), instant=t))
        self.assertFalse(securite.verifier_totp(s, securite.totp(s, t - 90), instant=t))
        self.assertFalse(securite.verifier_totp(s, "abc", instant=t))

    def test_chiffrement_du_secret(self):
        s = securite.nouveau_secret()
        c = securite.chiffrer(s)
        self.assertNotIn(s, c)
        self.assertEqual(securite.dechiffrer(c), s)


class DeuxFacteursTests(BaseFinances):
    def activer(self):
        s = self.dir.post("/api/moi/deux-facteurs", {"action": "preparer"}, format="json").json()["secret"]
        r = self.dir.post("/api/moi/deux-facteurs", {"action": "activer", "code": securite.totp(s)}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        return s, r.json()["codes_secours"]

    def test_activation_et_connexion_avec_code(self):
        s, codes = self.activer()
        self.assertEqual(len(codes), 8)
        r = self.connexion(HOTE_A, "dir@a.sn")
        self.assertEqual(r.status_code, 401)
        self.assertIn("code_2fa_requis", str(r.content))
        cl = self.client_pour(HOTE_A)
        r = cl.post("/api/auth/connexion", {"email": "dir@a.sn", "password": MDP, "code": "000000"}, format="json")
        self.assertIn("code_2fa_invalide", str(r.content))
        r = cl.post("/api/auth/connexion", {"email": "dir@a.sn", "password": MDP, "code": securite.totp(s)},
                    format="json")
        self.assertEqual(r.status_code, 200, r.content)
        # Code de secours : utilisable une seule fois
        r = cl.post("/api/auth/connexion", {"email": "dir@a.sn", "password": MDP, "code": codes[0]}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        r = cl.post("/api/auth/connexion", {"email": "dir@a.sn", "password": MDP, "code": codes[0]}, format="json")
        self.assertEqual(r.status_code, 401)

    def test_desactivation_exige_mot_de_passe_et_code(self):
        s, _ = self.activer()
        r = self.dir.post("/api/moi/deux-facteurs", {"action": "desactiver", "mot_de_passe": "faux", "code": securite.totp(s)},
                          format="json")
        self.assertEqual(r.status_code, 400)
        r = self.dir.post("/api/moi/deux-facteurs", {"action": "desactiver", "mot_de_passe": MDP, "code": securite.totp(s)},
                          format="json")
        self.assertEqual(r.json(), {"actif": False})
        self.assertEqual(self.connexion(HOTE_A, "dir@a.sn").status_code, 200)


class MotDePasseOublieTests(BaseFinances):
    def lien(self):
        return re.search(r"uid=([^&]+)&jeton=(\S+)", mail.outbox[-1].body).groups()

    def test_parcours_complet_et_lien_a_usage_unique(self):
        r = self.client_pour(HOTE_A).post("/api/auth/mot-de-passe-oublie", {"email": "dir@a.sn"}, format="json")
        self.assertEqual(r.status_code, 200)
        uid, jeton = self.lien()
        cl = self.client_pour(HOTE_A)
        r = cl.post("/api/auth/reinitialiser", {"uid": uid, "jeton": jeton, "mot_de_passe": "123"}, format="json")
        self.assertEqual(r.status_code, 400)  # trop faible
        nouveau = "Baobab-Thies-2027"
        r = cl.post("/api/auth/reinitialiser", {"uid": uid, "jeton": jeton, "mot_de_passe": nouveau}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(self.connexion(HOTE_A, "dir@a.sn", nouveau).status_code, 200)
        r = cl.post("/api/auth/reinitialiser", {"uid": uid, "jeton": jeton, "mot_de_passe": "Autre-Mot-2027"}, format="json")
        self.assertEqual(r.status_code, 400)

    def test_compte_inconnu_meme_reponse_sans_courriel(self):
        cl = self.client_pour(HOTE_A)
        a = cl.post("/api/auth/mot-de-passe-oublie", {"email": "inconnu@a.sn"}, format="json")
        self.assertEqual(a.status_code, 200)
        self.assertEqual(len(mail.outbox), 0)

    def test_la_direction_genere_un_lien(self):
        with schema_context(self.ecole_a.schema_name):
            pid = Utilisateur.objects.get(email="prof@a.sn").pk
        r = self.dir.post(f"/api/comptes/{pid}/lien-reinitialisation", {}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertIn("/reinitialiser?uid=", r.json()["lien"])
        self.assertEqual(self.caisse.post(f"/api/comptes/{pid}/lien-reinitialisation", {}, format="json").status_code, 403)


class JournalEtExportTests(BaseFinances):
    def test_connexions_et_annulations_journalisees(self):
        self.connexion(HOTE_A, "dir@a.sn", "mauvais")
        insc = self.inscrire()
        pid = self.caisse.post("/api/paiements", {"inscription": insc, "montant": 25_000, "moyen": "especes"},
                               format="json").json()["id"]
        self.dir.post(f"/api/paiements/{pid}/annuler", {"motif": "Erreur"}, format="json")
        actions = [j["action"] for j in self.dir.get("/api/journal-actions").json()["results"]]
        for a in ("connexion.echec", "connexion.reussie", "paiement.annule"):
            self.assertIn(a, actions)
        self.assertEqual(self.caisse.get("/api/journal-actions").status_code, 403)

    def test_export_complet_zip(self):
        self.inscrire()
        r = self.dir.get("/api/ecole/export")
        self.assertEqual(r.status_code, 200)
        z = zipfile.ZipFile(io.BytesIO(b"".join(r.streaming_content) if r.streaming else r.content))
        self.assertIn("eleves.csv", z.namelist())
        self.assertIn("Fatou", z.read("eleves.csv").decode("utf-8-sig"))
        with schema_context(self.ecole_a.schema_name):
            self.assertTrue(JournalAction.objects.filter(action="donnees.export_complet").exists())
        self.assertEqual(self.caisse.get("/api/ecole/export").status_code, 403)


class ReinitialisationUrgenceTests(BaseFinances):
    def test_commande_reactive_et_coupe_la_2fa(self):
        with schema_context(self.ecole_a.schema_name):
            Utilisateur.objects.filter(email="dir@a.sn").update(is_active=False, totp_actif=True)
        with mock.patch.dict(os.environ, {"REINITIALISER_MOT_DE_PASSE": "Urgence-Dakar-2027"}):
            call_command("reinitialiser_acces", email="DIR@a.sn", stdout=io.StringIO())
        self.assertEqual(self.connexion(HOTE_A, "dir@a.sn", "Urgence-Dakar-2027").status_code, 200)
