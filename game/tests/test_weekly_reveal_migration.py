import uuid

from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase
from django.utils import timezone


class WeeklyRevealMigrationTests(TransactionTestCase):
    def test_existing_openings_are_completed_and_new_openings_start_at_zero(self):
        before = ("game", "0015_weekly_streak_pity_quick_sales")
        after = ("game", "0016_weekly_reveal_progress")
        executor = MigrationExecutor(connection)
        executor.migrate([before])
        old = executor.loader.project_state([before]).apps
        try:
            user = old.get_model("game", "User").objects.create(
                email="weekly-migration@example.invalid"
            )
            opening = old.get_model("game", "WeeklyOpening").objects.create(
                user=user, week=timezone.localdate(), request_id=uuid.uuid4()
            )
            executor = MigrationExecutor(connection)
            executor.migrate([after])
            current = executor.loader.project_state([after]).apps
            WeeklyOpening = current.get_model("game", "WeeklyOpening")
            self.assertEqual(WeeklyOpening.objects.get(pk=opening.pk).revealed_count, 5)
            fresh = WeeklyOpening.objects.create(
                user_id=user.pk,
                week=timezone.localdate() + timezone.timedelta(days=7),
                request_id=uuid.uuid4(),
            )
            self.assertEqual(fresh.revealed_count, 0)
        finally:
            executor = MigrationExecutor(connection)
            executor.migrate(executor.loader.graph.leaf_nodes())
