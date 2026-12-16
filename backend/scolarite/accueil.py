"""
Accueil : « le travail du moment » de la personne connectée, en une seule requête.

Chaque bloc n'est calculé et renvoyé qu'à qui a le droit correspondant : un bloc absent de la réponse
signifie « pas le droit » (ou module non activé). L'interface s'en sert pour composer l'écran d'accueil
de chaque rôle (direction, économat, enseignant, vie scolaire) ; elle ne décide de rien elle-même.
"""
from datetime import timedelta

from django.db.models import Count, Sum
from django.db.models.functions import TruncDate
from django.utils import timezone
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from clients.models import Module
from comptes.permissions import AbonnementValide

from .models import AnneeScolaire, Classe, Eleve, Inscription
from .perimetre import filtrer

MAX_PIECES = 6


def _nom(u):
    return u.nom_complet if u else ""


class AccueilView(APIView):
    permission_classes = [IsAuthenticated, AbonnementValide]

    def get(self, request):
        u, ecole = request.user, request.tenant
        self.jour = timezone.localdate()
        annee = AnneeScolaire.objects.filter(active=True).first()
        inscriptions = Inscription.objects.filter(annee=annee, statut=Inscription.Statut.ACTIVE) if annee else Inscription.objects.none()
        visibles = filtrer(inscriptions, u)
        classes = filtrer(Classe.objects.filter(annee=annee), u, "id") if annee else Classe.objects.none()
        data = {
            "jour": self.jour, "annee": annee.libelle if annee else None,
            "eleves_inscrits": visibles.count(), "classes": classes.count(),
            "filles": visibles.filter(eleve__sexe=Eleve.Sexe.F).count(),
        }

        if parapheur := self._parapheur(u, ecole):
            data["parapheur"] = parapheur
        if annee and ecole.a_module(Module.ABSENCES) and (u.a_permission("absences.saisir") or u.a_permission("pilotage.voir")):
            data["presence"] = self._presence(classes)
            if u.a_permission("absences.saisir"):
                data["sans_justificatif"] = self._sans_justificatif(classes)
        if ecole.a_module(Module.FRAIS):
            if u.a_permission("frais.rapports"):
                data["finances"] = self._finances()
            if u.a_permission("frais.encaisser"):
                data["ma_caisse"] = self._ma_caisse(u)
        if annee and ecole.a_module(Module.NOTES):
            if u.a_permission("cahier.viser"):
                data["cahiers"] = self._cahiers(annee)
            if journee := self._ma_journee(u, annee):
                data["ma_journee"] = journee
        if ecole.a_module(Module.CARTE) and u.a_permission("acces.controler"):
            data["portail"] = self._portail()
        return Response(data)

    # ------------------------------------------------------------------ #
    # Parapheur : ce qui attend une décision de cette personne
    # ------------------------------------------------------------------ #
    def _parapheur(self, u, ecole):
        p = {}
        if u.a_permission("depenses.valider"):
            from gestion.models import Depense
            attente = Depense.objects.filter(statut=Depense.Statut.ATTENTE).select_related("fournisseur", "saisie_par") \
                .defer("justificatif").order_by("date", "id")
            p["depenses"] = {"total": attente.count(), "pieces": [
                {"id": d.pk, "libelle": d.libelle, "montant": d.montant, "categorie": d.get_categorie_display(),
                 "fournisseur": d.fournisseur.nom if d.fournisseur_id else "", "saisie_par": _nom(d.saisie_par), "date": d.date,
                 # Quatre yeux : on ne valide pas sa propre dépense
                 "a_moi": d.saisie_par_id == u.pk}
                for d in attente[:MAX_PIECES]]}
        if u.a_permission("admissions.traiter"):
            from admissions.models import Candidature
            nouvelles = Candidature.objects.filter(statut=Candidature.Statut.NOUVELLE).order_by("cree_le")
            p["admissions"] = {"total": nouvelles.count(), "pieces": [
                {"id": c.pk, "eleve": f"{c.prenom} {c.nom}", "niveau": c.niveau, "parent": c.parent_nom, "recue_le": c.cree_le}
                for c in nouvelles[:MAX_PIECES]]}
        if u.a_permission("signalements.traiter"):
            from viescolaire.models import Signalement
            from viescolaire.services import CATEGORIES_SIGNALEMENT
            nouveaux = Signalement.objects.filter(statut=Signalement.Statut.NOUVEAU).order_by("cree_le")
            # Jamais le texte ici : il se lit dans l'écran des signalements, pas sur un accueil qu'on peut voir par-dessus l'épaule
            p["signalements"] = {"total": nouveaux.count(), "pieces": [
                {"id": s.pk, "categorie": CATEGORIES_SIGNALEMENT.get(s.categorie, s.categorie), "recu_le": s.cree_le}
                for s in nouveaux[:MAX_PIECES]]}
        if u.a_permission("frais.annuler") and ecole.a_module(Module.FRAIS):
            from finances.models import Paiement
            demandes = Paiement.objects.filter(annulation_demandee_le__isnull=False, annule=False) \
                .select_related("inscription__eleve", "annulation_demandee_par").order_by("annulation_demandee_le")
            p["annulations"] = {"total": demandes.count(), "pieces": [
                {"id": x.pk, "numero_recu": x.numero_recu, "eleve": str(x.inscription.eleve), "montant": x.montant,
                 "demandee_par": _nom(x.annulation_demandee_par), "motif": x.motif_annulation, "a_moi": x.encaisse_par_id == u.pk}
                for x in demandes[:MAX_PIECES]]}
        if p:
            p["total"] = sum(b["total"] for b in p.values())
        return p

    # ------------------------------------------------------------------ #
    # Vie scolaire
    # ------------------------------------------------------------------ #
    def _presence(self, classes):
        """Appel de la demi-journée en cours, dans les classes que la personne voit."""
        from pedagogie.models import Absence, AppelFait
        creneau = Absence.Creneau.MATIN if timezone.localtime().hour < 13 else Absence.Creneau.APRES_MIDI
        effectifs = dict(Inscription.objects.filter(classe__in=classes, statut=Inscription.Statut.ACTIVE)
                         .values("classe").annotate(n=Count("id")).values_list("classe", "n"))
        faits = set(AppelFait.objects.filter(date=self.jour, creneau=creneau, classe__in=classes).values_list("classe_id", flat=True))
        compte = {}
        for r in Absence.objects.filter(date=self.jour, creneau=creneau, inscription__classe__in=classes) \
                .values("inscription__classe", "type").annotate(n=Count("id")):
            compte[(r["inscription__classe"], r["type"])] = r["n"]
            faits.add(r["inscription__classe"])  # appels saisis avant le suivi « appel fait »
        par_classe = [
            {"id": c.pk, "nom": c.nom, "effectif": effectifs.get(c.pk, 0), "fait": c.pk in faits,
             "absents": compte.get((c.pk, "absence"), 0), "retards": compte.get((c.pk, "retard"), 0)}
            for c in classes.order_by("niveau", "nom") if effectifs.get(c.pk)
        ]
        appeles = sum(c["effectif"] for c in par_classe if c["fait"])
        absents = sum(c["absents"] for c in par_classe)
        return {
            "creneau": creneau, "classes": len(par_classe), "appels_faits": sum(c["fait"] for c in par_classe),
            "inscrits": appeles, "absents": absents, "retards": sum(c["retards"] for c in par_classe),
            # Taux calculé sur les seules classes dont l'appel est fait : une classe sans appel n'est pas « présente »
            "taux": round(1 - absents / appeles, 3) if appeles else None,
            "par_classe": par_classe,
        }

    def _sans_justificatif(self, classes):
        from pedagogie.models import Absence
        qs = Absence.objects.filter(type=Absence.Type.ABSENCE, justifiee=False, date__gte=self.jour - timedelta(days=7),
                                    inscription__classe__in=classes).select_related("inscription__eleve", "inscription__classe")
        return {"total": qs.count(), "absences": [
            {"id": a.pk, "eleve": f"{a.inscription.eleve.prenom} {a.inscription.eleve.nom}", "eleve_id": a.inscription.eleve_id,
             "classe": a.inscription.classe.nom, "date": a.date, "creneau": a.get_creneau_display()}
            for a in qs.order_by("-date", "inscription__classe__nom", "inscription__eleve__nom")[:8]]}

    def _portail(self):
        from carte.models import Passage
        du_jour = Passage.objects.filter(le__date=self.jour)
        return {
            "passages": du_jour.count(), "refuses": du_jour.filter(autorise=False).count(),
            "derniers": [{"eleve": str(x.eleve) if x.eleve_id else "Carte inconnue", "lieu": x.lieu, "autorise": x.autorise, "le": x.le}
                         for x in du_jour.select_related("eleve")[:5]],
        }

    # ------------------------------------------------------------------ #
    # Économat
    # ------------------------------------------------------------------ #
    def _finances(self):
        from finances.models import Echeance, Paiement
        jour = self.jour
        lundi = jour - timedelta(days=jour.weekday())
        valides = Paiement.objects.filter(annule=False)
        par_jour = {r["j"]: r["t"] for r in valides.filter(encaisse_le__date__gte=min(lundi - timedelta(days=35), jour.replace(day=1)))
                    .annotate(j=TruncDate("encaisse_le")).values("j").annotate(t=Sum("montant"))}
        semaines = [{"debut": d, "total": sum(par_jour.get(d + timedelta(days=k), 0) for k in range(7))}
                    for d in (lundi - timedelta(days=7 * i) for i in range(5, -1, -1))]
        restes = list(Echeance.objects.filter(date_limite__lt=jour, inscription__statut=Inscription.Statut.ACTIVE)
                      .avec_soldes().filter(reste__gt=0).values_list("inscription_id", "reste"))
        return {
            "encaisse_jour": par_jour.get(jour, 0),
            "encaisse_semaine": semaines[-1]["total"],
            "encaisse_mois": sum(t for j, t in par_jour.items() if (j.year, j.month) == (jour.year, jour.month)),
            "impayes": sum(r for _, r in restes), "familles_en_retard": len({i for i, _ in restes}),
            "semaines": semaines,
            "derniers_paiements": [
                {"id": x.id, "numero_recu": x.numero_recu, "eleve": str(x.inscription.eleve), "montant": x.montant,
                 "moyen": x.get_moyen_display(), "encaisse_le": x.encaisse_le}
                for x in valides.select_related("inscription__eleve")[:5]],
        }

    def _ma_caisse(self, u):
        """Ce que la personne a elle-même encaissé aujourd'hui (jamais la caisse des collègues)."""
        from finances.models import Paiement
        miens = Paiement.objects.filter(encaisse_par=u, encaisse_le__date=self.jour, annule=False)
        libelles = dict(Paiement.Moyen.choices)
        return {
            "nombre": miens.count(), "total": miens.aggregate(t=Sum("montant"))["t"] or 0,
            "par_moyen": [{"moyen": r["moyen"], "libelle": libelles.get(r["moyen"], r["moyen"]), "total": r["total"], "nombre": r["nombre"]}
                          for r in miens.values("moyen").annotate(total=Sum("montant"), nombre=Count("id")).order_by("-total")],
            "derniers": [{"id": x.id, "numero_recu": x.numero_recu, "eleve": str(x.inscription.eleve), "montant": x.montant,
                          "moyen": x.get_moyen_display(), "encaisse_le": x.encaisse_le}
                         for x in miens.select_related("inscription__eleve")[:5]],
        }

    # ------------------------------------------------------------------ #
    # Pédagogie
    # ------------------------------------------------------------------ #
    def _cahiers(self, annee):
        """Part des cours dont le cahier de textes a bougé depuis 10 jours (même règle que l'écran du cahier)."""
        from etudes.models import Seance
        from pedagogie.models import Cours
        cours = Cours.objects.filter(classe__annee=annee, enseignant__isnull=False)
        total = cours.count()
        a_jour = Seance.objects.filter(cours__in=cours, date__gte=self.jour - timedelta(days=10)).values("cours").distinct().count()
        return {"cours": total, "a_jour": a_jour, "en_retard": total - a_jour}

    def _ma_journee(self, u, annee):
        """Pour qui enseigne : ses cours du jour, et ses évaluations dont les notes ne sont pas toutes saisies."""
        from etudes.models import Seance
        from pedagogie.models import Absence, AppelFait, Cours, Creneau, Evaluation
        mes_cours = Cours.objects.filter(enseignant=u, classe__annee=annee)
        if not mes_cours.exists():
            return None
        creneaux = list(Creneau.objects.filter(cours__in=mes_cours, jour=self.jour.isoweekday())
                        .select_related("cours__classe", "cours__matiere").order_by("debut"))
        cahier = set(Seance.objects.filter(cours__in=mes_cours, date=self.jour).values_list("cours_id", flat=True))
        appels = set(AppelFait.objects.filter(date=self.jour, classe__cours__in=mes_cours).values_list("classe_id", "creneau"))
        effectifs = dict(Inscription.objects.filter(classe__cours__in=mes_cours, statut=Inscription.Statut.ACTIVE)
                         .values("classe").annotate(n=Count("id", distinct=True)).values_list("classe", "n"))
        a_noter = []
        for e in (Evaluation.objects.filter(cours__in=mes_cours, date__lte=self.jour).annotate(n=Count("notes"))
                  .select_related("cours__classe", "cours__matiere").order_by("-date")[:30]):
            effectif = effectifs.get(e.cours.classe_id, 0)
            if e.n < effectif:
                a_noter.append({"id": e.pk, "titre": e.titre, "classe": e.cours.classe.nom, "classe_id": e.cours.classe_id,
                                "matiere": e.cours.matiere.nom, "cours": e.cours_id, "date": e.date, "notes": e.n, "effectif": effectif})
        return {
            "cours": [
                {"cours": c.cours_id, "classe_id": c.cours.classe_id, "classe": c.cours.classe.nom, "matiere": c.cours.matiere.nom,
                 "debut": c.debut, "fin": c.fin, "salle": c.salle, "cahier_fait": c.cours_id in cahier,
                 "appel_fait": (c.cours.classe_id, Absence.Creneau.MATIN if c.debut.hour < 13 else Absence.Creneau.APRES_MIDI) in appels}
                for c in creneaux],
            "a_noter": a_noter[:5], "nb_cours": mes_cours.count(),
        }
