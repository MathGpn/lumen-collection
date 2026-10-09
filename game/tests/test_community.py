import io
import uuid
from datetime import timedelta
from unittest.mock import patch

from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from game import market
from game.forms import NicknameForm, SignupForm
from game.models import (
    Auction,
    Creature,
    FixedSale,
    Notification,
    OwnedCreature,
    SocialAction,
    User,
    Wallet,
)
from game.services import GameError, grant_market_daily
from game.social import record_social

from .helpers import PASSWORD, make_user, seed_catalog


class CommunityTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        seed_catalog()
        cls.seller = make_user("community-seller@example.invalid")
        cls.buyer = make_user("community-buyer@example.invalid")
        cls.third = make_user("community-third@example.invalid")
        for user in [cls.seller, cls.buyer, cls.third]:
            grant_market_daily(user)
        cls.creature = Creature.objects.get(slug="mousse")
        cls.wanted = Creature.objects.get(slug="astral")
        OwnedCreature.objects.create(
            user=cls.seller, creature=cls.creature, count=2, appearance="glow"
        )
        OwnedCreature.objects.create(user=cls.buyer, creature=cls.wanted, count=2)

    def assert_ledger(self):
        call_command("audit_credits", stdout=io.StringIO())

    def test_signup_requires_nickname_and_checks_format_and_case_insensitive_uniqueness(self):
        data = {
            "email": "new-community@example.invalid",
            "password1": PASSWORD,
            "password2": PASSWORD,
            "adult": "on",
        }
        for nickname in ["", "a", "<script>", "a" * 25, self.seller.nickname.upper()]:
            form = SignupForm({**data, "nickname": nickname})
            self.assertFalse(form.is_valid(), nickname)
            self.assertIn("nickname", form.errors)
        form = SignupForm({**data, "nickname": "Lumen_Explorer"})
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.save().nickname, "Lumen_Explorer")

    def test_nickname_unique_in_database(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            User.objects.create_user(
                "collision@example.invalid", PASSWORD, nickname=self.seller.nickname.upper()
            )

    def test_existing_player_is_required_to_choose_nickname_but_can_manage_account(self):
        User.objects.filter(pk=self.seller.pk).update(nickname="")
        self.client.force_login(self.seller)
        self.assertRedirects(self.client.get(reverse("leaderboard")), reverse("nickname"))
        self.assertEqual(self.client.get(reverse("account")).status_code, 200)
        self.assertEqual(self.client.get(reverse("notifications")).status_code, 302)
        self.assertRedirects(
            self.client.post(reverse("nickname"), {"nickname": "AncienJoueur"}), reverse("account")
        )
        self.assertContains(self.client.get(reverse("leaderboard")), "AncienJoueur")
        self.assertNotContains(self.client.get(reverse("leaderboard")), self.seller.email)

    def test_nickname_can_be_updated_and_kept_by_owner(self):
        form = NicknameForm({"nickname": self.seller.nickname.upper()}, instance=self.seller)
        self.assertTrue(form.is_valid(), form.errors)
        form.save()

    def test_buy_now_refunds_previous_bid_and_is_idempotent(self):
        auction = market.create_auction(self.seller, self.creature.pk, 3, buy_now_price=8)
        market.bid_on_auction(self.third, auction.pk, 4)
        self.assertTrue(market.buy_now(self.buyer, auction.pk))
        self.assertFalse(market.buy_now(self.buyer, auction.pk))
        auction.refresh_from_db()
        self.assertEqual(
            (auction.status, auction.current_bid, auction.highest_bidder_id),
            ("sold", 8, self.buyer.pk),
        )
        self.assertEqual(Wallet.objects.get(user=self.third).market_balance, 10)
        self.assertEqual(Wallet.objects.get(user=self.buyer).market_balance, 2)
        self.assertEqual(Wallet.objects.get(user=self.seller).market_balance, 18)
        owned = OwnedCreature.objects.get(user=self.seller, creature=self.creature)
        self.assertEqual((owned.count, owned.appearance), (1, "natural"))
        self.assertTrue(
            Notification.objects.filter(user=self.third, event_key__contains="refund").exists()
        )
        with self.assertRaises(GameError):
            market.buy_now(self.third, auction.pk)
        self.assert_ledger()

    def test_highest_bidder_can_use_reserved_credits_for_buy_now(self):
        auction = market.create_auction(self.seller, self.creature.pk, 3, buy_now_price=10)
        market.bid_on_auction(self.buyer, auction.pk, 9)
        self.assertTrue(market.buy_now(self.buyer, auction.pk))
        self.assertEqual(Wallet.objects.get(user=self.buyer).market_balance, 0)
        self.assert_ledger()

    def test_buy_now_rejects_invalid_prices_self_purchase_and_insufficient_funds(self):
        for price in [0, 2, 10001]:
            with self.assertRaises(GameError):
                market.create_auction(self.seller, self.creature.pk, 3, buy_now_price=price)
        auction = market.create_auction(self.seller, self.creature.pk, 3, buy_now_price=12)
        market.bid_on_auction(self.third, auction.pk, 4)
        for user in [self.seller, self.buyer]:
            with self.assertRaises(GameError):
                market.buy_now(user, auction.pk)
        self.assertEqual(Wallet.objects.get(user=self.third).market_balance, 6)
        self.assertEqual(Auction.objects.get(pk=auction.pk).status, "active")
        with self.assertRaises(GameError):
            market.bid_on_auction(self.buyer, auction.pk, 12)
        self.assert_ledger()

    def test_buy_now_failure_rolls_back_everything_including_notifications(self):
        auction = market.create_auction(self.seller, self.creature.pk, 3, buy_now_price=8)
        with (
            patch("game.market.add_copy", side_effect=RuntimeError),
            self.assertRaises(RuntimeError),
        ):
            market.buy_now(self.buyer, auction.pk)
        self.assertEqual(Auction.objects.get(pk=auction.pk).current_bid, 0)
        self.assertEqual(Wallet.objects.get(user=self.buyer).market_balance, 10)
        self.assertEqual(
            OwnedCreature.objects.get(user=self.seller, creature=self.creature).count, 2
        )
        self.assertFalse(Notification.objects.exists())
        self.assert_ledger()

    def test_free_sale_reserves_duplicate_across_market_and_replay_is_safe(self):
        token = uuid.uuid4()
        sale = market.create_sale(self.seller, self.creature.pk, 6, token)
        self.assertEqual(market.create_sale(self.seller, self.creature.pk, 6, token).pk, sale.pk)
        self.assertEqual(market.available_duplicates(self.seller.pk, self.creature.pk), 0)
        self.assertFalse(market.duplicate_cards(self.seller))
        with self.assertRaises(GameError):
            market.create_auction(self.seller, self.creature.pk, 3)
        with self.assertRaises(GameError):
            market.create_trade(self.seller, self.buyer.pk, self.creature.pk, self.wanted.pk)
        self.assertTrue(market.buy_sale(self.buyer, sale.pk))
        self.assertFalse(market.buy_sale(self.buyer, sale.pk))
        with self.assertRaises(GameError):
            market.buy_sale(self.third, sale.pk)
        self.assertEqual(Wallet.objects.get(user=self.buyer).market_balance, 4)
        self.assertEqual(Wallet.objects.get(user=self.seller).market_balance, 16)
        self.assert_ledger()

    def test_free_sale_cancel_permissions_and_account_retirement(self):
        sale = market.create_sale(self.seller, self.creature.pk, 6, uuid.uuid4())
        for user in [self.buyer, self.third]:
            with self.assertRaises(GameError):
                market.cancel_sale(user, sale.pk)
        with self.assertRaises(GameError):
            market.buy_sale(self.seller, sale.pk)
        self.assertTrue(market.cancel_sale(self.seller, sale.pk))
        self.assertEqual(market.available_duplicates(self.seller.pk, self.creature.pk), 1)
        sale = market.create_sale(self.seller, self.creature.pk, 6, uuid.uuid4())
        market.retire_market_user(self.seller.pk)
        self.assertEqual(FixedSale.objects.get(pk=sale.pk).status, "cancelled")

    def test_free_sale_failed_transfer_rolls_back(self):
        sale = market.create_sale(self.seller, self.creature.pk, 6, uuid.uuid4())
        with (
            patch("game.market.add_copy", side_effect=RuntimeError),
            self.assertRaises(RuntimeError),
        ):
            market.buy_sale(self.buyer, sale.pk)
        self.assertEqual(FixedSale.objects.get(pk=sale.pk).status, "active")
        self.assertFalse(Notification.objects.exists())
        self.assert_ledger()

    def test_encouragement_message_length_idempotency_and_escaping(self):
        message = '<script>alert("test")</script>'
        self.assertTrue(record_social(self.buyer, self.seller.pk, "encourage", message))
        self.assertFalse(record_social(self.buyer, self.seller.pk, "encourage", "replacement"))
        self.assertEqual(SocialAction.objects.get().message, message)
        self.client.force_login(self.seller)
        response = self.client.get(reverse("refuge"))
        self.assertContains(response, "&lt;script&gt;")
        self.assertNotContains(response, message)
        with self.assertRaises(GameError):
            record_social(self.third, self.seller.pk, "encourage", "x" * 161)
        self.assertTrue(record_social(self.third, self.seller.pk, "encourage", "x" * 160))

    def test_search_combines_name_and_rarity_without_changing_progress(self):
        self.client.force_login(self.seller)
        response = self.client.get(
            reverse("collection"), {"q": "MoUsSe", "rarete": self.creature.rarity}
        )
        self.assertEqual([c.pk for c in response.context["creatures"]], [self.creature.pk])
        self.assertEqual(response.context["discovered"], 1)
        self.assertEqual(len(response.context["progress_steps"]), 100)
        self.assertContains(self.client.get(reverse("collection"), {"q": "missing"}), "Aucun Lumen")

    def test_trade_notifications_creation_response_expiration_and_no_replays(self):
        token = uuid.uuid4()
        trade = market.create_trade(
            self.seller, self.buyer.pk, self.creature.pk, self.wanted.pk, token
        )
        market.create_trade(self.seller, self.buyer.pk, self.creature.pk, self.wanted.pk, token)
        self.assertEqual(Notification.objects.filter(user=self.buyer).count(), 1)
        market.respond_trade(self.buyer, trade.pk, "accept")
        market.respond_trade(self.buyer, trade.pk, "accept")
        self.assertEqual(Notification.objects.filter(user=self.buyer).count(), 2)
        self.assertEqual(Notification.objects.filter(user=self.seller).count(), 1)

    def test_expired_market_events_notify_once(self):
        trade = market.create_trade(self.seller, self.buyer.pk, self.creature.pk, self.wanted.pk)
        trade.expires_at = timezone.now() - timedelta(seconds=1)
        trade.save(update_fields=["expires_at"])
        auction = market.create_auction(self.seller, self.creature.pk, 3)
        auction.ends_at = timezone.now() - timedelta(seconds=1)
        auction.save(update_fields=["ends_at"])
        market.settle_market()
        market.settle_market()
        self.assertEqual(
            Notification.objects.filter(event_key=f"trade:{trade.pk}:expired").count(), 2
        )
        self.assertEqual(
            Notification.objects.filter(event_key=f"auction:{auction.pk}:expired").count(), 1
        )

    def test_notification_privacy_read_post_and_csrf(self):
        market.create_trade(self.seller, self.buyer.pk, self.creature.pk, self.wanted.pk)
        self.client.force_login(self.third)
        self.assertEqual(self.client.get(reverse("notification_updates")).json()["unread"], 0)
        self.assertNotContains(self.client.get(reverse("notifications")), "propose un échange")
        note = Notification.objects.get(user=self.buyer)
        self.client.post(reverse("notifications_read"), {"notification": note.pk})
        note.refresh_from_db()
        self.assertIsNone(note.read_at)
        self.client.force_login(self.buyer)
        newer = Notification.objects.create(
            user=self.buyer,
            event_key="new",
            message="Nouvelle notification",
            destination=reverse("marketplace"),
        )
        self.assertEqual(self.client.get(reverse("notifications_read")).status_code, 405)
        self.client.post(reverse("notifications_read"), {"notification": note.pk})
        note.refresh_from_db()
        newer.refresh_from_db()
        self.assertIsNotNone(note.read_at)
        self.assertIsNone(newer.read_at)
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.buyer)
        self.assertEqual(client.post(reverse("notifications_read")).status_code, 403)

    def test_new_market_forms_render_and_post_actions_require_csrf(self):
        auction = market.create_auction(self.seller, self.creature.pk, 3, buy_now_price=8)
        self.client.force_login(self.buyer)
        response = self.client.get(reverse("marketplace"))
        self.assertContains(response, "Acheter immédiatement · 8 crédits")
        self.assertContains(response, "Les ventes libres")
        self.assertContains(response, self.seller.nickname)
        self.assertNotContains(response, self.seller.email)
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.buyer)
        for url in [reverse("auction_buy_now", args=[auction.pk]), reverse("sale_create")]:
            self.assertEqual(client.get(url).status_code, 405)
            self.assertEqual(client.post(url).status_code, 403)
