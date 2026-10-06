import uuid
from importlib import import_module

from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase


class CatalogMigrationTests(TransactionTestCase):
    def test_100_species_preserve_refuge_inventory_and_existing_numbers(self):
        previous = [("game", "0006_user_analytics_consent")]
        current = MigrationExecutor(connection).loader.graph.leaf_nodes("game")
        try:
            executor = MigrationExecutor(connection)
            executor.migrate(previous)
            apps = executor.loader.project_state(previous).apps
            Creature = apps.get_model("game", "Creature")
            Creature.objects.filter(number__gt=40).delete()
            for module in ("0002_catalog", "0003_more_creatures"):
                for entry in import_module(f"game.migrations.{module}").CREATURES:
                    Creature.objects.get_or_create(slug=entry["slug"], defaults=entry)
            original = list(
                Creature.objects.order_by("number").values_list("pk", "slug", "number", "rarity")
            )
            user = apps.get_model("game", "User").objects.create(email="preserve@example.invalid")
            owned = apps.get_model("game", "OwnedCreature").objects.create(
                user=user, creature_id=original[0][0], count=4, appearance="starlight"
            )
            refuge = apps.get_model("game", "Refuge").objects.create(user=user, name="Mon jardin")
            apps.get_model("game", "RefugeSlot").objects.create(
                refuge=refuge, companion=owned, position=2
            )
            MigrationExecutor(connection).migrate(current)
            apps = MigrationExecutor(connection).loader.project_state(current).apps
            Creature = apps.get_model("game", "Creature")
            self.assertEqual(Creature.objects.count(), 100)
            self.assertEqual(
                list(
                    Creature.objects.filter(number__lte=40)
                    .order_by("number")
                    .values_list("pk", "slug", "number", "rarity")
                ),
                original,
            )
            updated = apps.get_model("game", "OwnedCreature").objects.get(pk=owned.pk)
            self.assertEqual((updated.count, updated.appearance), (4, "starlight"))
            self.assertEqual(
                apps.get_model("game", "RefugeSlot")
                .objects.get(refuge_id=refuge.pk, position=2)
                .companion_id,
                owned.pk,
            )
        finally:
            MigrationExecutor(connection).migrate(current)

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
