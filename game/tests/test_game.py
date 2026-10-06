import uuid
from collections import Counter
from datetime import datetime
from datetime import timezone as dt_timezone
from unittest.mock import patch

from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.test import TestCase

from game.models import Creature, CreditMovement, Draw, OwnedCreature, Wallet
from game.services import EmailNotVerified, GameError, choose_creature, claim_daily, perform_draw

from .helpers import make_user, seed_catalog


class GameTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        seed_catalog()
        cls.user = make_user()
        cls.creature = Creature.objects.get(slug="mousse")

    def test_welcome_balance_matches_single_ledger_entry(self):
        self.assertEqual(self.user.wallet.balance, 10)
        self.assertEqual(
            CreditMovement.objects.filter(wallet=self.user.wallet, kind="welcome").count(), 1
        )
        self.assertEqual(
            CreditMovement.objects.filter(wallet=self.user.wallet).aggregate(n=Sum("amount"))["n"],
            10,
        )

    def test_email_unique_case_insensitively(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            make_user("EXPLORATEUR@EXAMPLE.COM")

    def test_welcome_creation_failure_rolls_back_account(self):
        with patch("game.models.CreditMovement.objects.create", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                make_user("failed@example.com")
        from game.models import User

        self.assertFalse(User.objects.filter(email="failed@example.com").exists())

    def test_weighted_rarity_boundaries(self):
        for value, rarity in [
            (0, "common"),
            (599, "common"),
            (600, "uncommon"),
            (839, "uncommon"),
            (840, "rare"),
            (939, "rare"),
            (940, "epic"),
            (979, "epic"),
            (980, "legendary"),
            (994, "legendary"),
            (995, "superlegend"),
            (999, "superlegend"),
        ]:
            with (
                self.subTest(roll=value),
                patch("game.services.secrets.randbelow", return_value=value),
            ):
                self.assertEqual(choose_creature().rarity, rarity)

    def test_exact_weights_and_uniform_candidate_selection(self):
        counts = Counter()
        for roll in range(1000):
            with (
                patch("game.services.secrets.randbelow", return_value=roll),
                patch(
                    "game.services.secrets.choice", side_effect=lambda values: values[0]
                ) as choice,
            ):
                creature = choose_creature()
                counts[creature.rarity] += 1
                candidates = choice.call_args.args[0]
                self.assertEqual(
                    {c.pk for c in candidates},
                    set(
                        Creature.objects.filter(rarity=creature.rarity).values_list("pk", flat=True)
                    ),
                )
        self.assertEqual(
            counts,
            {
                "common": 600,
                "uncommon": 240,
                "rare": 100,
                "epic": 40,
                "legendary": 15,
                "superlegend": 5,
            },
        )

    def test_missing_catalog_does_not_debit(self):
        Creature.objects.filter(rarity="legendary").delete()
        with (
            patch("game.services.secrets.randbelow", return_value=980),
            self.assertRaises(GameError),
        ):
            perform_draw(self.user, uuid.uuid4())
        self.assertEqual(Wallet.objects.get(user=self.user).balance, 10)
        self.assertFalse(Draw.objects.exists())

    def test_draw_debit_collection_and_replay(self):
        request_id = uuid.uuid4()
        with patch("game.services.choose_creature", return_value=self.creature):
            original, balance = perform_draw(self.user, request_id)
            repeated, balance2 = perform_draw(self.user, request_id)
        self.assertEqual(original.pk, repeated.pk)
        self.assertEqual((balance, balance2), (9, 9))
        self.assertTrue(original.was_new)
        self.assertEqual(Draw.objects.count(), 1)
        self.assertEqual(OwnedCreature.objects.get(user=self.user).count, 1)
        self.assertEqual(CreditMovement.objects.filter(kind="draw").count(), 1)

    def test_replay_still_works_when_balance_zero(self):
        Wallet.objects.filter(user=self.user).update(balance=1)
        request_id = uuid.uuid4()
        original, _ = perform_draw(self.user, request_id)
        repeated, balance = perform_draw(self.user, request_id)
        self.assertEqual(original.pk, repeated.pk)
        self.assertEqual(balance, 0)

    def test_request_ids_are_scoped_to_user(self):
        other = make_user("other@example.com")
        request_id = uuid.uuid4()
        first, _ = perform_draw(self.user, request_id)
        second, _ = perform_draw(other, request_id)
        self.assertNotEqual(first.pk, second.pk)

    def test_duplicate_keeps_copies(self):
        with patch("game.services.choose_creature", return_value=self.creature):
            perform_draw(self.user, uuid.uuid4())
            second, balance = perform_draw(self.user, uuid.uuid4())
        self.assertFalse(second.was_new)
        self.assertEqual(balance, 8)
        self.assertEqual(OwnedCreature.objects.get(user=self.user).count, 2)

    def test_empty_wallet_rejects_draw(self):
        Wallet.objects.filter(user=self.user).update(balance=0)
        with self.assertRaises(GameError):
            perform_draw(self.user, uuid.uuid4())
        self.assertFalse(Draw.objects.exists())
        self.assertFalse(OwnedCreature.objects.exists())

    def test_failed_ledger_write_rolls_back_entire_draw(self):
        with patch("game.services.CreditMovement.objects.create", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                perform_draw(self.user, uuid.uuid4())
        self.assertEqual(Wallet.objects.get(user=self.user).balance, 10)
        self.assertFalse(Draw.objects.exists())
        self.assertFalse(OwnedCreature.objects.exists())

    def test_daily_grants_once_and_no_missed_day_backfill(self):
        for time, granted, balance in [
            (datetime(2026, 9, 1, 12, tzinfo=dt_timezone.utc), True, 15),
            (datetime(2026, 9, 1, 13, tzinfo=dt_timezone.utc), False, 15),
            (datetime(2026, 9, 9, 12, tzinfo=dt_timezone.utc), True, 20),
        ]:
            with patch("django.utils.timezone.now", return_value=time):
                self.assertEqual(claim_daily(self.user), (granted, balance))
        self.assertEqual(CreditMovement.objects.filter(kind="daily").count(), 2)

    def test_paris_midnight_and_autumn_dst(self):
        for time, granted, balance in [
            (datetime(2026, 10, 24, 21, 59, tzinfo=dt_timezone.utc), True, 15),
            (datetime(2026, 10, 24, 22, 0, tzinfo=dt_timezone.utc), True, 20),
            (datetime(2026, 10, 25, 1, 30, tzinfo=dt_timezone.utc), False, 20),
            (datetime(2026, 10, 25, 22, 59, tzinfo=dt_timezone.utc), False, 20),
            (datetime(2026, 10, 25, 23, 0, tzinfo=dt_timezone.utc), True, 25),
        ]:
            with patch("django.utils.timezone.now", return_value=time):
                self.assertEqual(claim_daily(self.user), (granted, balance))

    def test_spring_dst_bonus_only_once_per_calendar_day(self):
        for time, expected in [
            (datetime(2026, 3, 28, 23, 0, tzinfo=dt_timezone.utc), (True, 15)),
            (datetime(2026, 3, 29, 1, 30, tzinfo=dt_timezone.utc), (False, 15)),
            (datetime(2026, 3, 29, 22, 0, tzinfo=dt_timezone.utc), (True, 20)),
        ]:
            with patch("django.utils.timezone.now", return_value=time):
                self.assertEqual(claim_daily(self.user), expected)

    def test_unverified_cannot_draw_or_claim(self):
        user = make_user("pending@example.com", verified=False)
        for operation in [lambda: perform_draw(user, uuid.uuid4()), lambda: claim_daily(user)]:
            with self.assertRaises(EmailNotVerified):
                operation()
        self.assertEqual(user.wallet.balance, 10)

    def test_inactive_or_deleted_account_rejects_in_flight_game_action(self):
        from game.models import User

        User.objects.filter(pk=self.user.pk).update(is_active=False)
        with self.assertRaises(GameError):
            perform_draw(self.user, uuid.uuid4())
        self.assertEqual(Wallet.objects.get(user=self.user).balance, 10)
        user_id = self.user.pk
        User.objects.filter(pk=user_id).delete()
        with self.assertRaises(GameError):
            claim_daily(self.user)

    def test_database_prevents_invalid_credits(self):
        for amount, kind in [(20, "welcome"), (-10, "daily"), (1, "draw")]:
            with self.subTest(kind=kind), self.assertRaises(IntegrityError), transaction.atomic():
                CreditMovement.objects.create(wallet=self.user.wallet, kind=kind, amount=amount)
