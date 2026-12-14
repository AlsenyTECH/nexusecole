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


# --------------------------------------------------------------------------- #
# Personnel, pointage et paie
# --------------------------------------------------------------------------- #
from comptes.chiffrement import ChampChiffre  # noqa: E402


class Employe(models.Model):
    """Toute personne payée par l'école, qu'elle ait ou non un compte dans l'application."""

    class Contrat(models.TextChoices):
        CDI = "cdi", "Permanent (CDI)"
        CDD = "cdd", "Contrat à durée déterminée"
        VACATAIRE = "vacataire", "Vacataire (payé à l'heure)"
        JOURNALIER = "journalier", "Prestataire ou journalier"

    utilisateur = models.OneToOneField(UTILISATEUR, null=True, blank=True, on_delete=models.SET_NULL, related_name="employe")
    prenom = models.CharField(max_length=80, blank=True)
    nom = models.CharField(max_length=80)
    fonction = models.CharField(max_length=80, blank=True)
    telephone = ChampChiffre(blank=True)
    contrat = models.CharField(max_length=12, choices=Contrat.choices, default=Contrat.CDI)
    date_embauche = models.DateField(null=True, blank=True)
    actif = models.BooleanField(default=True)

    salaire_base = models.PositiveIntegerField(default=0, help_text="Salaire brut mensuel (permanents)")
    taux_horaire = models.PositiveIntegerField(default=0, help_text="Rémunération d'une heure (vacataires)")
    indemnite_transport = models.PositiveIntegerField(default=0, help_text="Indemnité mensuelle non soumise à cotisations")
    parts = models.DecimalField(max_digits=2, decimal_places=1, default=1, help_text="Parts fiscales (1 à 5)")
    cadre = models.BooleanField(default=False, help_text="Cotise au régime complémentaire des cadres de l'IPRES")
    numero_social = models.CharField(max_length=40, blank=True, help_text="Matricule IPRES / CSS")
    moyen_paiement = models.CharField(max_length=15, choices=Depense.Moyen.choices, default=Depense.Moyen.WAVE)
    numero_paiement = ChampChiffre(blank=True, help_text="Numéro Wave / Orange Money ou RIB")

    # Agents de l'État qui donnent des cours dans le privé : autorisation de cumul exigée
    cumul_requis = models.BooleanField(default=False)
    cumul_reference = models.CharField(max_length=60, blank=True)
    cumul_expire = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["nom", "prenom"]

    def __str__(self):
        return f"{self.prenom} {self.nom}".strip()

    @property
    def a_l_heure(self):
        return self.contrat in (self.Contrat.VACATAIRE, self.Contrat.JOURNALIER)

    def alerte_cumul(self, jour=None):
        if not self.cumul_requis:
            return ""
        if not self.cumul_reference:
            return "Autorisation de cumul à fournir"
        if self.cumul_expire and self.cumul_expire < (jour or timezone.localdate()):
            return "Autorisation de cumul expirée"
        return ""


class JourSansCours(models.Model):
    """Vacances, jours fériés, fermetures : aucune heure n'est due ces jours-là."""

    debut = models.DateField()
    fin = models.DateField()
    libelle = models.CharField(max_length=80)

    class Meta:
        ordering = ["debut"]
        constraints = [models.CheckConstraint(condition=Q(fin__gte=models.F("debut")), name="jour_sans_cours_fin_apres_debut")]


class AbsencePersonnel(models.Model):
    employe = models.ForeignKey(Employe, on_delete=models.CASCADE, related_name="absences")
    date = models.DateField(db_index=True)
    heures = models.DecimalField(max_digits=4, decimal_places=1, help_text="Heures de cours non assurées ce jour-là")
    motif = models.CharField(max_length=120, blank=True)
    justifiee = models.BooleanField(default=False)
    remplacant = models.ForeignKey(Employe, null=True, blank=True, on_delete=models.SET_NULL, related_name="remplacements")
    heures_remplacees = models.DecimalField(max_digits=4, decimal_places=1, default=0)
    saisie_par = models.ForeignKey(UTILISATEUR, on_delete=models.PROTECT, related_name="+")
    saisie_le = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date", "-id"]
        unique_together = [("employe", "date")]


class ReglagesPaie(models.Model):
    """Taux propres à l'école ; ce qui n'est pas renseigné ici suit le barème par défaut (paie.py)."""

    bareme = models.JSONField(default=dict, blank=True)

    @classmethod
    def actuels(cls):
        return cls.objects.first() or cls.objects.create()


class BulletinPaie(models.Model):
    class Statut(models.TextChoices):
        BROUILLON = "brouillon", "À vérifier"
        VALIDE = "valide", "Validé"
        PAYE = "paye", "Payé"

    employe = models.ForeignKey(Employe, on_delete=models.PROTECT, related_name="bulletins")
    mois = models.DateField(help_text="Premier jour du mois payé")
    heures = models.DecimalField(max_digits=5, decimal_places=1, default=0)
    primes = models.PositiveIntegerField(default=0, help_text="Primes imposables du mois")
    retenue = models.PositiveIntegerField(default=0, help_text="Avance ou retenue exceptionnelle déduite du net")
    note = models.CharField(max_length=200, blank=True)
    brut = models.PositiveIntegerField(default=0)
    net = models.IntegerField(default=0)
    charges_patronales = models.PositiveIntegerField(default=0)
    detail = models.JSONField(default=dict, help_text="Lignes du bulletin, figées à la validation")

    statut = models.CharField(max_length=10, choices=Statut.choices, default=Statut.BROUILLON)
    valide_par = models.ForeignKey(UTILISATEUR, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    valide_le = models.DateTimeField(null=True, blank=True)
    paye_le = models.DateTimeField(null=True, blank=True)
    moyen = models.CharField(max_length=15, choices=Depense.Moyen.choices, blank=True)
    reference = models.CharField(max_length=80, blank=True)
    depense = models.OneToOneField(Depense, null=True, blank=True, on_delete=models.SET_NULL, related_name="bulletin")

    class Meta:
        ordering = ["-mois", "employe__nom"]
        unique_together = [("employe", "mois")]
