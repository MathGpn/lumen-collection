from django.core.management.base import BaseCommand, CommandError
from django.db.models import IntegerField, Q, Sum
from django.db.models.functions import Coalesce

from game.models import Wallet


class Command(BaseCommand):
    help = "Vérifie que chaque solde correspond au journal de crédits, sans modifier les données."

    def handle(self, *args, **options):
        mismatches = 0
        for wallet in Wallet.objects.annotate(
            ledger_total=Coalesce(
                Sum("movements__amount", filter=Q(movements__currency="capsule")),
                0,
                output_field=IntegerField(),
            ),
            market_total=Coalesce(
                Sum("movements__amount", filter=Q(movements__currency="market")),
                0,
                output_field=IntegerField(),
            ),
        ).iterator():
            if (
                wallet.balance != wallet.ledger_total
                or wallet.market_balance != wallet.market_total
            ):
                mismatches += 1
                self.stderr.write(f"Portefeuille {wallet.pk} : solde et journal incohérents.")
        if mismatches:
            raise CommandError(f"{mismatches} portefeuille(s) à examiner.")
        self.stdout.write(
            self.style.SUCCESS("Tous les soldes correspondent au journal de crédits.")
        )
