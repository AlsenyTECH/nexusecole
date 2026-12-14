"""À lancer toutes les 5 à 10 minutes (cron) : envoie par WhatsApp/SMS les notifications restées non lues."""
from django.core.management.base import BaseCommand
from django_tenants.utils import schema_context

from clients.models import Ecole
from messagerie import services


class Command(BaseCommand):
    help = "Escalade vers le téléphone les notifications de l'application non lues, pour toutes les écoles."

    def handle(self, *args, **options):
        for ecole in Ecole.objects.exclude(schema_name="public"):
            with schema_context(ecole.schema_name):
                n = services.escalader()
            if n:
                self.stdout.write(f"{ecole.schema_name} : {n} message(s) envoyé(s) par téléphone")
