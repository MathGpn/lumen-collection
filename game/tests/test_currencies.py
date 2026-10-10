import io
import uuid
from datetime import date, timedelta
from unittest.mock import patch

from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from game import market
from game.models import Auction, Creature, CreditMovement, DailyOffer, OwnedCreature, Wallet
from game.services import (
    DAILY_CHALLENGES,
    GameError,
    claim_daily,
    claim_daily_challenge,
    claim_market_mission,
    daily_challenge,
    perform_draw,
)
from game.social import record_social

from .helpers import grant_market_daily, make_user, seed_catalog


class CurrencyTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        seed_catalog()
        cls.user = make_user()
        cls.other = make_user("other-currency@example.invalid")
        cls.creature = Creature.objects.get(slug="mousse")

    def setUp(self):
        self.daily_roll = patch("game.services.secrets.randbelow", return_value=99)
        self.daily_roll.start()
        self.addCleanup(self.daily_roll.stop)

    def wallet(self):
        return Wallet.objects.get(user=self.user)

    def test_connection_and_return_grant_ten_once_without_consuming_capsules(self):
        self.assertEqual(self.wallet().market_balance, 0)
        self.client.force_login(self.user)
        self.assertEqual(self.wallet().market_balance, 10)
        self.client.get(reverse("marketplace"))
        self.client.get(reverse("play"))
        self.client.force_login(self.user)
        self.assertEqual((self.wallet().balance, self.wallet().market_balance), (10, 10))
        self.assertEqual(CreditMovement.objects.filter(currency="market", kind="daily").count(), 1)
        tomorrow = timezone.localdate() + timedelta(days=1)
        with patch("game.services.timezone.localdate", return_value=tomorrow):
            self.client.get(reverse("play"))
            self.client.get(reverse("play"))
        self.assertEqual(self.wallet().market_balance, 25)
        call_command("audit_credits", stdout=io.StringIO())

    def test_unverified_account_receives_no_market_credit_until_verified(self):
        user = make_user("unverified-market@example.invalid", verified=False)
        self.client.force_login(user)
        self.client.get(reverse("play"))
        self.assertEqual(Wallet.objects.get(user=user).market_balance, 0)
        user.email_verified = True
        user.save(update_fields=["email_verified"])
        self.client.get(reverse("play"))
        self.assertEqual(Wallet.objects.get(user=user).market_balance, 10)

    def test_capsule_and_market_daily_grants_can_coexist(self):
        self.assertTrue(grant_market_daily(self.user))
        self.assertFalse(grant_market_daily(self.user))
        self.assertTrue(claim_daily(self.user)[0])
        self.assertFalse(claim_daily(self.user)[0])
        self.assertEqual((self.wallet().balance, self.wallet().market_balance), (15, 10))
        call_command("audit_credits", stdout=io.StringIO())

    def test_market_cannot_spend_capsule_balance(self):
        offer = DailyOffer.objects.create(day=timezone.localdate(), creature=self.creature, price=3)
        with self.assertRaises(GameError):
            market.buy_daily_offer(self.user, offer.pk)
        self.assertEqual(self.wallet().balance, 10)

    def test_capsules_cannot_spend_market_balance(self):
        grant_market_daily(self.user)
        for _ in range(10):
            perform_draw(self.user, uuid.uuid4())
        with self.assertRaises(GameError):
            perform_draw(self.user, uuid.uuid4())
        self.assertEqual((self.wallet().balance, self.wallet().market_balance), (0, 10))

    def test_purchase_preserves_capsule_balance_and_market_ledger(self):
        grant_market_daily(self.user)
        offer = DailyOffer.objects.create(day=timezone.localdate(), creature=self.creature, price=3)
        market.buy_daily_offer(self.user, offer.pk)
        self.assertEqual((self.wallet().balance, self.wallet().market_balance), (10, 7))
        self.assertEqual(CreditMovement.objects.get(kind="shop").currency, "market")
        call_command("audit_credits", stdout=io.StringIO())

    def test_rotating_missions_are_distinct_and_require_manual_claim(self):
        for day in range(4):
            today = date(2026, 10, 6) + timedelta(days=day)
            capsule = daily_challenge(self.user, today)
            mission = daily_challenge(self.user, today, market=True)
            self.assertNotEqual(capsule["kind"], mission["kind"])
            self.assertEqual(mission["reward"], 5)
        with patch("game.services.challenge_definition", return_value=DAILY_CHALLENGES[2]):
            with self.assertRaises(GameError):
                claim_market_mission(self.user)
            record_social(self.user, self.other.pk, "encourage")
            self.assertEqual(self.wallet().market_balance, 0)
            self.assertTrue(claim_market_mission(self.user))
            self.assertFalse(claim_market_mission(self.user))
            self.assertTrue(claim_daily_challenge(self.user)[0])
            self.assertEqual((self.wallet().balance, self.wallet().market_balance), (12, 5))
        call_command("audit_credits", stdout=io.StringIO())

    def test_mission_action_does_not_carry_over_to_tomorrow(self):
        with patch("game.services.challenge_definition", return_value=DAILY_CHALLENGES[2]):
            record_social(self.user, self.other.pk, "encourage")
            tomorrow = timezone.localdate() + timedelta(days=1)
            with patch("game.services.timezone.localdate", return_value=tomorrow):
                with self.assertRaises(GameError):
                    claim_market_mission(self.user)

    def test_mission_reward_is_post_only_and_requires_csrf(self):
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(reverse("market_mission_reward")).status_code, 405)
        csrf = Client(enforce_csrf_checks=True)
        csrf.force_login(self.user)
        self.assertEqual(csrf.post(reverse("market_mission_reward")).status_code, 403)

    def test_database_rejects_wrong_currency_and_duplicate_daily_grant(self):
        for kind, currency, amount in [("shop", "capsule", -3), ("daily", "market", 5)]:
            with self.assertRaises(IntegrityError), transaction.atomic():
                CreditMovement.objects.create(
                    wallet=self.wallet(),
                    kind=kind,
                    currency=currency,
                    amount=amount,
                    reference="test",
                    grant_date=timezone.localdate(),
                )
        grant_market_daily(self.user)
        with self.assertRaises(IntegrityError), transaction.atomic():
            CreditMovement.objects.create(
                wallet=self.wallet(),
                kind="daily",
                currency="market",
                amount=10,
                grant_date=timezone.localdate(),
            )

    def test_history_is_global_paginated_and_omits_active_auctions_and_emails(self):
        OwnedCreature.objects.create(user=self.other, creature=self.creature, count=2)
        active = market.create_auction(self.other, self.creature.pk, 3)
        for _ in range(21):
            Auction.objects.create(
                seller=self.other,
                creature=self.creature,
                starting_price=3,
                status="expired",
                ends_at=timezone.now() - timedelta(days=1),
            )
        self.client.force_login(self.user)
        response = self.client.get(reverse("auctions"))
        self.assertContains(response, "Historique des enchères.")
        self.assertNotContains(response, self.other.email)
        self.assertEqual(response.context["auction_history"].paginator.count, 21)
        self.assertNotIn(active, response.context["auction_history"])
        self.assertEqual(len(response.context["auction_history"]), 20)
        response = self.client.get(reverse("auctions"), {"history_page": 2})
        self.assertEqual(len(response.context["auction_history"]), 1)
