"""Modèles propres à chaque école (créés dans le schéma de l'école)."""
from django.conf import settings
from django.db import models

from comptes.chiffrement import ChampChiffre, EmpreinteTelephone


class AnneeScolaire(models.Model):
    """
    Une année scolaire : en préparation (classes et frais prêts, réinscriptions possibles),
    active (une seule à la fois : elle sert partout dans l'application) ou clôturée (archive).
    """

    class Statut(models.TextChoices):
        PREPARATION = "preparation", "En préparation"
        ACTIVE = "active", "Active"
        CLOTUREE = "cloturee", "Clôturée"

    libelle = models.CharField(max_length=20, unique=True, help_text="ex. 2026-2027")
    debut = models.DateField()
    fin = models.DateField()
    statut = models.CharField(max_length=12, choices=Statut.choices, default=Statut.PREPARATION)
    active = models.BooleanField(default=False, help_text="Tenu égal à statut == active (utilisé partout)")

    def save(self, *args, **kwargs):
        if self.active:
            self.statut = self.Statut.ACTIVE
        elif self.statut == self.Statut.ACTIVE:
            self.active = True
        super().save(*args, **kwargs)

    class Meta:
        ordering = ["-debut"]

    def __str__(self):
        return self.libelle


class Classe(models.Model):
    annee = models.ForeignKey(AnneeScolaire, on_delete=models.PROTECT, related_name="classes")
    nom = models.CharField(max_length=40, help_text="ex. 6e A, Terminale S2")
    niveau = models.CharField(max_length=30, blank=True)
    bareme = models.PositiveSmallIntegerField(default=20, choices=[(10, "Sur 10"), (20, "Sur 20")],
                                              help_text="Barème des notes : /10 à l'élémentaire, /20 ensuite")
    creneaux_edt = models.JSONField(null=True, blank=True,
                                    help_text="Créneaux ouverts propres à la classe [[jour, indice]] ; vide : grille de l'école")

    class Meta:
        ordering = ["niveau", "nom"]
        unique_together = [("annee", "nom")]

    def __str__(self):
        return f"{self.nom} ({self.annee})"


class Eleve(models.Model):
    class Sexe(models.TextChoices):
        F = "F", "Fille"
        M = "M", "Garçon"

    matricule = models.CharField(max_length=30, unique=True)
    # Identifiant de l'Élève National (Sénégal, PLANETE) : attribué par le ministère, unique s'il est renseigné
    ien = models.CharField("IEN", max_length=20, blank=True, default="")
    prenom = models.CharField(max_length=80)
    nom = models.CharField(max_length=80)
    sexe = models.CharField(max_length=1, choices=Sexe.choices)
    date_naissance = models.DateField(null=True, blank=True)
    lieu_naissance = models.CharField(max_length=80, blank=True)
    nationalite = models.CharField(max_length=40, blank=True, default="Sénégalaise")
    adresse = ChampChiffre(max_length=200, blank=True)
    ancien_etablissement = models.CharField(max_length=120, blank=True)
    date_entree = models.DateField(null=True, blank=True, help_text="Arrivée dans l'établissement")
    informations_medicales = ChampChiffre(blank=True, help_text="Allergies, traitements, personne à prévenir…")
    classe = models.ForeignKey(Classe, null=True, blank=True, on_delete=models.SET_NULL, related_name="eleves")
    # Ancien champ de contact rapide ; les parents et tuteurs sont désormais des Responsables
    telephone_parent = ChampChiffre(max_length=30, blank=True)
    telephone_parent_empreinte = EmpreinteTelephone(source="telephone_parent")
    sortie_autonome = models.BooleanField(default=False, help_text="Autorisé par ses parents à quitter l'école seul")
    actif = models.BooleanField(default=True)
    cree_le = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["nom", "prenom"]
        constraints = [models.UniqueConstraint(fields=["ien"], condition=~models.Q(ien=""), name="ien_unique_si_renseigne")]

    def __str__(self):
        return f"{self.prenom} {self.nom} ({self.matricule})"

    @property
    def telephone_contact(self):
        """Téléphone à appeler : le contact principal, sinon un autre responsable, sinon l'ancien champ."""
        for lien in self.liens.all():
            if lien.responsable.telephone:
                return lien.responsable.telephone
        return self.telephone_parent


class DecisionFinAnnee(models.Model):
    """Décision du conseil de fin d'année : base de la réinscription proposée pour l'année suivante."""

    class Decision(models.TextChoices):
        PASSE = "passe", "Passe en classe supérieure"
        REDOUBLE = "redouble", "Redouble"
        EXCLU = "exclu", "Exclu"
        DEPART = "depart", "Quitte l'établissement"

    inscription = models.OneToOneField("Inscription", on_delete=models.CASCADE, related_name="decision")
    decision = models.CharField(max_length=10, choices=Decision.choices)
    moyenne_annuelle = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    commentaire = models.CharField(max_length=200, blank=True)
    par = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    le = models.DateTimeField(auto_now=True)


class Inscription(models.Model):
    """Un élève dans une classe pour une année : base des frais, notes et absences de l'année."""

    class Statut(models.TextChoices):
        ACTIVE = "active", "Active"
        TRANSFEREE = "transferee", "Transférée (a quitté l'école)"
        ABANDON = "abandon", "Abandon"

    eleve = models.ForeignKey(Eleve, on_delete=models.PROTECT, related_name="inscriptions")
    classe = models.ForeignKey(Classe, on_delete=models.PROTECT, related_name="inscriptions")
    annee = models.ForeignKey(AnneeScolaire, on_delete=models.PROTECT, related_name="inscriptions")
    date_inscription = models.DateField(auto_now_add=True)
    statut = models.CharField(max_length=12, choices=Statut.choices, default=Statut.ACTIVE)
    reduction_pct = models.PositiveSmallIntegerField(default=0, help_text="Réduction sur les frais de scolarité (%)")
    motif_reduction = models.CharField(max_length=120, blank=True)

    class Meta:
        ordering = ["classe__nom", "eleve__nom", "eleve__prenom"]
        constraints = [
            models.UniqueConstraint(fields=["eleve", "annee"], name="une_inscription_par_eleve_et_par_annee"),
            models.CheckConstraint(condition=models.Q(reduction_pct__lte=100), name="reduction_max_100"),
        ]

    def save(self, *args, **kwargs):
        self.annee_id = self.classe.annee_id
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.eleve} – {self.classe}"


class Responsable(models.Model):
    """
    Parent ou tuteur. Une même personne peut suivre plusieurs élèves (fratrie) ;
    un élève peut avoir plusieurs responsables (père, mère, tuteur…).
    Son compte d'accès à l'application (facultatif) est un Utilisateur de type « parent ».
    """

    prenom = models.CharField(max_length=80, blank=True)
    nom = models.CharField(max_length=80)
    # Téléphones, profession et adresse chiffrés au repos ; recherche par empreinte du numéro
    telephone = ChampChiffre(max_length=30)
    telephone2 = ChampChiffre(max_length=30, blank=True)
    telephone_empreinte = EmpreinteTelephone(source="telephone")
    telephone2_empreinte = EmpreinteTelephone(source="telephone2")
    email = models.EmailField(blank=True)
    profession = ChampChiffre(max_length=80, blank=True)
    adresse = ChampChiffre(max_length=200, blank=True)
    utilisateur = models.OneToOneField(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                       related_name="responsable")
    cree_le = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["nom", "prenom"]

    def __str__(self):
        return f"{self.prenom} {self.nom}".strip()


class LienResponsable(models.Model):
    class Lien(models.TextChoices):
        PERE = "pere", "Père"
        MERE = "mere", "Mère"
        TUTEUR = "tuteur", "Tuteur légal"
        AUTRE = "autre", "Autre (oncle, tante, grand-parent…)"

    eleve = models.ForeignKey(Eleve, on_delete=models.CASCADE, related_name="liens")
    responsable = models.ForeignKey(Responsable, on_delete=models.CASCADE, related_name="liens")
    lien = models.CharField(max_length=10, choices=Lien.choices)
    contact_principal = models.BooleanField(default=False, help_text="Appelé en premier (relances, urgences)")
    acces_app = models.BooleanField(default=True, help_text="Peut suivre cet élève dans l'application")
    peut_recuperer = models.BooleanField(default=True, help_text="L'école peut lui remettre l'élève à la sortie "
                                         "(à décocher sur décision de justice ou à la demande du parent gardien)")

    class Meta:
        ordering = ["-contact_principal", "id"]
        unique_together = [("eleve", "responsable")]

    def __str__(self):
        return f"{self.responsable} ({self.get_lien_display()}) – {self.eleve}"


class Certificat(models.Model):
    """
    Certificat de scolarité, de radiation ou exeat, signé Ed25519 (clé de l'école, comme les bulletins) :
    le QR code imprimé permet à n'importe qui (autre école, consulat, employeur) de vérifier qu'il a bien été
    émis par l'établissement, sans modification, et qu'il n'a pas été annulé depuis.
    """

    class Type(models.TextChoices):
        SCOLARITE = "scolarite", "Certificat de scolarité"
        RADIATION = "radiation", "Certificat de radiation"
        EXEAT = "exeat", "Exeat (autorisation de départ)"

    type = models.CharField(max_length=12, choices=Type.choices)
    eleve = models.ForeignKey(Eleve, on_delete=models.PROTECT, related_name="certificats")
    numero = models.CharField(max_length=20, unique=True)
    contenu = models.JSONField()
    empreinte = models.CharField(max_length=64)
    signature = models.TextField()
    code = models.CharField(max_length=16, unique=True)
    emis_par = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    emis_le = models.DateTimeField(auto_now_add=True)
    annule_le = models.DateTimeField(null=True, blank=True)
    motif_annulation = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["-emis_le", "-id"]

    def __str__(self):
        return f"{self.numero} – {self.get_type_display()}"
