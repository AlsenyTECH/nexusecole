"""
Transport scolaire : lignes, arrêts, élèves transportés, trajets du jour et pointages.

Vie privée : on ne garde que la dernière position du car pendant le trajet, jamais un historique de parcours.
"""
from django.conf import settings
from django.db import models

from scolarite.models import Eleve, Inscription


class ReglagesTransport(models.Model):
    prevenir_approche = models.BooleanField(default=True, help_text="« Le car arrive dans 5 minutes »")
    minutes_approche = models.PositiveSmallIntegerField(default=5)
    prevenir_montee = models.BooleanField(default=True)
    prevenir_descente = models.BooleanField(default=True)
    vitesse_moyenne = models.PositiveSmallIntegerField(default=20, help_text="km/h, en ville aux heures de ramassage")

    @classmethod
    def actuels(cls):
        return cls.objects.get_or_create(pk=1)[0]


class Ligne(models.Model):
    nom = models.CharField(max_length=60, unique=True)
    vehicule = models.CharField(max_length=60, blank=True, help_text="Car, minibus… tel que l'école le désigne")
    immatriculation = models.CharField(max_length=20, blank=True)
    places = models.PositiveSmallIntegerField(default=30)
    chauffeur = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    accompagnateur = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                       related_name="+")
    telephone = models.CharField(max_length=20, blank=True, help_text="Numéro à bord, communiqué aux parents")
    actif = models.BooleanField(default=True)

    class Meta:
        ordering = ["nom"]

    def __str__(self):
        return self.nom

    def conduite_par(self, user):
        return user.pk in (self.chauffeur_id, self.accompagnateur_id)


class Arret(models.Model):
    ligne = models.ForeignKey(Ligne, on_delete=models.CASCADE, related_name="arrets")
    nom = models.CharField(max_length=80)
    ordre = models.PositiveSmallIntegerField(default=0, help_text="Ordre de passage le matin ; inversé le soir")
    heure_matin = models.TimeField(null=True, blank=True)
    heure_soir = models.TimeField(null=True, blank=True)
    latitude = models.FloatField(null=True, blank=True)
    longitude = models.FloatField(null=True, blank=True)

    class Meta:
        ordering = ["ligne", "ordre", "pk"]

    def __str__(self):
        return f"{self.nom} ({self.ligne})"


class Affectation(models.Model):
    """L'arrêt d'un élève pour l'année en cours."""

    class Sens(models.TextChoices):
        ALLER_RETOUR = "aller_retour", "Matin et soir"
        MATIN = "matin", "Matin seulement"
        SOIR = "soir", "Soir seulement"

    inscription = models.OneToOneField(Inscription, on_delete=models.CASCADE, related_name="transport")
    arret = models.ForeignKey(Arret, on_delete=models.PROTECT, related_name="affectations")
    sens = models.CharField(max_length=12, choices=Sens.choices, default=Sens.ALLER_RETOUR)
    par = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    cree_le = models.DateTimeField(auto_now_add=True)


class Trajet(models.Model):
    class Sens(models.TextChoices):
        MATIN = "matin", "Ramassage du matin"
        SOIR = "soir", "Retour du soir"

    class Statut(models.TextChoices):
        EN_COURS = "en_cours", "En route"
        TERMINE = "termine", "Terminé"

    ligne = models.ForeignKey(Ligne, on_delete=models.PROTECT, related_name="trajets")
    date = models.DateField()
    sens = models.CharField(max_length=5, choices=Sens.choices)
    statut = models.CharField(max_length=8, choices=Statut.choices, default=Statut.EN_COURS)
    demarre_le = models.DateTimeField(auto_now_add=True)
    termine_le = models.DateTimeField(null=True, blank=True)
    par = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    latitude = models.FloatField(null=True, blank=True)
    longitude = models.FloatField(null=True, blank=True)
    position_le = models.DateTimeField(null=True, blank=True)
    passages = models.JSONField(default=dict, blank=True, help_text="Arrêts desservis : {id de l'arrêt: heure}")
    car_verifie = models.BooleanField(default=False, help_text="Le chauffeur a fait le tour du car vide")

    class Meta:
        ordering = ["-date", "sens"]
        constraints = [models.UniqueConstraint(fields=["ligne", "date", "sens"], name="un_trajet_par_ligne_jour_sens")]


class Pointage(models.Model):
    class Type(models.TextChoices):
        MONTEE = "montee", "Montée"
        DESCENTE = "descente", "Descente"
        ABSENT = "absent", "Absent à l'arrêt"

    trajet = models.ForeignKey(Trajet, on_delete=models.CASCADE, related_name="pointages")
    eleve = models.ForeignKey(Eleve, on_delete=models.PROTECT, related_name="pointages_transport")
    type = models.CharField(max_length=8, choices=Type.choices)
    le = models.DateTimeField()
    arret = models.ForeignKey(Arret, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    par = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    manuel = models.BooleanField(default=False, help_text="Pointé à la main, sans lire la carte")
    hors_ligne = models.BooleanField(default=False, help_text="Élève qui n'est pas inscrit sur cette ligne")
    force = models.BooleanField(default=False, help_text="Ajouté à la clôture du trajet, sans pointage réel")

    class Meta:
        ordering = ["le"]
        constraints = [models.UniqueConstraint(fields=["trajet", "eleve", "type"], name="un_pointage_par_type")]
