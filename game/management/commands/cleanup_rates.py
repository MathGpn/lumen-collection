from django.core.management.base import BaseCommand
from django.utils import timezone

from game.models import RateBucket


class Command(BaseCommand):
    help = "Supprime les compteurs de limitation expirés (aucune donnée de jeu)."

    def handle(self, *args, **options):
        count, _ = RateBucket.objects.filter(expires_at__lt=timezone.now()).delete()
        self.stdout.write(f"{count} compteurs expirés supprimés.")
