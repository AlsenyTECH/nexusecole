"""Lot C : paiement des échéances par mobile money (simulateur et Wave signé), rapprochement de relevé,
échéancier souple, messages automatiques aux familles (reçu, absence, relance)."""
import hashlib
import hmac
import json
import time
from datetime import date, timedelta
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.utils import timezone
from django_tenants.utils import schema_context

from carte import paiement_mobile
from finances.models import Echeance, Paiement
from messagerie.models import Message

from .test_carte import BaseCarte
from .test_isolation import HOTE_A, MDP


class BaseLotC(BaseCarte):
    def setUp(self):
        super().setUp()
        r = self.secret.post(f"/api/eleves/{self.eleve.pk}/responsables", {
            "lien": "mere", "nom": "Sow", "prenom": "Awa", "telephone": "77 123 45 67",
            "acces": {"email": "maman@a.sn", "mot_de_passe": MDP}}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.maman = self.auth(HOTE_A, "maman@a.sn")
        self.base = f"/api/famille/enfants/{self.eleve.pk}"

    def echeances(self):
        return self.dir.get(f"/api/inscriptions/{self.insc}/situation").json()["echeances"]


class PaiementEcheanceMobileTests(BaseLotC):
    def test_indisponible_sans_wave_ni_simulation(self):
        e = self.echeances()[0]
        r = self.maman.post(f"{self.base}/echeances/{e['id']}/payer-mobile", {"operateur": "wave"}, format="json")
        self.assertEqual(r.status_code, 503)
        self.assertEqual(self.maman.get(f"{self.base}/scolarite").json()["operateurs"], [])

    @override_settings(PAIEMENT_MOBILE_SIMULATION=True)
    def test_paiement_simule_emet_le_recu_une_seule_fois(self):
        e = self.echeances()[0]
        self.assertEqual(len(self.maman.get(f"{self.base}/scolarite").json()["operateurs"]), 3)
        r = self.maman.post(f"{self.base}/echeances/{e['id']}/payer-mobile", {"operateur": "orange_money"}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()["montant"], 25_000)
        ref = r.json()["reference"]
        op = self.client_pour(HOTE_A)
        self.assertIn("Inscription", op.get(f"/api/paiements-mobiles/simulateur/{ref}").json()["objet"])
        with self.captureOnCommitCallbacks(execute=True):
            op.post(f"/api/paiements-mobiles/simulateur/{ref}", {"succes": True}, format="json")
            op.post(f"/api/paiements-mobiles/simulateur/{ref}", {"succes": True}, format="json")  # rejouée
        self.assertEqual(self.echeances()[0]["reste"], 0)
        with schema_context(self.ecole_a.schema_name):
            p = Paiement.objects.get()
            self.assertEqual((p.moyen, p.montant), ("orange_money", 25_000))
            self.assertEqual(Message.objects.filter(type="recu").count(), 1)  # reçu envoyé au parent
            self.assertIn(p.numero_recu, Message.objects.get(type="recu").texte)

    @override_settings(PAIEMENT_MOBILE_SIMULATION=True)
    def test_echeance_reglee_entre_temps_va_au_porte_monnaie(self):
        e = self.echeances()[0]
        ref = self.maman.post(f"{self.base}/echeances/{e['id']}/payer-mobile", {"operateur": "wave"}, format="json").json()["reference"]
        self.payer(self.caisse, self.insc, 25_000)  # réglée au guichet pendant ce temps
        self.client_pour(HOTE_A).post(f"/api/paiements-mobiles/simulateur/{ref}", {"succes": True}, format="json")
        self.assertEqual(self.solde(), 25_000)  # rien n'est perdu


class WaveTests(BaseLotC):
    SECRET = "wave_sn_WHS_test"

    def setUp(self):
        super().setUp()
        r = self.dir.patch("/api/paiements-mobiles/reglages", {"wave_cle_api": "wave_sn_prod_test", "wave_secret_webhook": self.SECRET,
                                                               "wave_actif": True}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertTrue(r.json()["wave"]["actif"])
        self.assertNotIn("wave_sn_prod_test", json.dumps(r.json()))  # la clé n'est jamais renvoyée
        self.assertEqual(self.caisse.get("/api/paiements-mobiles/reglages").status_code, 403)

    def signer(self, corps, t=None, secret=None):
        t = str(int(t or time.time()))
        s = hmac.new((secret or self.SECRET).encode(), t.encode() + corps, hashlib.sha256).hexdigest()
        return f"t={t},v1={s}"

    def notifier(self, corps, signature):
        return self.client_pour(HOTE_A).post("/api/paiements-mobiles/webhook/wave", data=corps, content_type="application/json",
                                             HTTP_WAVE_SIGNATURE=signature)

    def test_parcours_wave_signe(self):
        e = self.echeances()[0]
        with mock.patch.object(paiement_mobile.Wave, "creer_session", return_value=("cos-1", "https://pay.wave.com/c/cos-1")):
            r = self.maman.post(f"{self.base}/echeances/{e['id']}/payer-mobile", {"operateur": "wave"}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()["url"], "https://pay.wave.com/c/cos-1")
        ref = r.json()["reference"]
        corps = json.dumps({"type": "checkout.session.completed", "data": {
            "id": "cos-1", "client_reference": ref, "payment_status": "succeeded", "transaction_id": "T_ABC"}}).encode()

        self.assertEqual(self.notifier(corps, "t=1,v1=00").status_code, 401)                       # fausse signature
        self.assertEqual(self.notifier(corps, self.signer(corps, secret="autre")).status_code, 401)  # mauvais secret
        self.assertEqual(self.notifier(corps, self.signer(corps, t=time.time() - 3600)).status_code, 401)  # rejeu ancien
        self.assertEqual(self.echeances()[0]["reste"], 25_000)

        self.assertEqual(self.notifier(corps, self.signer(corps)).status_code, 200)
        self.assertEqual(self.notifier(corps, self.signer(corps)).status_code, 200)  # Wave renvoie : idempotent
        self.assertEqual(self.echeances()[0]["reste"], 0)
        with schema_context(self.ecole_a.schema_name):
            self.assertEqual(Paiement.objects.get().reference, "T_ABC")

    def test_orange_money_non_disponible_sans_simulation(self):
        e = self.echeances()[0]
        r = self.maman.post(f"{self.base}/echeances/{e['id']}/payer-mobile", {"operateur": "orange_money"}, format="json")
        self.assertEqual(r.status_code, 503)


class RapprochementTests(BaseLotC):
    def releve(self, lignes):
        texte = "Date;Montant;Numéro client;ID transaction\n" + "\n".join(";".join(map(str, l)) for l in lignes)
        return SimpleUploadedFile("releve.csv", texte.encode("utf-8"))

    def test_rapprochement_puis_encaissement_sans_doublon(self):
        releve = [["2026-12-01", "25 000", "+221771234567", "T1"],   # la maman → Fatou
                  ["2026-12-01", "5000", "770000000", "T2"],          # inconnu
                  ["2026-12-02", "-1000", "771234567", "T3"],         # débit : ignoré
                  ["2026-12-02", "999999", "771234567", "T4"]]        # plus que le reste dû
        a = self.caisse.post("/api/rapprochement", {"fichier": self.releve(releve)}, format="multipart").json()
        self.assertEqual([l["statut"] for l in a["lignes"]], ["propose", "inconnu", "trop"])
        self.assertEqual(a["lignes"][0]["inscription"], self.insc)
        self.assertEqual(a["a_encaisser"], 25_000)

        valides = [l for l in a["lignes"] if l["statut"] == "propose"]
        r = self.caisse.post("/api/rapprochement", {"moyen": "wave", "lignes": valides}, format="json").json()
        self.assertEqual(len(r["encaisses"]), 1)
        # Le même relevé renvoyé : la transaction T1 est reconnue
        a = self.caisse.post("/api/rapprochement", {"fichier": self.releve(releve)}, format="multipart").json()
        self.assertEqual(a["lignes"][0]["statut"], "deja")
        r = self.caisse.post("/api/rapprochement", {"moyen": "wave", "lignes": valides}, format="json").json()
        self.assertEqual((len(r["encaisses"]), r["ignores"]), (0, 1))
        self.assertEqual(self.client_pour(HOTE_A).post("/api/rapprochement", {}, format="json").status_code, 401)


class EcheancierTests(BaseLotC):
    def test_reetaler_conserve_la_somme_due(self):
        self.payer(self.caisse, self.insc, 30_000)  # inscription + 5 000 sur la 1re mensualité
        avant = self.dir.get(f"/api/inscriptions/{self.insc}/situation").json()
        premiere = timezone.localdate() + timedelta(days=10)
        corps = {"nombre": 4, "premiere_date": str(premiere), "intervalle_mois": 2}
        apercu = self.dir.post(f"/api/inscriptions/{self.insc}/echeancier", {**corps, "apercu": True}, format="json").json()
        self.assertEqual(sum(p["montant"] for p in apercu["plan"]), avant["reste"])
        self.assertEqual(self.caisse.post(f"/api/inscriptions/{self.insc}/echeancier", corps, format="json").status_code, 403)

        r = self.dir.post(f"/api/inscriptions/{self.insc}/echeancier", corps, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        apres = self.dir.get(f"/api/inscriptions/{self.insc}/situation").json()
        self.assertEqual((apres["reste"], apres["paye"]), (avant["reste"], avant["paye"]))
        nouvelles = [e for e in apres["echeances"] if e["libelle"].startswith("Échéancier")]
        self.assertEqual(len(nouvelles), 4)
        mois = [date.fromisoformat(e["date_limite"]) for e in nouvelles]
        self.assertEqual([(d.year * 12 + d.month) - (mois[0].year * 12 + mois[0].month) for d in mois], [0, 2, 4, 6])
        self.assertEqual(apres["en_retard"], 0)  # plus rien d'échu


class MessagesTests(BaseLotC):
    def test_absence_et_relance_dans_la_boite_d_envoi(self):
        with schema_context(self.ecole_a.schema_name):
            from pedagogie.models import Absence
            from scolarite.models import Inscription
            from messagerie import services
            from comptes.models import Utilisateur
            a = Absence.objects.create(inscription=Inscription.objects.get(pk=self.insc), date=timezone.localdate(), type="absence",
                                       saisie_par=Utilisateur.objects.get(email="dir@a.sn"))
            services.apres_absence(a)
            services.apres_absence(a)  # même absence : un seul message
        r = self.dir.post("/api/messages/relances", {"inscriptions": [self.insc]}, format="json").json()
        self.assertEqual(r["messages"], 1)
        self.assertEqual(r["mode"], "boite_envoi")  # aucun fournisseur : à envoyer depuis la boîte d'envoi
        boite = self.dir.get("/api/messages").json()["results"]
        self.assertEqual(sorted(m["type"] for m in boite), ["absence", "relance"])
        m = next(m for m in boite if m["type"] == "absence")
        self.assertEqual(m["statut"], "simule")
        self.assertTrue(m["lien_whatsapp"].startswith("https://wa.me/221771234567?text="))
        self.assertIn("absente", m["texte"])
        r = self.dir.post(f"/api/messages/{m['id']}/action", {"action": "marquer_envoye"}, format="json")
        self.assertEqual(r.json()["statut"], "envoye")
        self.assertEqual(self.auth(HOTE_A, "prof@a.sn").get("/api/messages").status_code, 403)

    def test_reglages_coupent_les_envois(self):
        self.dir.patch("/api/messages/reglages", {"envoi_recu": False}, format="json")
        with self.captureOnCommitCallbacks(execute=True):
            self.payer(self.caisse, self.insc, 10_000)
        with schema_context(self.ecole_a.schema_name):
            self.assertFalse(Message.objects.exists())

    @mock.patch.dict("os.environ", {"WHATSAPP_TOKEN": "t", "WHATSAPP_PHONE_ID": "1"})
    def test_envoi_whatsapp_et_echec_sans_bloquer_le_paiement(self):
        from messagerie import fournisseurs
        with mock.patch.object(fournisseurs.WhatsAppCloud, "envoyer", side_effect=fournisseurs.Echec("quota")), \
                self.captureOnCommitCallbacks(execute=True):
            r = self.payer(self.caisse, self.insc, 10_000)
        self.assertEqual(r.status_code, 201)  # le paiement passe même si WhatsApp échoue
        with schema_context(self.ecole_a.schema_name):
            m = Message.objects.get()
            self.assertEqual((m.statut, m.erreur), ("echec", "quota"))
        with mock.patch.object(fournisseurs.WhatsAppCloud, "envoyer", return_value="wamid.1"):
            r = self.dir.post(f"/api/messages/{m.pk}/action", {"action": "renvoyer"}, format="json").json()
        self.assertEqual(r["statut"], "envoye")
