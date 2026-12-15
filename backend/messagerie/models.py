from django.conf import settings
from django.db import models


class ReglagesMessages(models.Model):
    """Ce que l'école envoie automatiquement aux familles (une seule ligne)."""

    envoi_recu = models.BooleanField(default=True, help_text="Reçu envoyé au parent après chaque paiement")
    envoi_absence = models.BooleanField(default=True, help_text="Parent prévenu le jour même d'une absence")
    envoi_evaluation = models.BooleanField(default=False, help_text="Rappel la veille d'une composition")
    envoi_sortie = models.BooleanField(default=True, help_text="Parent prévenu quand l'enfant est remis à la sortie")
    envoi_infirmerie = models.BooleanField(default=True, help_text="Parent prévenu d'un passage à l'infirmerie")
    envoi_discipline = models.BooleanField(default=True, help_text="Parent prévenu d'un incident ou d'un mérite")
    delai_escalade = models.PositiveSmallIntegerField(default=30, help_text="Minutes avant d'envoyer par WhatsApp/SMS une "
                                                      "notification de l'application restée non lue")
    canal = models.CharField(max_length=10, default="whatsapp", choices=[("whatsapp", "WhatsApp"), ("sms", "SMS")])
    signature = models.CharField(max_length=80, blank=True, help_text="Ex. « La direction du Lycée Demba Diop »")

    @classmethod
    def actuels(cls):
        return cls.objects.first() or cls.objects.create()


class Message(models.Model):
    class Type(models.TextChoices):
        RECU = "recu", "Reçu de paiement"
        ABSENCE = "absence", "Absence"
        RELANCE = "relance", "Relance d'impayé"
        EVALUATION = "evaluation", "Évaluation"
        ANNONCE = "annonce", "Annonce"
        SORTIE = "sortie", "Sortie de l'école"
        SANTE = "sante", "Santé"
        DISCIPLINE = "discipline", "Vie scolaire"
        TRANSPORT = "transport", "Transport scolaire"

    class Statut(models.TextChoices):
        EN_ATTENTE = "en_attente", "En attente"
        ENVOYE = "envoye", "Envoyé"
        SIMULE = "simule", "Prêt (à envoyer depuis WhatsApp)"
        ECHEC = "echec", "Échec"

    type = models.CharField(max_length=12, choices=Type.choices)
    canal = models.CharField(max_length=10, default="whatsapp")
    telephone = models.CharField(max_length=30)
    destinataire = models.CharField(max_length=120, blank=True)
    texte = models.TextField()
    eleve = models.ForeignKey("scolarite.Eleve", null=True, blank=True, on_delete=models.SET_NULL, related_name="messages")
    statut = models.CharField(max_length=12, choices=Statut.choices, default=Statut.EN_ATTENTE)
    erreur = models.CharField(max_length=300, blank=True)
    reference = models.CharField(max_length=120, blank=True, help_text="Identifiant chez le fournisseur")
    cle = models.CharField(max_length=120, blank=True, db_index=True, help_text="Évite d'envoyer deux fois le même message")
    cree_par = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    cree_le = models.DateTimeField(auto_now_add=True, db_index=True)
    envoye_le = models.DateTimeField(null=True, blank=True)
    # Cascade : notification de l'application (gratuite) d'abord, téléphone ensuite si elle n'est pas lue
    urgent = models.BooleanField(default=False, help_text="Envoyé tout de suite sur tous les canaux")
    pousse_le = models.DateTimeField(null=True, blank=True, help_text="Notification remise à l'application d'un parent")
    lu_le = models.DateTimeField(null=True, blank=True, help_text="Ouvert par un parent dans l'application")

    class Meta:
        ordering = ["-cree_le"]


class AbonnementPush(models.Model):
    """Navigateur ou téléphone d'un utilisateur qui a accepté les notifications (Web Push, RFC 8030)."""

    utilisateur = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="abonnements_push")
    point = models.TextField(unique=True, help_text="Adresse du service de notification du navigateur")
    p256dh = models.CharField(max_length=120)
    auth = models.CharField(max_length=40)
    cree_le = models.DateTimeField(auto_now_add=True)
    echecs = models.PositiveSmallIntegerField(default=0)
