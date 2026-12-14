"""
L'argent qui sort de l'école : dépenses, fournisseurs, petite caisse.

Règle de la maison : au-delà d'un seuil fixé par la direction, une dépense n'est comptée qu'après
validation par une autre personne que celle qui l'a saisie (règle des quatre yeux, comme les annulations).
"""
from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone

UTILISATEUR = settings.AUTH_USER_MODEL


class ReglagesGestion(models.Model):
    """Une seule ligne par école."""

    seuil_validation = models.PositiveIntegerField(default=50_000, help_text="Au-delà : validation par une seconde personne")
    plafond_petite_caisse = models.PositiveIntegerField(default=25_000, help_text="Montant maximum d'une sortie de petite caisse")
    alerte_petite_caisse = models.PositiveIntegerField(default=10_000, help_text="Solde sous lequel réapprovisionner")

    @classmethod
    def actuels(cls):
        return cls.objects.first() or cls.objects.create()


class Fournisseur(models.Model):
    nom = models.CharField(max_length=120, unique=True)
    telephone = models.CharField(max_length=30, blank=True)
    ninea = models.CharField(max_length=30, blank=True, help_text="Identifiant fiscal du fournisseur")
    activite = models.CharField(max_length=80, blank=True)
    actif = models.BooleanField(default=True)

    class Meta:
        ordering = ["nom"]

    def __str__(self):
        return self.nom


class Depense(models.Model):
    class Categorie(models.TextChoices):
        SALAIRES = "salaires", "Salaires et vacations"
        CHARGES_SOCIALES = "charges_sociales", "Charges sociales et impôts"
        LOYER = "loyer", "Loyer"
        EAU_ELECTRICITE = "eau_electricite", "Eau et électricité"
        TELECOM = "telecom", "Internet et téléphone"
        FOURNITURES = "fournitures", "Fournitures de bureau"
        PEDAGOGIE = "pedagogie", "Matériel pédagogique"
        ENTRETIEN = "entretien", "Entretien et réparations"
        TRANSPORT = "transport", "Transport et carburant"
        CANTINE = "cantine", "Cantine et alimentation"
        EQUIPEMENT = "equipement", "Équipement et mobilier"
        COMMUNICATION = "communication", "Communication et événements"
        AUTRE = "autre", "Autre"

    class Moyen(models.TextChoices):
        PETITE_CAISSE = "petite_caisse", "Petite caisse"
        ESPECES = "especes", "Espèces (caisse principale)"
        WAVE = "wave", "Wave"
        ORANGE_MONEY = "orange_money", "Orange Money"
        VIREMENT = "virement", "Virement bancaire"
        CHEQUE = "cheque", "Chèque"

    class Statut(models.TextChoices):
        ATTENTE = "attente", "À valider"
        VALIDEE = "validee", "Validée"
        REFUSEE = "refusee", "Refusée"

    date = models.DateField(default=timezone.localdate, db_index=True)
    libelle = models.CharField(max_length=160)
    categorie = models.CharField(max_length=20, choices=Categorie.choices, default=Categorie.AUTRE)
    montant = models.PositiveIntegerField()
    fournisseur = models.ForeignKey(Fournisseur, null=True, blank=True, on_delete=models.PROTECT, related_name="depenses")
    moyen = models.CharField(max_length=15, choices=Moyen.choices, default=Moyen.ESPECES)
    reference = models.CharField(max_length=80, blank=True, help_text="N° de facture, de chèque ou de transaction")
    note = models.CharField(max_length=300, blank=True)
    justificatif = models.BinaryField(null=True, blank=True)
    justificatif_mime = models.CharField(max_length=20, blank=True)
    lue_par_ia = models.BooleanField(default=False)

    statut = models.CharField(max_length=10, choices=Statut.choices, default=Statut.VALIDEE, db_index=True)
    saisie_par = models.ForeignKey(UTILISATEUR, on_delete=models.PROTECT, related_name="+")
    saisie_le = models.DateTimeField(auto_now_add=True)
    decidee_par = models.ForeignKey(UTILISATEUR, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    decidee_le = models.DateTimeField(null=True, blank=True)
    motif_refus = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["-date", "-id"]
        constraints = [models.CheckConstraint(condition=Q(montant__gt=0), name="depense_montant_positif")]

    def __str__(self):
        return f"{self.libelle} – {self.montant} FCFA"


class ApproPetiteCaisse(models.Model):
    """Argent remis à la petite caisse (sorti de la caisse principale ou de la banque)."""

    date = models.DateField(default=timezone.localdate)
    montant = models.PositiveIntegerField()
    note = models.CharField(max_length=200, blank=True)
    par = models.ForeignKey(UTILISATEUR, on_delete=models.PROTECT, related_name="+")
    le = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date", "-id"]
        constraints = [models.CheckConstraint(condition=Q(montant__gt=0), name="appro_montant_positif")]
