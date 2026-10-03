import uuid
from importlib import import_module

from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase


class CatalogMigrationTests(TransactionTestCase):
    def test_expanding_catalog_preserves_existing_inventory_and_credits(self):
        previous = [("game", "0002_catalog")]
        latest = [("game", "0003_more_creatures")]
        current = MigrationExecutor(connection).loader.graph.leaf_nodes("game")
        try:
            executor = MigrationExecutor(connection)
            executor.migrate(previous)
            apps = executor.loader.project_state(previous).apps
            Creature = apps.get_model("game", "Creature")
            Creature.objects.filter(number__gt=20).delete()
            for entry in import_module("game.migrations.0002_catalog").CREATURES:
                Creature.objects.get_or_create(slug=entry["slug"], defaults=entry)
            creature = Creature.objects.get(slug="mousse")
            user = apps.get_model("game", "User").objects.create(email="migration@example.invalid")
            wallet = apps.get_model("game", "Wallet").objects.create(user=user, balance=9)
            draw = apps.get_model("game", "Draw").objects.create(
                user=user,
                creature=creature,
                request_id=uuid.uuid4(),
                was_new=True,
            )
            owned = apps.get_model("game", "OwnedCreature").objects.create(
                user=user,
                creature=creature,
                count=2,
            )
            Movement = apps.get_model("game", "CreditMovement")
            Movement.objects.create(wallet=wallet, kind="welcome", amount=10)
            Movement.objects.create(wallet=wallet, kind="draw", amount=-1, draw=draw)
            executor = MigrationExecutor(connection)
            executor.migrate(latest)
            apps = executor.loader.project_state(latest).apps
            self.assertEqual(apps.get_model("game", "Creature").objects.count(), 40)
            self.assertEqual(
                apps.get_model("game", "Creature").objects.get(pk=creature.pk).slug, "mousse"
            )
            self.assertEqual(
                apps.get_model("game", "OwnedCreature").objects.get(pk=owned.pk).count, 2
            )
            self.assertEqual(apps.get_model("game", "Wallet").objects.get(pk=wallet.pk).balance, 9)
            self.assertEqual(
                apps.get_model("game", "Draw").objects.get(pk=draw.pk).creature_id, creature.pk
            )
        finally:
            MigrationExecutor(connection).migrate(current)
        current_apps = MigrationExecutor(connection).loader.project_state(current).apps
        self.assertEqual(
            current_apps.get_model("game", "OwnedCreature").objects.get(pk=owned.pk).appearance,
            "natural",
        )
        self.assertEqual(current_apps.get_model("game", "ObjectiveClaim").objects.count(), 0)
        self.assertEqual(current_apps.get_model("game", "Refuge").objects.count(), 0)
