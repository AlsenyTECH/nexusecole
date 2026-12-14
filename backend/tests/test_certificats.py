"""Lot H3 : certificats de scolarité, radiation et exeat signés, vérifiables par QR."""
from django_tenants.utils import schema_context

from scolarite.models import Certificat

from .test_finances import BaseFinances


class CertificatsTests(BaseFinances):
    def test_emission_verification_et_annulation(self):
        # Pas inscrit : pas de certificat de scolarité
        url = f"/api/eleves/{self.eleve.pk}/certificats"
        self.assertEqual(self.dir.post(url, {"type": "scolarite"}, format="json").status_code, 400)
        self.inscrire()
        r = self.dir.post(url, {"type": "scolarite"}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        c = r.json()
        self.assertTrue(c["numero"].startswith("CS-"))
        self.assertEqual(c["contenu"]["classe"], "6e A")
        # Vérification publique, sans connexion
        v = self.client_pour("lycee-a.localhost").get(f"/api/verifier-certificat/{c['code']}")
        self.assertEqual(v.status_code, 200, v.content)
        self.assertEqual((v.json()["authentique"], v.json()["en_vigueur"]), (True, True))
        self.assertEqual(self.client_pour("lycee-a.localhost").get("/api/verifier-certificat/inexistant").status_code, 404)
        # Falsification en base : la signature ne correspond plus
        with schema_context(self.ecole_a.schema_name):
            cert = Certificat.objects.get(pk=c["id"])
            cert.contenu["eleve"] = "Quelqu'un d'autre"
            cert.save()
        self.assertFalse(self.client_pour("lycee-a.localhost").get(f"/api/verifier-certificat/{c['code']}").json()["authentique"])
        # Exeat : motif obligatoire ; annulation visible à la vérification
        self.assertEqual(self.dir.post(url, {"type": "exeat"}, format="json").status_code, 400)
        e = self.dir.post(url, {"type": "exeat", "motif": "Déménagement à Thiès", "destination": "Lycée Malick Sy"},
                          format="json").json()
        self.assertEqual(self.dir.post(f"/api/certificats/{e['id']}/annuler", {"motif": "Erreur"}, format="json").status_code, 200)
        v = self.client_pour("lycee-a.localhost").get(f"/api/verifier-certificat/{e['code']}").json()
        self.assertEqual((v["authentique"], v["en_vigueur"]), (True, False))
        self.assertEqual(len(self.dir.get(url).json()), 2)
        # Un enseignant ne peut pas en émettre
        prof = self.auth("lycee-a.localhost", "prof@a.sn")
        self.assertEqual(prof.post(url, {"type": "scolarite"}, format="json").status_code, 403)
