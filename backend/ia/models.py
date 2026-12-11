from django.conf import settings
from django.db import models


class ReglagesIA(models.Model):
    """L'école peut couper toute l'IA (mode sans IA : les fonctions gardent leur version par règles)."""

    active = models.BooleanField(default=True)
    quota_mensuel = models.PositiveIntegerField(default=1_500_000, help_text="Jetons (entrée + sortie) par mois")
    modifie_le = models.DateTimeField(auto_now=True)

    @classmethod
    def actuels(cls):
        return cls.objects.first() or cls.objects.create()


class UsageIA(models.Model):
    """Chaque appel au modèle : sert au quota et à la transparence (rien du contenu n'est conservé)."""

    tache = models.CharField(max_length=30)
    entree = models.PositiveIntegerField(default=0)
    sortie = models.PositiveIntegerField(default=0)
    utilisateur = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    le = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-le"]
