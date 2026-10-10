import uuid

from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase
from django.utils import timezone


class CapsuleMigrationTests(TransactionTestCase):
    before = ("game", "0013_discovery_reactions")
    after = ("game", "0014_capsule_rewards_daily_shop")

    def test_upgrade_preserves_purchase_draws_credits_and_releases_fixed_sales(self):
        executor = MigrationExecutor(connection)
        executor.migrate([self.before])
        old = executor.loader.project_state([self.before]).apps
        try:
            user = old.get_model("game", "User").objects.create(
                email="migration-capsules@example.invalid", nickname="MigrationPlayer"
            )
            wallet = old.get_model("game", "Wallet").objects.create(
                user=user, balance=12, market_balance=10
            )
            Creature = old.get_model("game", "Creature")
            creature = Creature.objects.first() or Creature.objects.create(
                slug="migration-lumen",
                name="Migration Lumen",
                rarity="common",
                description="Test",
                number=101,
            )
            offer = old.get_model("game", "DailyOffer").objects.create(
                day=timezone.localdate(), creature=creature, price=3
            )
            purchase = old.get_model("game", "ShopPurchase").objects.create(user=user, offer=offer)
            draw = old.get_model("game", "Draw").objects.create(
                user=user, request_id=uuid.uuid4(), creature=creature, was_new=True
            )
            sale = old.get_model("game", "FixedSale").objects.create(
                seller=user, creature=creature, price=3
            )
            note = old.get_model("game", "Notification").objects.create(
                user=user, message="Échange", event_key="legacy", destination="/marche/#echanges"
            )
            executor = MigrationExecutor(connection)
            executor.migrate([self.after])
            current = executor.loader.project_state([self.after]).apps
            self.assertEqual(
                current.get_model("game", "DailyOffer").objects.get(pk=offer.pk).rarity,
                creature.rarity,
            )
            self.assertEqual(
                current.get_model("game", "ShopPurchase").objects.get(pk=purchase.pk).offer_id,
                offer.pk,
            )
            self.assertEqual(
                current.get_model("game", "Draw").objects.get(pk=draw.pk).capsule_type, "classic"
            )
            self.assertEqual(
                current.get_model("game", "FixedSale").objects.get(pk=sale.pk).status, "cancelled"
            )
            self.assertEqual(
                current.get_model("game", "Notification").objects.get(pk=note.pk).destination,
                "/echanges/#echanges",
            )
            saved = current.get_model("game", "Wallet").objects.get(pk=wallet.pk)
            self.assertEqual((saved.balance, saved.market_balance), (12, 10))
            # The previous Draw model can still insert using the database default.
            previous_draw = old.get_model("game", "Draw").objects.create(
                user=user, request_id=uuid.uuid4(), creature=creature, was_new=False
            )
            self.assertEqual(
                current.get_model("game", "Draw").objects.get(pk=previous_draw.pk).capsule_type,
                "classic",
            )
        finally:
            MigrationExecutor(connection).migrate(
                MigrationExecutor(connection).loader.graph.leaf_nodes()
            )
