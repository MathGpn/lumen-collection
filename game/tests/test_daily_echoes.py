import uuid
from datetime import datetime
from datetime import timezone as dt_timezone
from unittest.mock import patch

from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from game.gameplay import claim_objective
from game.models import Creature, CreditMovement, Discovery, Draw, OwnedCreature, User, Wallet
from game.services import (
    EmailNotVerified,
    GameError,
    claim_daily,
    claim_daily_challenge,
    daily_challenge,
    game_state,
    perform_draw,
)

from .helpers import make_user, seed_catalog


class DailyEchoesTests(TestCase):
    def setUp(self):
        from game.services import DAILY_CHALLENGES

        patcher = patch("game.services.challenge_definition", return_value=DAILY_CHALLENGES[0])
        patcher.start()
        self.addCleanup(patcher.stop)

    @classmethod
    def setUpTestData(cls):
        seed_catalog()
        cls.user = make_user()
        cls.other = make_user("listener@example.invalid")
        cls.common = Creature.objects.get(slug="mousse")
        cls.legendary = Creature.objects.get(slug="helios")
        cls.superlegend = Creature.objects.get(slug="eternite")

    def draw(self, creature=None):
        with patch("game.services.choose_creature", return_value=creature or self.common):
            return perform_draw(self.user, uuid.uuid4())

    def test_five_daily_capsules_and_two_challenge_capsules(self):
        self.assertEqual(claim_daily(self.user), (True, 15))
        self.assertEqual(claim_daily(self.user), (False, 15))
        for _ in range(3):
            self.draw()
        self.assertTrue(daily_challenge(self.user)["ready"])
        self.assertEqual(claim_daily_challenge(self.user), (True, 14))
        self.assertEqual(claim_daily_challenge(self.user), (False, 14))
        state = daily_challenge(self.user)
        self.assertTrue(state["claimed"])
        self.assertFalse(state["ready"])
        self.assertEqual(CreditMovement.objects.filter(kind="challenge").count(), 1)
        self.assertEqual(
            CreditMovement.objects.filter(wallet__user=self.user).aggregate(total=Sum("amount"))[
                "total"
            ],
            14,
        )

    def test_legacy_bonus_can_be_completed_today_once(self):
        wallet = Wallet.objects.get(user=self.user)
        old = CreditMovement.objects.create(
            wallet=wallet, kind="daily", amount=3, grant_date=timezone.localdate()
        )
        wallet.balance += 3
        wallet.save()
        self.assertTrue(game_state(self.user)["daily_available"])
        self.assertEqual(claim_daily(self.user), (True, 15))
        self.assertEqual(claim_daily(self.user), (False, 15))
        old.refresh_from_db()
        self.assertEqual(old.amount, 5)
        self.assertEqual(CreditMovement.objects.filter(kind="daily").count(), 1)

    def test_challenge_cannot_be_claimed_before_completion_or_unverified(self):
        self.draw()
        self.draw()
        with self.assertRaises(GameError):
            claim_daily_challenge(self.user)
        self.assertFalse(CreditMovement.objects.filter(kind="challenge").exists())
        self.assertEqual(Wallet.objects.get(user=self.user).balance, 8)
        pending = make_user("unverified-daily@example.invalid", verified=False)
        with self.assertRaises(EmailNotVerified):
            claim_daily_challenge(pending)

    def test_challenge_reset_at_paris_midnight_including_dst(self):
        day = datetime(2026, 10, 25, 22, 59, tzinfo=dt_timezone.utc)
        with patch("django.utils.timezone.now", return_value=day):
            for _ in range(3):
                self.draw()
            self.assertEqual(claim_daily_challenge(self.user), (True, 9))
        next_day = datetime(2026, 10, 25, 23, 0, tzinfo=dt_timezone.utc)
        with patch("django.utils.timezone.now", return_value=next_day):
            state = daily_challenge(self.user)
            self.assertEqual(state["current"], 0)
            self.assertFalse(state["claimed"])
            self.assertFalse(state["ready"])
            for _ in range(3):
                self.draw()
            self.assertEqual(claim_daily_challenge(self.user), (True, 8))
        self.assertEqual(CreditMovement.objects.filter(kind="challenge").count(), 2)

    def test_yesterday_draws_objectives_and_retries_do_not_advance_challenge(self):
        draw, _ = self.draw()
        yesterday = timezone.now() - timezone.timedelta(days=1)
        Draw.objects.filter(pk=draw.pk).update(created_at=yesterday)
        self.assertEqual(daily_challenge(self.user)["current"], 0)
        self.draw()
        draw, _ = self.draw()
        perform_draw(self.user, draw.request_id)
        claim_objective(self.user, "first_steps")
        self.assertEqual(daily_challenge(self.user)["current"], 2)

    def test_challenge_ledger_failure_rolls_back_balance(self):
        for _ in range(3):
            self.draw()
        with patch("game.services.CreditMovement.objects.create", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                claim_daily_challenge(self.user)
        self.assertEqual(Wallet.objects.get(user=self.user).balance, 7)
        self.assertTrue(daily_challenge(self.user)["ready"])

    def test_database_rejects_duplicate_or_invalid_challenge_grants(self):
        args = {
            "wallet": self.user.wallet,
            "kind": "challenge",
            "grant_date": timezone.localdate(),
            "amount": 2,
        }
        CreditMovement.objects.create(**args)
        with self.assertRaises(IntegrityError), transaction.atomic():
            CreditMovement.objects.create(**args)
        args["amount"] = 5
        args["grant_date"] += timezone.timedelta(days=1)
        with self.assertRaises(IntegrityError), transaction.atomic():
            CreditMovement.objects.create(**args)

    def test_only_first_legendary_and_superlegendary_discoveries_are_announced(self):
        self.draw()
        self.assertFalse(Discovery.objects.exists())
        draw, _ = self.draw(self.legendary)
        perform_draw(self.user, draw.request_id)
        self.draw(self.legendary)
        self.draw(self.superlegend)
        self.assertEqual(Discovery.objects.count(), 2)
        self.assertEqual(set(Discovery.objects.values_list("source", flat=True)), {"draw"})

    def test_objective_discoveries_are_never_announced(self):
        Draw.objects.bulk_create(
            [
                Draw(user=self.user, creature=self.common, request_id=uuid.uuid4(), was_new=False)
                for _ in range(40)
            ]
        )
        claim_objective(self.user, "sunrise")
        claim_objective(self.user, "sunrise")
        self.assertFalse(Discovery.objects.exists())
        other_owned = OwnedCreature.objects.create(user=self.other, creature=self.legendary)
        Draw.objects.bulk_create(
            [
                Draw(user=self.other, creature=self.common, request_id=uuid.uuid4(), was_new=False)
                for _ in range(40)
            ]
        )
        claim_objective(self.other, "sunrise")
        self.assertFalse(Discovery.objects.filter(companion=other_owned).exists())

    def test_failed_draw_does_not_broadcast_a_discovery(self):
        with (
            patch("game.services.choose_creature", return_value=self.legendary),
            patch("game.services.CreditMovement.objects.create", side_effect=RuntimeError),
        ):
            with self.assertRaises(RuntimeError):
                perform_draw(self.user, uuid.uuid4())
        self.assertFalse(Discovery.objects.exists())
        self.assertFalse(OwnedCreature.objects.exists())

    def test_broadcast_reaches_other_users_but_not_its_author(self):
        self.draw(self.superlegend)
        self.client.force_login(self.other)
        response = self.client.get(reverse("discovery_updates"), {"after": 0})
        data = response.json()
        self.assertEqual(data["events"][0]["name"], "Éternité")
        self.assertNotContains(response, self.user.email)
        self.assertEqual(
            self.client.get(reverse("discovery_updates"), {"after": data["cursor"]}).json()[
                "events"
            ],
            [],
        )
        self.client.force_login(self.user)
        own = self.client.get(reverse("discovery_updates"), {"after": 0}).json()
        self.assertEqual(own["events"], [])
        self.assertEqual(own["cursor"], data["cursor"])

    def test_feed_visible_to_every_player_and_removed_on_account_deletion(self):
        self.draw(self.legendary)
        self.client.force_login(self.other)
        response = self.client.get(reverse("echoes"))
        self.assertContains(response, "Hélios")
        self.assertNotContains(response, self.user.email)
        User.objects.filter(pk=self.user.pk).update(is_active=False)
        self.assertEqual(len(self.client.get(reverse("echoes")).context["page"]), 0)
        self.user.delete()
        self.assertFalse(Discovery.objects.exists())

    def test_endpoints_require_login_and_challenge_post_is_csrf_protected(self):
        for name in ("echoes", "discovery_updates", "challenge_reward"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 302)
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(reverse("challenge_reward")).status_code, 405)
        for cursor in ("x", "-1", "9223372036854775808"):
            self.assertEqual(
                self.client.get(reverse("discovery_updates"), {"after": cursor}).status_code, 400
            )
        csrf = Client(enforce_csrf_checks=True)
        csrf.force_login(self.user)
        self.assertEqual(csrf.post(reverse("challenge_reward")).status_code, 403)
