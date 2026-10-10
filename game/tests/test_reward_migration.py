import uuid

from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase
from django.utils import timezone


class RewardMigrationTests(TransactionTestCase):
    def test_pity_history_and_legacy_reward_preserved(self):
        before = ("game", "0014_capsule_rewards_daily_shop")
        after = ("game", "0015_weekly_streak_pity_quick_sales")
        executor = MigrationExecutor(connection)
        executor.migrate([before])
        old = executor.loader.project_state([before]).apps
        try:
            User = old.get_model("game", "User")
            Creature = old.get_model("game", "Creature")
            Draw = old.get_model("game", "Draw")
            common, _ = Creature.objects.get_or_create(
                slug="migration-common",
                defaults={
                    "name": "Common",
                    "rarity": "common",
                    "number": 101,
                    "description": "Test",
                },
            )
            epic, _ = Creature.objects.get_or_create(
                slug="migration-epic",
                defaults={"name": "Epic", "rarity": "epic", "number": 102, "description": "Test"},
            )
            users = [
                User.objects.create(email=f"pity-migration-{i}@example.invalid") for i in range(3)
            ]
            for user, misses in zip(users, [0, 5, 35], strict=True):
                Draw.objects.create(user=user, creature=epic, request_id=uuid.uuid4(), was_new=True)
                Draw.objects.bulk_create(
                    [
                        Draw(user=user, creature=common, request_id=uuid.uuid4(), was_new=False)
                        for _ in range(misses)
                    ]
                )
                Draw.objects.create(
                    user=user,
                    creature=epic,
                    request_id=uuid.uuid4(),
                    was_new=False,
                    capsule_type="epic",
                )
            reward = old.get_model("game", "DailyReward").objects.create(
                user=users[0], day=timezone.localdate(), kind="rare"
            )
            executor = MigrationExecutor(connection)
            executor.migrate([after])
            current = executor.loader.project_state([after]).apps
            for user, expected in zip(users, [0, 5, 29], strict=True):
                self.assertEqual(
                    current.get_model("game", "ClassicPity").objects.get(user_id=user.pk).misses,
                    expected,
                )
            saved = current.get_model("game", "DailyReward").objects.get(pk=reward.pk)
            self.assertEqual((saved.kind, saved.amount, saved.cycle_day), ("rare", 1, 0))
        finally:
            executor = MigrationExecutor(connection)
            executor.migrate(executor.loader.graph.leaf_nodes())
