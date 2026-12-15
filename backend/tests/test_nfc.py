"""Lot M : cartes à puce sans contact (NFC), en plus des cartes à QR code."""
from .test_carte import BaseCarte


class NfcTests(BaseCarte):
    def controle(self, texte):
        return self.surv.post("/api/controle", {"qr": texte}, format="json").json()

    def test_association_et_lecture_de_la_puce(self):
        c = self.carte()
        self.assertFalse(c["nfc"])
        # Seul qui gère les cartes associe une puce
        self.assertEqual(self.surv.put(f"/api/eleves/{self.eleve.pk}/carte", {"uid": "04:a2:3b:1c"}, format="json").status_code, 403)
        self.assertEqual(self.dir.put(f"/api/eleves/{self.eleve.pk}/carte", {"uid": "zz"}, format="json").status_code, 400)
        r = self.dir.put(f"/api/eleves/{self.eleve.pk}/carte", {"uid": "04:a2:3b:1c"}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertTrue(r.json()["nfc"])
        # Lecture par le téléphone (série seule), par le jeton écrit sur la puce, par un lecteur USB (hexadécimal ou décimal)
        for texte in ("NFC:04:A2:3B:1C", f"{c['qr']}|NFC:04a23b1c", "04A23B1C", str(int("04A23B1C", 16)), str(int("1C3BA204", 16))):
            self.assertTrue(self.controle(texte)["autorise"], texte)
        # Le QR imprimé et le numéro tapé marchent toujours
        self.assertTrue(self.controle(c["qr"])["autorise"])
        self.assertTrue(self.controle(c["numero"])["autorise"])
        # Jeton recopié sur une autre puce : refusé
        r = self.controle(f"{c['qr']}|NFC:AABBCCDD")
        self.assertFalse(r["autorise"])
        self.assertIn("copie", " ".join(r["motifs"]))
        self.assertFalse(self.controle("NFC:AABBCCDD")["autorise"])
        # Une puce ne sert qu'à un élève
        r = self.dir.put(f"/api/eleves/{self.eleve2.pk}/carte", {"uid": "04A23B1C"}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("Fatou", r.json()["detail"])

    def test_carte_perdue_la_puce_ne_passe_plus(self):
        self.dir.put(f"/api/eleves/{self.eleve.pk}/carte", {"uid": "04A23B1C"}, format="json")
        self.assertTrue(self.controle("NFC:04A23B1C")["autorise"])
        self.dir.post(f"/api/eleves/{self.eleve.pk}/carte", {"motif": "Carte perdue"}, format="json")
        self.assertFalse(self.controle("NFC:04A23B1C")["autorise"])
        self.assertFalse(self.carte()["nfc"])
        # La nouvelle carte reçoit une nouvelle puce ; l'ancienne peut être dissociée puis réutilisée
        self.assertEqual(self.dir.put(f"/api/eleves/{self.eleve.pk}/carte", {"uid": "0499887766554A"}, format="json").status_code, 200)
        self.assertTrue(self.controle("NFC:0499887766554a")["autorise"])
        self.assertFalse(self.dir.put(f"/api/eleves/{self.eleve.pk}/carte", {"uid": None}, format="json").json()["nfc"])
        self.assertFalse(self.controle("NFC:0499887766554A")["autorise"])

    def test_l_ecole_choisit_son_type_de_carte(self):
        self.assertEqual(self.dir.get("/api/cartes/parametres").json()["technologie"], "qr")
        self.assertEqual(self.dir.patch("/api/cartes/parametres", {"technologie": "mixte"}, format="json").json()["technologie"], "mixte")
        self.assertEqual(self.dir.patch("/api/cartes/parametres", {"technologie": "rfid"}, format="json").status_code, 400)
