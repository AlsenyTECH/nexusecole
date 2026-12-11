"""
Export des données de l'école (droit d'accès, réversibilité, sauvegarde – loi 2008-12 / CDP).

Une archive ZIP de fichiers CSV (séparateur « ; », UTF-8 avec BOM pour Excel). L'école reste propriétaire
de ses données et peut les récupérer à tout moment, sans passer par NexusEcole.
"""
import csv
import io
import zipfile

from django.http import HttpResponse
from django.utils import timezone
from rest_framework.views import APIView

from comptes.permissions import AbonnementValide, permission
from comptes.securite import journaliser


def _csv(lignes, entetes):
    tampon = io.StringIO()
    tampon.write("﻿")
    w = csv.writer(tampon, delimiter=";")
    w.writerow(entetes)
    for l in lignes:
        w.writerow(["" if v is None else v for v in l])
    return tampon.getvalue()


def tables():
    """Fichiers de l'export : nom → (entêtes, lignes)."""
    from finances.models import Echeance, Paiement
    from pedagogie.models import Absence, Note

    from .models import Eleve, Inscription, LienResponsable

    yield "eleves.csv", ["matricule", "ien", "prenom", "nom", "sexe", "date_naissance", "lieu_naissance", "nationalite",
                         "adresse", "classe", "actif"], (
        (e.matricule, e.ien, e.prenom, e.nom, e.sexe, e.date_naissance, e.lieu_naissance, e.nationalite, e.adresse,
         e.classe.nom if e.classe_id else "", "oui" if e.actif else "non")
        for e in Eleve.objects.select_related("classe"))
    yield "parents.csv", ["matricule_eleve", "lien", "prenom", "nom", "telephone", "email", "profession"], (
        (l.eleve.matricule, l.get_lien_display(), l.responsable.prenom, l.responsable.nom, l.responsable.telephone,
         l.responsable.email, l.responsable.profession)
        for l in LienResponsable.objects.select_related("eleve", "responsable"))
    yield "inscriptions.csv", ["annee", "matricule", "classe", "date", "statut", "reduction_pct", "motif_reduction"], (
        (str(i.annee), i.eleve.matricule, i.classe.nom, i.date_inscription, i.get_statut_display(), i.reduction_pct,
         i.motif_reduction) for i in Inscription.objects.select_related("annee", "eleve", "classe"))
    yield "echeances.csv", ["matricule", "frais", "date_limite", "montant"], (
        (e.inscription.eleve.matricule, e.libelle, e.date_limite, e.montant)
        for e in Echeance.objects.select_related("inscription__eleve"))
    yield "paiements.csv", ["numero_recu", "matricule", "date", "montant", "moyen", "reference", "annule", "motif_annulation"], (
        (p.numero_recu, p.inscription.eleve.matricule, timezone.localtime(p.encaisse_le).strftime("%Y-%m-%d %H:%M"),
         p.montant, p.get_moyen_display(), p.reference, "oui" if p.annule else "non", p.motif_annulation)
        for p in Paiement.objects.select_related("inscription__eleve"))
    yield "notes.csv", ["matricule", "classe", "matiere", "evaluation", "type", "periode", "sur", "valeur", "absent"], (
        (n.inscription.eleve.matricule, n.inscription.classe.nom, n.evaluation.cours.matiere.nom, n.evaluation.titre,
         n.evaluation.get_type_display(), n.evaluation.periode.nom, n.evaluation.sur, n.valeur, "oui" if n.absent else "non")
        for n in Note.objects.select_related("inscription__eleve", "inscription__classe", "evaluation__cours__matiere",
                                             "evaluation__periode"))
    yield "absences.csv", ["matricule", "date", "type", "creneau", "justifiee", "motif"], (
        (a.inscription.eleve.matricule, a.date, a.get_type_display(), a.get_creneau_display(),
         "oui" if a.justifiee else "non", a.motif)
        for a in Absence.objects.select_related("inscription__eleve"))


class ExportDonneesView(APIView):
    permission_classes = [AbonnementValide, permission("donnees.exporter", "donnees.exporter")]

    def get(self, request):
        archive = io.BytesIO()
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
            for nom, entetes, lignes in tables():
                z.writestr(nom, _csv(lignes, entetes))
            z.writestr("LISEZMOI.txt", f"Export NexusEcole – {request.tenant.nom} – {timezone.localtime():%d/%m/%Y %H:%M}\n"
                                       "Fichiers CSV séparés par « ; », encodés en UTF-8 (ouvrables dans Excel).\n")
        journaliser(request, "donnees.export_complet")
        r = HttpResponse(archive.getvalue(), content_type="application/zip")
        r["Content-Disposition"] = f'attachment; filename="nexusecole-{request.tenant.schema_name}-{timezone.localdate()}.zip"'
        return r
