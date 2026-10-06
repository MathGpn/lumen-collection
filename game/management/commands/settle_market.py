from django.core.management.base import BaseCommand

from game.market import settle_market


class Command(BaseCommand):
    help = "Termine les enchères et expire les échanges arrivés à échéance."

    def handle(self, *args, **options):
        settle_market()
        self.stdout.write(self.style.SUCCESS("Le marché est à jour."))
