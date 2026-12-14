"""
Sécurité des enfants : remise à la sortie, santé, discipline et signalements.

Tout ce qui décrit la santé ou le comportement d'un mineur est chiffré au repos (AES-256-GCM, clé par école).
Les codes (sortie, suivi d'un signalement) ne sont jamais stockés : seule leur empreinte HMAC l'est.
"""
from django.conf import settings
from django.db import models
from django.utils import timezone

from comptes.chiffrement import ChampChiffre
from scolarite.models import Eleve, Inscription, Responsable

UTILISATEUR = settings.AUTH_USER_MODEL


# --------------------------------------------------------------------------- #
# Remise de l'enfant à la sortie
# --------------------------------------------------------------------------- #
class PersonneAutorisee(models.Model):
    """Personne (hors parents et tuteurs) à qui l'école peut remettre l'élève : nounou, oncle, chauffeur, grande sœur…"""

    eleve = models.ForeignKey(Eleve, on_delete=models.CASCADE, related_name="personnes_autorisees")
    nom = models.CharField(max_length=120)
    lien = models.CharField(max_length=40, blank=True, help_text="ex. tante, chauffeur, voisine")
    telephone = ChampChiffre(blank=True)
    piece = ChampChiffre(blank=True, help_text="Numéro de la pièce d'identité à présenter")
    photo = models.BinaryField(null=True, blank=True)
    photo_mime = models.CharField(max_length=20, blank=True)
    valable_jusqu = models.DateField(null=True, blank=True, help_text="Vide : sans limite")
    active = models.BooleanField(default=True)
    ajoutee_par = models.ForeignKey(UTILISATEUR, on_delete=models.PROTECT, related_name="+")
    cree_le = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["nom"]

    def __str__(self):
        return f"{self.nom} → {self.eleve}"

    @property
    def valable(self):
        return self.active and (self.valable_jusqu is None or self.valable_jusqu >= timezone.localdate())


class CodeSortie(models.Model):
    """
    Code à usage unique donné par un parent à la personne qui vient chercher l'enfant ce jour-là.
    Seule l'empreinte HMAC(clé de l'école, « élève:jour:code ») est gardée : lire la base ne donne aucun code.
    """

    eleve = models.ForeignKey(Eleve, on_delete=models.CASCADE, related_name="codes_sortie")
    porteur = models.CharField(max_length=120, help_text="Nom de la personne qui présentera le code")
    lien = models.CharField(max_length=40, blank=True)
    empreinte = models.CharField(max_length=64, db_index=True)
    jour = models.DateField()
    cree_par = models.ForeignKey(UTILISATEUR, on_delete=models.PROTECT, related_name="+")
    cree_le = models.DateTimeField(auto_now_add=True)
    utilise_le = models.DateTimeField(null=True, blank=True)
    annule_le = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-cree_le"]


class TentativeCode(models.Model):
    """Code de sortie erroné : au-delà de quelques essais dans la journée, les codes de l'élève sont bloqués."""

    eleve = models.ForeignKey(Eleve, on_delete=models.CASCADE, related_name="+")
    par = models.ForeignKey(UTILISATEUR, on_delete=models.PROTECT, related_name="+")
    le = models.DateTimeField(auto_now_add=True)


class Remise(models.Model):
    """Chaque sortie d'un élève : à qui il a été remis, par qui, à quelle heure. Ne se modifie pas."""

    class Mode(models.TextChoices):
        RESPONSABLE = "responsable", "Parent ou tuteur"
        PERSONNE = "personne", "Personne autorisée"
        CODE = "code", "Code à usage unique"
        SEUL = "seul", "Sortie autonome"
        EXCEPTION = "exception", "Exception (accord verbal d'un parent)"

    eleve = models.ForeignKey(Eleve, on_delete=models.PROTECT, related_name="remises")
    mode = models.CharField(max_length=12, choices=Mode.choices)
    remis_a = models.CharField(max_length=120, blank=True)
    lien = models.CharField(max_length=40, blank=True)
    responsable = models.ForeignKey(Responsable, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    personne = models.ForeignKey(PersonneAutorisee, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    code = models.OneToOneField(CodeSortie, null=True, blank=True, on_delete=models.SET_NULL, related_name="remise")
    observation = models.CharField(max_length=200, blank=True)
    par = models.ForeignKey(UTILISATEUR, on_delete=models.PROTECT, related_name="+")
    le = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-le"]


# --------------------------------------------------------------------------- #
# Santé
# --------------------------------------------------------------------------- #
class DossierSante(models.Model):
    class Niveau(models.TextChoices):
        AUCUN = "aucun", "Rien à signaler"
        SURVEILLER = "surveiller", "À surveiller"
        VITAL = "vital", "Risque vital"

    eleve = models.OneToOneField(Eleve, on_delete=models.CASCADE, related_name="sante")
    niveau = models.CharField(max_length=10, choices=Niveau.choices, default=Niveau.AUCUN)
    # Seule cette phrase est montrée au portail, à la cantine et aux enseignants : le reste du dossier ne l'est pas
    alerte = ChampChiffre(blank=True, help_text="Consigne courte, ex. « Allergie à l'arachide : ne rien servir qui en contient »")
    groupe_sanguin = ChampChiffre(blank=True)
    allergies = ChampChiffre(blank=True)
    maladies = ChampChiffre(blank=True, help_text="Asthme, drépanocytose, diabète, épilepsie…")
    traitements = ChampChiffre(blank=True)
    conduite = ChampChiffre(blank=True, help_text="Que faire en cas de crise")
    medecin = ChampChiffre(blank=True)
    contact_urgence = ChampChiffre(blank=True, help_text="Nom et téléphone de la personne à prévenir")
    maj_par = models.ForeignKey(UTILISATEUR, null=True, on_delete=models.SET_NULL, related_name="+")
    maj_le = models.DateTimeField(auto_now=True)


class VisiteInfirmerie(models.Model):
    class Suite(models.TextChoices):
        CLASSE = "classe", "Retour en classe"
        REPOS = "repos", "Gardé au repos"
        PARENTS = "parents", "Remis aux parents"
        EVACUE = "evacue", "Évacué (structure de santé)"

    eleve = models.ForeignKey(Eleve, on_delete=models.CASCADE, related_name="visites_infirmerie")
    le = models.DateTimeField(default=timezone.now, db_index=True)
    motif = ChampChiffre()
    soins = ChampChiffre(blank=True)
    suite = models.CharField(max_length=10, choices=Suite.choices, default=Suite.CLASSE)
    parents_prevenus = models.BooleanField(default=False)
    par = models.ForeignKey(UTILISATEUR, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["-le"]


# --------------------------------------------------------------------------- #
# Discipline et mérites
# --------------------------------------------------------------------------- #
class Fait(models.Model):
    """Un incident ou un mérite, rattaché à l'inscription de l'année (le compteur repart à zéro chaque année)."""

    class Nature(models.TextChoices):
        INCIDENT = "incident", "Incident"
        MERITE = "merite", "Mérite"

    class Sanction(models.TextChoices):
        AUCUNE = "", "Aucune"
        OBSERVATION = "observation", "Observation orale"
        AVERTISSEMENT = "avertissement", "Avertissement écrit"
        RETENUE = "retenue", "Retenue"
        CONVOCATION = "convocation", "Convocation des parents"
        EXCLUSION = "exclusion", "Exclusion temporaire"
        CONSEIL = "conseil", "Conseil de discipline"

    inscription = models.ForeignKey(Inscription, on_delete=models.CASCADE, related_name="faits")
    nature = models.CharField(max_length=10, choices=Nature.choices)
    categorie = models.CharField(max_length=30)
    gravite = models.PositiveSmallIntegerField(default=1, help_text="1 léger, 2 sérieux, 3 grave")
    points = models.SmallIntegerField(default=0, help_text="Positifs pour un mérite, négatifs pour un incident")
    description = ChampChiffre(blank=True)
    sanction = models.CharField(max_length=15, choices=Sanction.choices, blank=True)
    date = models.DateField(default=timezone.localdate)
    parents_informes = models.BooleanField(default=False)
    par = models.ForeignKey(UTILISATEUR, on_delete=models.PROTECT, related_name="+")
    cree_le = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date", "-id"]


# --------------------------------------------------------------------------- #
# Signalements anonymes (harcèlement, violences, racket…)
# --------------------------------------------------------------------------- #
class Signalement(models.Model):
    """
    Déposé sans compte ni identité. Ni adresse IP ni appareil ne sont enregistrés. L'auteur reçoit un code de suivi,
    affiché une seule fois ; l'école n'en garde que l'empreinte : elle peut lui répondre sans jamais savoir qui il est.
    """

    class Statut(models.TextChoices):
        NOUVEAU = "nouveau", "Nouveau"
        EN_COURS = "en_cours", "En cours de traitement"
        CLOS = "clos", "Clos"

    empreinte = models.CharField(max_length=64, unique=True)
    categorie = models.CharField(max_length=30)
    texte = ChampChiffre()
    lieu = ChampChiffre(blank=True)
    personnes = ChampChiffre(blank=True, help_text="Classe ou personnes concernées, si l'auteur les indique")
    statut = models.CharField(max_length=10, choices=Statut.choices, default=Statut.NOUVEAU)
    cree_le = models.DateTimeField(auto_now_add=True)
    clos_le = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-cree_le"]


class EchangeSignalement(models.Model):
    signalement = models.ForeignKey(Signalement, on_delete=models.CASCADE, related_name="echanges")
    de_l_ecole = models.BooleanField()
    interne = models.BooleanField(default=False, help_text="Note de l'équipe, jamais montrée à l'auteur")
    texte = ChampChiffre()
    par = models.ForeignKey(UTILISATEUR, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    le = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["le", "id"]
