from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.db.models import Sum
from django.test import TransactionTestCase


class CurrencyMigrationTests(TransactionTestCase):
    def test_legacy_market_entries_keep_available_balances_and_ledger_discrepancies(self):
        previous = [("game", "0010_auction_request_id_tradeoffer_request_id_and_more")]
        current = MigrationExecutor(connection).loader.graph.leaf_nodes("game")
        try:
            executor = MigrationExecutor(connection)
            executor.migrate(previous)
            apps = executor.loader.project_state(previous).apps
            User = apps.get_model("game", "User")
            Wallet = apps.get_model("game", "Wallet")
            Movement = apps.get_model("game", "CreditMovement")
            wallets = []
            # Negative commerce net, positive commerce net, pre-existing discrepancy.
            for index, (balance, kind, amount) in enumerate(
                [(7, "shop", -3), (16, "sale", 6), (0, "shop", -13)]
            ):
                user = User.objects.create(email=f"split-{index}@example.invalid")
                wallet = Wallet.objects.create(user=user, balance=balance)
                Movement.objects.create(wallet=wallet, kind="welcome", amount=10)
                Movement.objects.create(wallet=wallet, kind=kind, amount=amount, reference="legacy")
                wallets.append((wallet.pk, balance, balance - 10 - amount))
            MigrationExecutor(connection).migrate(current)
            apps = MigrationExecutor(connection).loader.project_state(current).apps
            Wallet = apps.get_model("game", "Wallet")
            Movement = apps.get_model("game", "CreditMovement")
            for pk, balance, discrepancy in wallets:
                wallet = Wallet.objects.get(pk=pk)
                self.assertEqual((wallet.balance, wallet.market_balance), (balance, 0))
                entries = Movement.objects.filter(wallet=wallet)
                capsule_total = entries.filter(currency="capsule").aggregate(total=Sum("amount"))
                market_total = entries.filter(currency="market").aggregate(total=Sum("amount"))
                self.assertEqual(wallet.balance - capsule_total["total"], discrepancy)
                self.assertEqual(market_total["total"], 0)
                self.assertEqual(entries.filter(kind="transition").count(), 2)
                self.assertEqual(entries.get(reference="legacy").currency, "market")
            # PostgreSQL also queues FK checks during the reverse data writes.
            # Exercise schema changes in both directions with populated ledgers.
            executor = MigrationExecutor(connection)
            executor.migrate(previous)
            old_apps = executor.loader.project_state(previous).apps
            for pk, balance, discrepancy in wallets:
                old_wallet = old_apps.get_model("game", "Wallet").objects.get(pk=pk)
                self.assertEqual(old_wallet.balance, balance)
                old_entries = old_apps.get_model("game", "CreditMovement").objects.filter(
                    wallet_id=pk
                )
                self.assertFalse(old_entries.filter(kind="transition").exists())
                self.assertEqual(
                    balance - old_entries.aggregate(total=Sum("amount"))["total"], discrepancy
                )
            MigrationExecutor(connection).migrate(current)
        finally:
            MigrationExecutor(connection).migrate(current)
