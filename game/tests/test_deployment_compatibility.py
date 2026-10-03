from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase

from game.models import Creature, OwnedCreature

from .helpers import make_user, seed_catalog


class DeploymentCompatibilityTests(TransactionTestCase):
    def test_previous_model_can_create_creature_after_schema_upgrade(self):
        seed_catalog()
        user = make_user()
        creature = Creature.objects.get(slug="mousse")
        previous_apps = (
            MigrationExecutor(connection)
            .loader.project_state([("game", "0003_more_creatures")])
            .apps
        )
        PreviousOwnedCreature = previous_apps.get_model("game", "OwnedCreature")

        owned, created = PreviousOwnedCreature.objects.get_or_create(
            user_id=user.pk, creature_id=creature.pk
        )

        self.assertTrue(created)
        self.assertEqual(OwnedCreature.objects.get(pk=owned.pk).appearance, "natural")
        self.assertEqual(OwnedCreature.objects.get(pk=owned.pk).count, 1)
        self.assertEqual(user.wallet.balance, 10)
