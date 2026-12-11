"""Lot F : exports pour le ministère (effectifs, fiches élèves, résultats)."""
from .test_ia import BaseIA


class ExportMinistereTests(BaseIA):
    def lire(self, **params):
        r = self.dir.get("/api/exports/ministere", params)
        self.assertEqual(r.status_code, 200, getattr(r, "content", b"")[:300])
        texte = r.content.decode("utf-8")
        self.assertTrue(texte.startswith("﻿"))  # BOM : Excel l'ouvre en UTF-8
        return [l.split(";") for l in texte.lstrip("﻿").strip().splitlines()]

    def test_apercu_et_fichiers(self):
        a = self.dir.get("/api/exports/ministere").json()
        self.assertEqual(a["effectif"], 3)
        self.assertEqual(len(a["sans_ien"]), 3)  # aucun IEN saisi dans le jeu de test

        eff = self.lire(type="effectifs")
        self.assertEqual(eff[0], ["niveau", "classe", "garcons", "filles", "total", "redoublants"])
        self.assertEqual(eff[-1][0], "TOTAL")
        self.assertEqual(eff[-1][4], "3")

        el = self.lire(type="eleves")
        self.assertEqual(el[0][0], "ien")
        self.assertEqual(len(el), 4)

        res = self.lire(type="resultats", periode=self.t1.pk)
        self.assertIn("moyenne", res[0])
        self.assertTrue(any(c.startswith("moy_") for c in res[0]))
        moyennes = sorted(l[res[0].index("moyenne")] for l in res[1:])
        self.assertIn("17", moyennes[1] + moyennes[0] + moyennes[2])  # décimales à la française, pas de point

    def test_droits(self):
        self.assertEqual(self.caisse.get("/api/exports/ministere", {"type": "resultats", "periode": self.t1.pk}).status_code, 403)
        self.assertEqual(self.dir.get("/api/exports/ministere", {"type": "inconnu"}).status_code, 400)

    def test_caisse_sans_acces(self):
        self.assertEqual(self.caisse.get("/api/exports/ministere", {"type": "eleves"}).status_code, 403)
