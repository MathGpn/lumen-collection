import io
import uuid
from datetime import datetime, timedelta
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.core.management import call_command
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from game import market
from game.capsules import CAPSULE_WEIGHTS
from game.gameplay import claim_objective, objective_cards
from game.models import CapsuleInventory, CapsulePurchase, CreditMovement, DailyReward, Draw, Wallet
from game.releases import load_releases
from game.services import GameError, buy_capsule, choose_creature, grant_market_daily, perform_draw

from .helpers import make_user, seed_catalog


class CapsuleTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        seed_catalog()
        cls.user = make_user("capsules@example.invalid")

    def fund(self, amount=250):
        wallet = Wallet.objects.get(user=self.user)
        wallet.market_balance = amount
        wallet.save(update_fields=["market_balance"])
        CreditMovement.objects.create(
            wallet=wallet, currency="market", kind="sale", amount=amount, reference="test-funding"
        )

    def test_every_probability_boundary_and_total(self):
        rarities = ("common", "uncommon", "rare", "epic", "legendary", "superlegend")
        for kind, weights in CAPSULE_WEIGHTS.items():
            self.assertEqual(sum(weights), 100)
            threshold = 0
            for rarity, weight in zip(rarities, weights, strict=True):
                width = round(weight * 10)
                if width:
                    for roll in (threshold, threshold + width - 1):
                        with (
                            self.subTest(kind=kind, roll=roll),
                            patch("game.services.secrets.randbelow", return_value=roll),
                        ):
                            self.assertEqual(choose_creature(kind).rarity, rarity)
                threshold += width
        with self.assertRaises(GameError):
            choose_creature("unknown")

    def test_purchase_and_premium_draw_are_once_and_preserve_shards(self):
        self.fund()
        token = uuid.uuid4()
        purchase, created = buy_capsule(self.user, "rare", token)
        self.assertTrue(created)
        self.assertEqual(buy_capsule(self.user, "rare", token), (purchase, False))
        self.assertEqual(CapsulePurchase.objects.count(), 1)
        self.assertEqual(CapsuleInventory.objects.get(user=self.user).quantity, 1)
        draw_token = uuid.uuid4()
        draw, _ = perform_draw(self.user, draw_token, "rare")
        self.assertEqual(perform_draw(self.user, draw_token, "rare")[0].pk, draw.pk)
        self.assertEqual(draw.capsule_type, "rare")
        self.assertEqual(CapsuleInventory.objects.get(user=self.user).quantity, 0)
        wallet = Wallet.objects.get(user=self.user)
        self.assertEqual((wallet.balance, wallet.market_balance), (10, 230))
        self.assertFalse(CreditMovement.objects.filter(kind="draw").exists())
        with self.assertRaises(GameError):
            perform_draw(self.user, uuid.uuid4(), "rare")
        call_command("audit_credits", stdout=io.StringIO())

    def test_distinct_purchase_ids_allow_repeated_purchases(self):
        self.fund()
        for _ in range(2):
            buy_capsule(self.user, "epic", uuid.uuid4())
        self.assertEqual(CapsuleInventory.objects.get(user=self.user).quantity, 2)
        self.assertEqual(Wallet.objects.get(user=self.user).market_balance, 130)

    def test_bad_type_insufficient_funds_and_unverified_accounts(self):
        for kind in ("rare", "classic", "unknown"):
            with self.assertRaises(GameError):
                buy_capsule(self.user, kind, uuid.uuid4())
        self.fund()
        unverified = make_user("capsule-unverified@example.invalid", verified=False)
        with self.assertRaises(GameError):
            buy_capsule(unverified, "rare", uuid.uuid4())
        with self.assertRaises(GameError):
            perform_draw(self.user, uuid.uuid4(), "unknown")
        self.assertFalse(CapsulePurchase.objects.exists())

    def test_purchase_and_draw_failures_restore_all_balances(self):
        self.fund()
        with patch(
            "game.services.CapsuleInventory.objects.get_or_create", side_effect=RuntimeError
        ):
            with self.assertRaises(RuntimeError):
                buy_capsule(self.user, "rare", uuid.uuid4())
        self.assertEqual(Wallet.objects.get(user=self.user).market_balance, 250)
        self.assertFalse(CapsulePurchase.objects.exists())
        buy_capsule(self.user, "rare", uuid.uuid4())
        with patch("game.services.Draw.objects.create", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                perform_draw(self.user, uuid.uuid4(), "rare")
        self.assertEqual(CapsuleInventory.objects.get(user=self.user).quantity, 1)
        self.assertFalse(self.user.collection.exists())
        call_command("audit_credits", stdout=io.StringIO())

    def test_new_objectives_count_all_capsules_and_are_claimed_once(self):
        Draw.objects.bulk_create(
            [
                Draw(
                    user=self.user,
                    request_id=uuid.uuid4(),
                    creature=market.Creature.objects.first(),
                    was_new=False,
                    capsule_type="rare",
                )
                for _ in range(300)
            ]
        )
        for code, slug in (
            ("eclipse_75", "eclipse"),
            ("artemis_150", "artemis"),
            ("eternity_300", "eternite"),
        ):
            claim, created = claim_objective(self.user, code)
            self.assertTrue(created)
            self.assertEqual(claim.creature.slug, slug)
            self.assertFalse(claim_objective(self.user, code)[1])
        self.assertEqual(len(objective_cards(self.user)), 6)

    def test_premium_inventory_remains_usable_without_shards(self):
        CapsuleInventory.objects.create(user=self.user, capsule_type="rare", quantity=1)
        Wallet.objects.filter(user=self.user).update(balance=0)
        with patch("game.services.secrets.randbelow", return_value=99):
            self.client.force_login(self.user)
        response = self.client.get(reverse("play"))
        self.assertEqual(response.context["capsules_available"], 1)
        self.assertNotIn("Prochain bonus", response.context["draw_message"])
        response = self.client.post(
            reverse("draw"), {"request_id": str(uuid.uuid4()), "capsule_type": "rare"}
        )
        self.assertRedirects(response, reverse("play"))
        self.assertEqual(Draw.objects.get(user=self.user).capsule_type, "rare")
        self.assertContains(self.client.get(reverse("history")), "Capsule Rare")

    def test_purchase_route_and_json_draw(self):
        self.fund()
        with patch("game.services.secrets.randbelow", return_value=99):
            self.client.force_login(self.user)
        url = reverse("capsule_buy", args=["rare"])
        self.assertEqual(self.client.get(url).status_code, 405)
        csrf = Client(enforce_csrf_checks=True)
        csrf.force_login(self.user)
        self.assertEqual(csrf.post(url).status_code, 403)
        self.client.post(url, {"request_id": str(uuid.uuid4())})
        response = self.client.post(
            reverse("draw"),
            {"request_id": str(uuid.uuid4()), "capsule_type": "rare"},
            HTTP_ACCEPT="application/json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["capsule_type"], "rare")
        self.assertEqual(response.json()["capsule_inventory"]["rare"], 0)


class DailyRewardTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        seed_catalog()
        cls.user = make_user("daily-gift@example.invalid")

    def test_first_connection_always_grants_ten_credits(self):
        self.assertTrue(grant_market_daily(self.user))
        self.assertFalse(grant_market_daily(self.user))
        reward = DailyReward.objects.get(user=self.user)
        self.assertEqual((reward.kind, reward.amount, reward.cycle_day), ("credits", 10, 1))
        self.assertEqual(Wallet.objects.get(user=self.user).market_balance, 10)
        call_command("audit_credits", stdout=io.StringIO())

    def test_legacy_daily_credit_is_preserved_without_second_reward(self):
        wallet = Wallet.objects.get(user=self.user)
        wallet.market_balance = 10
        wallet.save()
        CreditMovement.objects.create(
            wallet=wallet,
            currency="market",
            kind="daily",
            amount=10,
            grant_date=timezone.localdate(),
        )
        with patch("game.services.secrets.randbelow") as random:
            self.assertFalse(grant_market_daily(self.user))
            random.assert_not_called()
        self.assertIsNotNone(DailyReward.objects.get(user=self.user).revealed_at)
        self.assertFalse(CapsuleInventory.objects.exists())

    def test_background_visit_preserves_pending_reveal_and_ack_requires_owner(self):
        with patch("game.services.secrets.randbelow", return_value=0):
            self.client.force_login(self.user)
        self.client.get(reverse("notification_updates"))
        reward = DailyReward.objects.get(user=self.user)
        self.assertIsNone(reward.revealed_at)
        response = self.client.get(reverse("play"))
        self.assertContains(response, "Tu as gagné 10 crédits !")
        url = reverse("daily_reward_reveal", args=[reward.pk])
        self.assertEqual(self.client.get(url).status_code, 405)
        self.client.post(url)
        self.assertNotContains(self.client.get(reverse("play")), 'id="daily-reward"')
        other = make_user("daily-other@example.invalid")
        self.client.force_login(other)
        self.assertFalse(self.client.post(url, HTTP_ACCEPT="application/json").json()["revealed"])
        self.assertFalse(CapsuleInventory.objects.filter(user=self.user).exists())

    def test_reward_resets_at_paris_midnight(self):
        before = datetime(2026, 10, 10, 23, 59, tzinfo=ZoneInfo("Europe/Paris"))
        with patch("game.services.secrets.randbelow", return_value=20):
            with patch("django.utils.timezone.now", return_value=before):
                grant_market_daily(self.user)
            with patch("django.utils.timezone.now", return_value=before + timedelta(minutes=2)):
                grant_market_daily(self.user)
        self.assertEqual(DailyReward.objects.filter(user=self.user).count(), 2)
        self.assertEqual(Wallet.objects.get(user=self.user).market_balance, 25)


class MarketPagesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        seed_catalog()
        cls.user = make_user("new-market-pages@example.invalid")

    def test_market_contains_only_shop_and_capsules_and_six_stable_offers(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("marketplace"))
        self.assertEqual(len(response.context["offers"]), 6)
        self.assertContains(response, "Capsule Légendaire")
        for element in ('id="trade-form"', 'id="auction-form"', 'id="ventes-libres"'):
            self.assertNotContains(response, element)
        for route, template in (("trades", "game/trades.html"), ("auctions", "game/auctions.html")):
            self.assertTemplateUsed(self.client.get(reverse(route)), template)
        self.assertEqual(self.client.post("/marche/ventes/creer/").status_code, 404)
        today = [o.pk for o in market.daily_offers()]
        with patch(
            "game.market.timezone.localdate", return_value=timezone.localdate() + timedelta(days=1)
        ):
            self.assertTrue(set(today).isdisjoint(o.pk for o in market.daily_offers()))

    def test_home_rarity_count_and_public_release_notes(self):
        self.assertContains(self.client.get(reverse("home")), "6 raretés")
        response = self.client.get(reverse("release_notes"))
        for version in ("2.2.0", "2.1.0", "2.0.0", "1.1.0", "1.0.0", "0.1.0", "0.0.1"):
            self.assertContains(response, f"VERSION {version}")
        self.assertTrue(load_releases())
        call_command("check_releases", stdout=io.StringIO())
