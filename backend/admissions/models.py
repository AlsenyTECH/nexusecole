"""Préinscription en ligne : la famille dépose une demande sur l'adresse de l'école, le secrétariat la traite."""
from django.conf import settings
from django.db import models

from scolarite.models import Eleve
from comptes.chiffrement import ChampChiffre


class ReglagesAdmissions(models.Model):
    ouvertes = models.BooleanField(default=False, help_text="La page publique de préinscription accepte les demandes")
    message = models.CharField(max_length=300, blank=True, help_text="Texte d'accueil : pièces à prévoir, dates, test d'entrée…")
    niveaux = models.JSONField(default=list, blank=True, help_text="Niveaux proposés ; vide : ceux des classes de l'année")

    @classmethod
    def actuels(cls):
        return cls.objects.first() or cls.objects.create()


class Candidature(models.Model):
    class Statut(models.TextChoices):
        NOUVELLE = "nouvelle", "Nouvelle"
        CONTACTEE = "contactee", "Famille contactée"
        ACCEPTEE = "acceptee", "Acceptée"
        LISTE_ATTENTE = "attente", "Liste d'attente"
        REFUSEE = "refusee", "Refusée"
        INSCRITE = "inscrite", "Dossier élève créé"

    code = models.CharField(max_length=10, unique=True, help_text="Code de suivi remis à la famille")
    prenom = models.CharField(max_length=80)
    nom = models.CharField(max_length=80)
    sexe = models.CharField(max_length=1, choices=Eleve.Sexe.choices)
    date_naissance = models.DateField(null=True, blank=True)
    niveau = models.CharField(max_length=30)
    ecole_origine = models.CharField(max_length=120, blank=True)
    parent_nom = models.CharField(max_length=120)
    parent_lien = models.CharField(max_length=10, default="tuteur")
    parent_telephone = ChampChiffre(max_length=30)
    parent_email = models.EmailField(blank=True)
    message = models.CharField(max_length=500, blank=True)
    statut = models.CharField(max_length=10, choices=Statut.choices, default=Statut.NOUVELLE)
    note = models.CharField(max_length=300, blank=True, help_text="Note interne du secrétariat")
    reponse = models.CharField(max_length=300, blank=True, help_text="Message visible de la famille lors du suivi")
    cree_le = models.DateTimeField(auto_now_add=True)
    traitee_par = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    traitee_le = models.DateTimeField(null=True, blank=True)
    eleve = models.ForeignKey(Eleve, null=True, blank=True, on_delete=models.SET_NULL, related_name="candidatures")

    class Meta:
        ordering = ["-cree_le"]

    def __str__(self):
        return f"{self.prenom} {self.nom} ({self.niveau})"
