from django.db import connection
from django_tenants.utils import schema_context

from clients.models import Ecole
from comptes.models import Role, Utilisateur

from .test_isolation import HOTE_A, HOTE_B, MDP, BaseMultiEcole


class GroupeTests(BaseMultiEcole):
    """La vue de groupe ne montre que les écoles que la même personne dirige."""

    def grouper(self, *ecoles, nom="Groupe Excellence"):
        connection.set_schema_to_public()
        Ecole.objects.filter(pk__in=[e.pk for e in ecoles]).update(groupe=nom)

    def tearDown(self):
        connection.set_schema_to_public()
        Ecole.objects.update(groupe="")
        with schema_context(self.ecole_b.schema_name):
            Utilisateur.objects.filter(email="dir@a.sn").delete()

    def groupe(self, hote=HOTE_A, email="dir@a.sn"):
        r = self.get(hote, "/api/groupe", self.jeton(hote, email)["access"])
        self.assertEqual(r.status_code, 200, r.content)
        return r.json()

    def test_sans_groupe_rien_a_montrer(self):
        self.assertEqual(self.groupe()["ecoles"], [])

    def test_autre_direction_donc_ecole_masquee(self):
        self.grouper(self.ecole_a, self.ecole_b)
        d = self.groupe()
        self.assertEqual([e["nom"] for e in d["ecoles"]], ["Lycée A"])
        self.assertEqual(d["autres"], 1)

    def test_meme_direction_donc_vue_consolidee(self):
        self.grouper(self.ecole_a, self.ecole_b)
        with schema_context(self.ecole_b.schema_name):
            Utilisateur.objects.create_user("dir@a.sn", MDP, role=Role.DIRECTEUR)
        d = self.groupe()
        self.assertEqual({e["nom"] for e in d["ecoles"]}, {"Lycée A", "École B"})
        self.assertEqual(d["autres"], 0)
        self.assertTrue(next(e for e in d["ecoles"] if e["nom"] == "Lycée A")["ici"])
        self.assertIn("eleves", d["total"])
        # un compte de direction désactivé ne suffit plus
        with schema_context(self.ecole_b.schema_name):
            Utilisateur.objects.filter(email="dir@a.sn").update(is_active=False)
        self.assertEqual(len(self.groupe()["ecoles"]), 1)

    def test_ecole_hors_groupe_jamais_visible(self):
        self.grouper(self.ecole_a)
        with schema_context(self.ecole_b.schema_name):
            Utilisateur.objects.create_user("dir@a.sn", MDP, role=Role.DIRECTEUR)
        self.assertEqual([e["nom"] for e in self.groupe()["ecoles"]], ["Lycée A"])
