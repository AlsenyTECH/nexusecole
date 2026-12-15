"""Cahier de textes (ce qui a été fait en classe, les devoirs à faire) et examens blancs."""
from django.conf import settings
from django.db import models

from pedagogie.models import Cours, Matiere
from scolarite.models import AnneeScolaire, Classe, Inscription


class Seance(models.Model):
    """Une ligne du cahier de textes : la leçon du jour et, s'il y en a, le travail à faire."""

    cours = models.ForeignKey(Cours, on_delete=models.CASCADE, related_name="seances_cahier")
    date = models.DateField()
    contenu = models.TextField(help_text="Ce qui a été fait en classe")
    devoirs = models.TextField(blank=True, help_text="Travail à faire à la maison")
    pour_le = models.DateField(null=True, blank=True, help_text="Date de remise du travail")
    par = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    cree_le = models.DateTimeField(auto_now_add=True)
    vise_par = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
                                 help_text="Visa de la direction des études")
    vise_le = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-date", "-id"]

    def __str__(self):
        return f"{self.cours} – {self.date}"


class SessionExamen(models.Model):
    class Type(models.TextChoices):
        CFEE = "cfee", "CFEE blanc"
        BFEM = "bfem", "BFEM blanc"
        BAC = "bac", "Baccalauréat blanc"
        AUTRE = "autre", "Examen blanc"

    class Statut(models.TextChoices):
        PREPARATION = "preparation", "En préparation"
        EN_COURS = "en_cours", "Épreuves et correction"
        PUBLIEE = "publiee", "Résultats publiés"

    annee = models.ForeignKey(AnneeScolaire, on_delete=models.PROTECT, related_name="sessions_examen")
    nom = models.CharField(max_length=80)
    type = models.CharField(max_length=6, choices=Type.choices, default=Type.AUTRE)
    classes = models.ManyToManyField(Classe, related_name="sessions_examen")
    statut = models.CharField(max_length=12, choices=Statut.choices, default=Statut.PREPARATION)
    anonymat = models.BooleanField(default=True, help_text="Les correcteurs voient un numéro d'anonymat, pas le nom")
    seuil = models.DecimalField(max_digits=4, decimal_places=2, default=10, help_text="Moyenne d'admission sur 20")
    cree_par = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    cree_le = models.DateTimeField(auto_now_add=True)
    publiee_le = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-cree_le"]

    def __str__(self):
        return self.nom


class Epreuve(models.Model):
    session = models.ForeignKey(SessionExamen, on_delete=models.CASCADE, related_name="epreuves")
    matiere = models.ForeignKey(Matiere, on_delete=models.PROTECT, related_name="+")
    coefficient = models.DecimalField(max_digits=4, decimal_places=1, default=1)
    sur = models.PositiveSmallIntegerField(default=20)
    date = models.DateField(null=True, blank=True)
    heure_debut = models.TimeField(null=True, blank=True)
    duree_minutes = models.PositiveSmallIntegerField(default=120)

    class Meta:
        ordering = ["date", "heure_debut", "id"]
        unique_together = [("session", "matiere")]


class SalleExamen(models.Model):
    session = models.ForeignKey(SessionExamen, on_delete=models.CASCADE, related_name="salles")
    nom = models.CharField(max_length=40)
    places = models.PositiveSmallIntegerField()
    surveillants = models.CharField(max_length=120, blank=True)

    class Meta:
        ordering = ["id"]
        unique_together = [("session", "nom")]


class Candidat(models.Model):
    session = models.ForeignKey(SessionExamen, on_delete=models.CASCADE, related_name="candidats")
    inscription = models.ForeignKey(Inscription, on_delete=models.PROTECT, related_name="candidatures")
    numero_table = models.PositiveSmallIntegerField()
    anonymat = models.CharField(max_length=6)
    salle = models.ForeignKey(SalleExamen, null=True, blank=True, on_delete=models.SET_NULL, related_name="candidats")

    class Meta:
        ordering = ["numero_table"]
        constraints = [
            models.UniqueConstraint(fields=["session", "inscription"], name="un_candidat_par_session"),
            models.UniqueConstraint(fields=["session", "numero_table"], name="une_table_par_candidat"),
            models.UniqueConstraint(fields=["session", "anonymat"], name="un_anonymat_par_candidat"),
        ]


class NoteExamen(models.Model):
    epreuve = models.ForeignKey(Epreuve, on_delete=models.CASCADE, related_name="notes")
    candidat = models.ForeignKey(Candidat, on_delete=models.CASCADE, related_name="notes")
    valeur = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    absent = models.BooleanField(default=False, help_text="Absent à l'épreuve : compte pour zéro")
    saisie_par = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    modifiee_le = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = [("epreuve", "candidat")]
