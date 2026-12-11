"""Lot E : appréciations (règles et IA pseudonymisée), décrochage, trésorerie, notes par photo, assistant, quotas."""
import json
from types import SimpleNamespace
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django_tenants.utils import schema_context

from ia import claude
from ia.models import ReglagesIA, UsageIA

from .test_isolation import HOTE_A
from .test_pedagogie import BasePedagogie


def reponse(donnees, stop="end_turn"):
    return SimpleNamespace(stop_reason=stop, content=[SimpleNamespace(type="thinking", thinking=""),
                                                      SimpleNamespace(type="text", text=json.dumps(donnees))],
                           usage=SimpleNamespace(input_tokens=1200, output_tokens=300))


class FauxClient:
    def __init__(self, donnees, stop="end_turn"):
        self.appels = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))
        self.donnees, self.stop = donnees, stop

    def _create(self, **kw):
        self.appels.append(kw)
        return reponse(self.donnees(kw) if callable(self.donnees) else self.donnees, self.stop)


class BaseIA(BasePedagogie):
    def setUp(self):
        super().setUp()
        ev = self.evaluation(self.prof_c, self.maths)
        self.noter(self.prof_c, ev, {self.i1: {"valeur": 17}, self.i2: {"valeur": 7}, self.i3: {"valeur": 11}})
        self.ev = ev
        self.lieu = {"classe": self.sixieme.pk, "periode": self.t1.pk}


class AppreciationsTests(BaseIA):
    def test_par_regles_puis_relecture_puis_bulletin(self):
        r = self.dir.post("/api/ia/appreciations", {**self.lieu, "ia": False}, format="json")
        self.assertEqual(r.json()["proposees"], 3)
        eleves = self.dir.get("/api/ia/appreciations", self.lieu).json()["eleves"]
        par_id = {e["inscription"]: e for e in eleves}
        self.assertIn("Excellent", par_id[self.i1]["texte"])
        self.assertIn("insuffisants", par_id[self.i2]["texte"])
        # Relecture : l'appréciation saisie n'est plus écrasée par une nouvelle proposition
        self.dir.put("/api/ia/appreciations", {"inscription": self.i2, "periode": self.t1.pk, "texte": "Doit se reprendre."}, format="json")
        self.dir.post("/api/ia/appreciations", {**self.lieu, "ia": False}, format="json")
        self.assertEqual(self.dir.get("/api/ia/appreciations", self.lieu).json()["eleves"][2]["texte"], "Doit se reprendre.")
        self.assertEqual(self.caisse.post("/api/ia/appreciations", self.lieu, format="json").status_code, 403)
        # Reprise dans le bulletin signé, puis verrouillage
        self.dir.post("/api/conseils", self.lieu, format="json")
        b = self.dir.get(f"/api/bulletins?inscription={self.i2}").json()["results"][0]
        self.assertEqual(b["contenu"]["appreciation"], "Doit se reprendre.")
        self.assertEqual(self.dir.put("/api/ia/appreciations", {"inscription": self.i2, "periode": self.t1.pk, "texte": "x"},
                                      format="json").status_code, 400)

    def test_ia_indisponible_sans_cle(self):
        r = self.dir.post("/api/ia/appreciations", {**self.lieu, "ia": True}, format="json")
        self.assertEqual(r.status_code, 503)
        self.assertFalse(self.dir.get("/api/ia/etat").json()["configuree"])

    @mock.patch.dict("os.environ", {"ANTHROPIC_API_KEY": "cle-de-test"})
    def test_ia_pseudonymisee_et_quota(self):
        faux = FauxClient(lambda kw: {"appreciations": [{"cle": k, "texte": f"Texte IA {k}."}
                                                         for k in json.loads(kw["messages"][0]["content"])["eleves"]]})
        with mock.patch.object(claude, "_client", return_value=faux):
            r = self.dir.post("/api/ia/appreciations", {**self.lieu, "ia": True}, format="json")
        self.assertEqual((r.status_code, r.json()["source"]), (200, "ia"), r.content)
        envoye = faux.appels[0]["messages"][0]["content"]
        for nom in ("Fatou", "Sow", "Modou", "Fall", "Awa", "A-100"):
            self.assertNotIn(nom, envoye)  # aucun nom ni matricule ne quitte le serveur
        self.assertEqual(faux.appels[0]["model"], "claude-opus-5-5")
        self.assertEqual(faux.appels[0]["fallbacks"], "default")
        textes = {e["texte"] for e in self.dir.get("/api/ia/appreciations", self.lieu).json()["eleves"]}
        self.assertEqual(textes, {"Texte IA E1.", "Texte IA E2.", "Texte IA E3."})
        with schema_context(self.ecole_a.schema_name):
            self.assertEqual(UsageIA.objects.get().entree, 1200)
            ReglagesIA.objects.update(quota_mensuel=1000)  # quota dépassé
        with mock.patch.object(claude, "_client", return_value=faux):
            r = self.dir.post("/api/ia/appreciations", {**self.lieu, "ia": True}, format="json")
        self.assertEqual(r.status_code, 503)
        self.assertIn("Quota", r.json()["detail"])
        # L'école coupe l'IA
        self.dir.patch("/api/ia/etat", {"active": False}, format="json")
        self.assertFalse(self.dir.get("/api/ia/etat").json()["disponible"])


class AnalysesTests(BaseIA):
    def test_decrochage_et_tresorerie(self):
        from datetime import timedelta
        from django.utils import timezone
        with schema_context(self.ecole_a.schema_name):
            from comptes.models import Utilisateur
            from pedagogie.models import Absence
            from scolarite.models import Inscription
            d = Utilisateur.objects.get(email="dir@a.sn")
            insc = Inscription.objects.get(pk=self.i2)
            for i in range(3):
                Absence.objects.create(inscription=insc, date=timezone.localdate() - timedelta(days=i + 1), saisie_par=d)
        alertes = self.dir.get("/api/ia/decrochage").json()
        self.assertEqual([a["inscription"] for a in alertes], [self.i2])
        self.assertTrue(any("absences" in r for r in alertes[0]["raisons"]))
        self.assertEqual(self.auth(HOTE_A, "prof2@a.sn").get("/api/ia/decrochage").status_code, 200)
        t = self.caisse.get("/api/ia/tresorerie").json()
        self.assertEqual(len(t["prevision"]), 6)
        self.assertGreater(t["retard"], 0)
        self.assertEqual(self.prof_c.get("/api/ia/tresorerie").status_code, 403)


@mock.patch.dict("os.environ", {"ANTHROPIC_API_KEY": "cle-de-test"})
class PhotoEtAssistantTests(BaseIA):
    def test_notes_par_photo_rapprochees_localement(self):
        lu = {"sur": 20, "lignes": [{"nom": "SOW Fatou", "note": 14.5, "absent": False, "lisible": True},
                                    {"nom": "M. Fal", "note": None, "absent": True, "lisible": True},
                                    {"nom": "Inconnu Total", "note": 25, "absent": False, "lisible": True}]}
        faux = FauxClient(lu)
        photo = SimpleUploadedFile("liste.jpg", b"\xff\xd8\xff fausse image", content_type="image/jpeg")
        with mock.patch.object(claude, "_client", return_value=faux):
            r = self.prof_c.post("/api/ia/notes-photo", {"photo": photo, "evaluation": self.ev}, format="multipart")
        self.assertEqual(r.status_code, 200, r.content)
        l = r.json()["lignes"]
        self.assertEqual((l[0]["inscription"], l[0]["note"]), (self.i1, 14.5))
        self.assertEqual(l[1]["inscription"], self.i2)
        self.assertIsNone(l[2]["inscription"])
        self.assertFalse(l[2]["lisible"])  # 25/20 : à vérifier
        self.assertEqual(faux.appels[0]["messages"][0]["content"][0]["type"], "image")
        photo.seek(0)
        self.assertEqual(self.prof2_c.post("/api/ia/notes-photo", {"photo": photo, "evaluation": self.ev},
                                           format="multipart").status_code, 403)  # pas son cours

    def test_assistant_sans_donnees_nominatives(self):
        faux = FauxClient({"reponse": "La 6e A a 3 élèves.", "actions": ["Relancer les impayés"]})
        with mock.patch.object(claude, "_client", return_value=faux):
            r = self.dir.post("/api/ia/assistant", {"question": "Comment va la 6e A ?"}, format="json")
        self.assertEqual(r.json()["actions"], ["Relancer les impayés"])
        envoye = faux.appels[0]["messages"][0]["content"]
        self.assertIn("6e A", envoye)
        for nom in ("Fatou", "Sow", "Modou", "Awa"):
            self.assertNotIn(nom, envoye)
        self.assertEqual(self.prof_c.post("/api/ia/assistant", {"question": "x"}, format="json").status_code, 403)

    def test_refus_du_modele(self):
        with mock.patch.object(claude, "_client", return_value=FauxClient({}, stop="refusal")):
            r = self.dir.post("/api/ia/assistant", {"question": "Bilan de la semaine ?"}, format="json")
        self.assertEqual(r.status_code, 503)
