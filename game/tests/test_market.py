import io
import uuid
from datetime import date, timedelta
from unittest.mock import patch

from django.core.management import call_command
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from game import market
from game.catalog import RARITIES
from game.gameplay import save_refuge
from game.models import (
    Auction,
    Creature,
    CreditMovement,
    DailyOffer,
    Discovery,
    FixedSale,
    OwnedCreature,
    ShopPurchase,
    SocialAction,
    TradeOffer,
    Wallet,
)
from game.services import (
    DAILY_CHALLENGES,
    GameError,
    claim_daily_challenge,
    daily_challenge,
)
from game.social import record_social

from .helpers import grant_market_daily, make_user, seed_catalog


class MarketTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        seed_catalog()
        cls.seller = make_user("seller@example.invalid")
        cls.buyer = make_user("buyer@example.invalid")
        cls.third = make_user("third-market@example.invalid")
        for user in [cls.seller, cls.buyer, cls.third]:
            grant_market_daily(user)
        cls.common = Creature.objects.get(slug="mousse")
        cls.rare = Creature.objects.get(slug="astral")
        cls.legendary = Creature.objects.get(slug="helios")
        cls.owned = OwnedCreature.objects.create(user=cls.seller, creature=cls.common, count=2)
        cls.wanted = OwnedCreature.objects.create(user=cls.buyer, creature=cls.rare, count=2)

    def assert_ledger(self):
        call_command("audit_credits", stdout=io.StringIO())

    def offer(self, creature=None, price=3, day=None):
        return DailyOffer.objects.create(
            day=day or timezone.localdate(), creature=creature or self.common, price=price
        )

    def auction(self):
        return market.create_auction(self.seller, self.common.pk, 3)

    def test_daily_offer_is_shared_stable_and_rarity_prices_increase(self):
        first = market.daily_offers()
        second = market.daily_offers()
        self.assertEqual([o.pk for o in first], [o.pk for o in second])
        self.assertEqual([o.rarity for o in first], [r for r, _, _ in RARITIES])
        self.assertEqual([o.price for o in first], [3, 6, 12, 25, 60, 120])
        self.assertEqual(DailyOffer.objects.count(), 6)

    def test_shop_marks_only_species_missing_from_the_collection(self):
        self.client.force_login(self.buyer)
        offers = market.daily_offers()
        owned_offer = offers[0]
        OwnedCreature.objects.create(user=self.buyer, creature=owned_offer.creature, count=1)
        response = self.client.get(reverse("marketplace"))
        cards = response.context["offers"]
        self.assertFalse(cards[0].missing)
        self.assertEqual(
            {card.creature_id for card in cards if card.missing},
            {card.creature_id for card in cards}
            - set(self.buyer.collection.values_list("creature_id", flat=True)),
        )
        self.assertContains(response, 'class="missing-badge"', count=sum(c.missing for c in cards))

    def test_shop_purchase_is_once_per_account_and_does_not_create_echo(self):
        offer = self.offer(self.legendary, 3)
        self.assertTrue(market.buy_daily_offer(self.buyer, offer.pk))
        self.assertFalse(market.buy_daily_offer(self.buyer, offer.pk))
        self.assertTrue(market.buy_daily_offer(self.third, offer.pk))
        self.assertEqual(Wallet.objects.get(user=self.buyer).market_balance, 7)
        self.assertEqual(
            OwnedCreature.objects.get(user=self.buyer, creature=self.legendary).count, 1
        )
        self.assertEqual(ShopPurchase.objects.count(), 2)
        self.assertFalse(Discovery.objects.exists())
        self.assert_ledger()

    def test_shop_rejects_insufficient_funds_old_offers_and_unverified_accounts(self):
        offer = self.offer(self.legendary, 60)
        with self.assertRaises(GameError):
            market.buy_daily_offer(self.buyer, offer.pk)
        old = self.offer(day=timezone.localdate() - timedelta(days=1))
        with self.assertRaises(GameError):
            market.buy_daily_offer(self.buyer, old.pk)
        pending = make_user("market-pending@example.invalid", verified=False)
        with self.assertRaises(GameError):
            market.buy_daily_offer(pending, offer.pk)
        self.assertFalse(ShopPurchase.objects.exists())
        self.assertEqual(Wallet.objects.get(user=self.buyer).market_balance, 10)

    def test_shop_failure_rolls_back_debit_and_collection(self):
        offer = self.offer()
        with patch("game.market.ShopPurchase.objects.create", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                market.buy_daily_offer(self.buyer, offer.pk)
        self.assertEqual(Wallet.objects.get(user=self.buyer).market_balance, 10)
        self.assertFalse(
            OwnedCreature.objects.filter(user=self.buyer, creature=self.common).exists()
        )
        self.assert_ledger()

    def test_trade_reserves_duplicate_then_transfers_both_copies_once(self):
        trade = market.create_trade(self.seller, self.buyer.pk, self.common.pk, self.rare.pk)
        self.assertEqual(market.available_duplicates(self.seller.pk, self.common.pk), 0)
        self.assertTrue(market.respond_trade(self.buyer, trade.pk, "accept"))
        self.assertFalse(market.respond_trade(self.buyer, trade.pk, "accept"))
        self.owned.refresh_from_db()
        self.wanted.refresh_from_db()
        self.assertEqual((self.owned.count, self.wanted.count), (1, 1))
        self.assertEqual(OwnedCreature.objects.get(user=self.seller, creature=self.rare).count, 1)
        self.assertEqual(OwnedCreature.objects.get(user=self.buyer, creature=self.common).count, 1)
        self.assertEqual(Wallet.objects.get(user=self.seller).market_balance, 10)
        self.assert_ledger()

    def test_trades_reject_last_copy_self_same_species_and_wrong_actor(self):
        self.owned.count = 1
        self.owned.save()
        with self.assertRaises(GameError):
            market.create_trade(self.seller, self.buyer.pk, self.common.pk, self.rare.pk)
        with self.assertRaises(GameError):
            market.create_trade(self.seller, self.seller.pk, self.common.pk, self.rare.pk)
        self.owned.count = 2
        self.owned.save()
        with self.assertRaises(GameError):
            market.create_trade(self.seller, self.buyer.pk, self.common.pk, self.common.pk)
        trade = market.create_trade(self.seller, self.buyer.pk, self.common.pk, self.rare.pk)
        with self.assertRaises(GameError):
            market.respond_trade(self.seller, trade.pk, "accept")
        with self.assertRaises(GameError):
            market.respond_trade(self.third, trade.pk, "cancel")
        self.owned.refresh_from_db()
        self.assertEqual(self.owned.count, 2)

    def test_trade_and_auction_cannot_reserve_the_same_duplicate(self):
        trade = market.create_trade(self.seller, self.buyer.pk, self.common.pk, self.rare.pk)
        with self.assertRaises(GameError):
            self.auction()
        market.respond_trade(self.seller, trade.pk, "cancel")
        self.auction()
        with self.assertRaises(GameError):
            market.create_trade(self.seller, self.buyer.pk, self.common.pk, self.rare.pk)

    def test_available_duplicate_list_counts_all_reservations_in_four_queries(self):
        self.owned.count = 5
        self.owned.save()
        market.create_trade(self.seller, self.buyer.pk, self.common.pk, self.rare.pk)
        self.auction()
        FixedSale.objects.create(seller=self.seller, creature=self.common, price=3)
        with self.assertNumQueries(4):
            cards = market.duplicate_cards(self.seller)
        self.assertEqual(
            [(card.creature_id, card.available) for card in cards], [(self.common.pk, 1)]
        )

    def test_refusing_or_expiring_trade_releases_reservation(self):
        trade = market.create_trade(self.seller, self.buyer.pk, self.common.pk, self.rare.pk)
        market.respond_trade(self.buyer, trade.pk, "decline")
        self.assertEqual(market.available_duplicates(self.seller.pk, self.common.pk), 1)
        trade = market.create_trade(self.seller, self.buyer.pk, self.common.pk, self.rare.pk)
        TradeOffer.objects.filter(pk=trade.pk).update(
            expires_at=timezone.now() - timedelta(seconds=1)
        )
        self.assertFalse(market.respond_trade(self.buyer, trade.pk, "accept"))
        self.assertEqual(market.available_duplicates(self.seller.pk, self.common.pk), 1)

    def test_accept_rechecks_recipient_reservations_and_rolls_back_both_sides(self):
        trade = market.create_trade(self.seller, self.buyer.pk, self.common.pk, self.rare.pk)
        market.create_auction(self.buyer, self.rare.pk, 2)
        with self.assertRaises(GameError):
            market.respond_trade(self.buyer, trade.pk, "accept")
        self.owned.refresh_from_db()
        self.wanted.refresh_from_db()
        self.assertEqual((self.owned.count, self.wanted.count), (2, 2))
        self.assertFalse(
            OwnedCreature.objects.filter(user=self.seller, creature=self.rare).exists()
        )

    def test_failed_reciprocal_transfer_restores_both_inventories(self):
        trade = market.create_trade(self.seller, self.buyer.pk, self.common.pk, self.rare.pk)
        with patch("game.market.add_copy", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                market.respond_trade(self.buyer, trade.pk, "accept")
        self.owned.refresh_from_db()
        self.wanted.refresh_from_db()
        trade.refresh_from_db()
        self.assertEqual((self.owned.count, self.wanted.count, trade.status), (2, 2, "pending"))

    def test_failed_sale_restores_inventory_and_can_be_settled_again(self):
        auction = self.auction()
        market.bid_on_auction(self.buyer, auction.pk, 5)
        Auction.objects.filter(pk=auction.pk).update(ends_at=timezone.now() - timedelta(seconds=1))
        with patch("game.market.CreditMovement.objects.create", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                market.settle_market()
        auction.refresh_from_db()
        self.owned.refresh_from_db()
        self.assertEqual((auction.status, self.owned.count), ("active", 2))
        self.assertFalse(
            OwnedCreature.objects.filter(user=self.buyer, creature=self.common).exists()
        )
        self.assertEqual(Wallet.objects.get(user=self.buyer).market_balance, 5)
        market.settle_market()
        self.assertEqual(Wallet.objects.get(user=self.seller).market_balance, 15)
        self.assert_ledger()

    def test_creation_request_ids_are_idempotent(self):
        key = uuid.uuid4()
        first = market.create_trade(self.seller, self.buyer.pk, self.common.pk, self.rare.pk, key)
        second = market.create_trade(self.seller, self.buyer.pk, self.common.pk, self.rare.pk, key)
        self.assertEqual(first.pk, second.pk)
        market.respond_trade(self.seller, first.pk, "cancel")
        first = market.create_auction(self.seller, self.common.pk, 3, key)
        second = market.create_auction(self.seller, self.common.pk, 3, key)
        self.assertEqual(first.pk, second.pk)

    def test_outbid_refunds_previous_bidder_and_sale_settles_once(self):
        auction = self.auction()
        market.bid_on_auction(self.buyer, auction.pk, 5)
        self.assertEqual(Wallet.objects.get(user=self.buyer).market_balance, 5)
        market.bid_on_auction(self.third, auction.pk, 6)
        self.assertEqual(Wallet.objects.get(user=self.buyer).market_balance, 10)
        self.assertEqual(Wallet.objects.get(user=self.third).market_balance, 4)
        Auction.objects.filter(pk=auction.pk).update(ends_at=timezone.now() - timedelta(seconds=1))
        market.settle_market()
        market.settle_market()
        auction.refresh_from_db()
        self.assertEqual(auction.status, "sold")
        self.owned.refresh_from_db()
        self.assertEqual(self.owned.count, 1)
        self.assertEqual(OwnedCreature.objects.get(user=self.third, creature=self.common).count, 1)
        self.assertEqual(Wallet.objects.get(user=self.seller).market_balance, 16)
        self.assertEqual(CreditMovement.objects.filter(kind="sale").count(), 1)
        self.assert_ledger()

    def test_self_raise_uses_reserved_balance_without_creating_credits(self):
        auction = self.auction()
        market.bid_on_auction(self.buyer, auction.pk, 8)
        market.bid_on_auction(self.buyer, auction.pk, 9)
        self.assertEqual(Wallet.objects.get(user=self.buyer).market_balance, 1)
        self.assert_ledger()

    def test_invalid_bids_do_not_change_wallet_or_previous_offer(self):
        auction = self.auction()
        for user, amount in (
            (self.seller, 3),
            (self.buyer, 2),
            (self.buyer, 11),
            (self.buyer, 10001),
            (self.buyer, -1),
        ):
            with self.subTest(amount=amount), self.assertRaises(GameError):
                market.bid_on_auction(user, auction.pk, amount)
        self.assertEqual(Wallet.objects.get(user=self.buyer).market_balance, 10)
        self.assertFalse(CreditMovement.objects.filter(kind="bid").exists())
        market.bid_on_auction(self.buyer, auction.pk, 5)
        with self.assertRaises(GameError):
            market.bid_on_auction(self.third, auction.pk, 5)
        self.assertEqual(Wallet.objects.get(user=self.buyer).market_balance, 5)
        self.assert_ledger()

    def test_cancel_no_bid_and_expire_unsold_auction_release_inventory(self):
        auction = self.auction()
        market.cancel_auction(self.seller, auction.pk)
        self.assertEqual(market.available_duplicates(self.seller.pk, self.common.pk), 1)
        auction = self.auction()
        Auction.objects.filter(pk=auction.pk).update(ends_at=timezone.now() - timedelta(seconds=1))
        market.settle_market()
        auction.refresh_from_db()
        self.assertEqual(auction.status, "expired")
        self.assertEqual(market.available_duplicates(self.seller.pk, self.common.pk), 1)

    def test_bid_auction_cannot_be_cancelled_or_bid_after_deadline(self):
        auction = self.auction()
        market.bid_on_auction(self.buyer, auction.pk, 5)
        with self.assertRaises(GameError):
            market.cancel_auction(self.seller, auction.pk)
        Auction.objects.filter(pk=auction.pk).update(ends_at=timezone.now() - timedelta(seconds=1))
        self.assertFalse(market.bid_on_auction(self.third, auction.pk, 6))
        self.assertEqual(Wallet.objects.get(user=self.third).market_balance, 10)
        self.assert_ledger()

    def test_sale_adapts_appearance_and_preserves_refuge_slot(self):
        self.owned.appearance = "glow"
        self.owned.save()
        refuge = save_refuge(
            self.seller, "Jardin", "meadow", "none", [self.owned.pk, None, None, None, None, None]
        )
        auction = self.auction()
        market.bid_on_auction(self.buyer, auction.pk, 3)
        Auction.objects.filter(pk=auction.pk).update(ends_at=timezone.now() - timedelta(seconds=1))
        market.settle_market()
        self.owned.refresh_from_db()
        self.assertEqual((self.owned.count, self.owned.appearance), (1, "natural"))
        self.assertEqual(refuge.slots.get().companion_id, self.owned.pk)

    def test_deleted_seller_refunds_other_bidder_and_deleted_bidder_releases_seller_copy(self):
        auction = self.auction()
        market.bid_on_auction(self.buyer, auction.pk, 5)
        self.seller.delete()
        self.assertEqual(Wallet.objects.get(user=self.buyer).market_balance, 10)
        auction = market.create_auction(self.buyer, self.rare.pk, 3)
        market.bid_on_auction(self.third, auction.pk, 4)
        self.third.delete()
        self.assertEqual(market.available_duplicates(self.buyer.pk, self.rare.pk), 1)
        self.assert_ledger()

    def test_market_pages_are_private_email_free_and_posts_are_protected(self):
        self.offer()
        self.auction()
        self.assertEqual(self.client.get(reverse("marketplace")).status_code, 302)
        self.client.force_login(self.buyer)
        response = self.client.get(reverse("auctions"), {"player": self.seller.pk})
        self.assertContains(response, "Mousse")
        self.assertNotContains(response, self.seller.email)
        self.assertNotContains(response, self.third.email)
        self.assertEqual(response["Cache-Control"], "no-store")
        csrf = Client(enforce_csrf_checks=True)
        csrf.force_login(self.buyer)
        for name, args in (
            ("shop_buy", [1]),
            ("auction_bid", [1]),
            ("auction_create", []),
            ("trade_create", []),
            ("social_action", [self.seller.pk, "encourage"]),
        ):
            self.assertEqual(self.client.get(reverse(name, args=args)).status_code, 405)
            self.assertEqual(csrf.post(reverse(name, args=args)).status_code, 403)


class RotatingChallengeTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        seed_catalog()
        cls.user = make_user("social@example.invalid")
        cls.other = make_user("social-other@example.invalid")
        cls.third = make_user("social-third@example.invalid")

    def test_tasks_rotate_without_consecutive_repeats(self):
        kinds = [daily_challenge(self.user, date(2026, 10, day))["kind"] for day in range(6, 14)]
        self.assertEqual(kinds, ["draw", "visit", "encourage", "refuge"] * 2)

    def test_visit_task_requires_two_other_refuges_and_cannot_be_self_completed(self):
        with patch("game.services.challenge_definition", return_value=DAILY_CHALLENGES[1]):
            with self.assertRaises(GameError):
                record_social(self.user, self.user.pk, "visit")
            record_social(self.user, self.other.pk, "visit")
            record_social(self.user, self.other.pk, "visit")
            self.assertEqual(daily_challenge(self.user)["current"], 1)
            record_social(self.user, self.third.pk, "visit")
            self.assertEqual(claim_daily_challenge(self.user), (True, 12))
            self.assertEqual(claim_daily_challenge(self.user), (False, 12))

    def test_encouragement_once_per_target_day_counts_only_its_task(self):
        self.assertTrue(record_social(self.user, self.other.pk, "encourage"))
        self.assertFalse(record_social(self.user, self.other.pk, "encourage"))
        with patch("game.services.challenge_definition", return_value=DAILY_CHALLENGES[2]):
            self.assertTrue(daily_challenge(self.user)["ready"])
        with patch("game.services.challenge_definition", return_value=DAILY_CHALLENGES[1]):
            self.assertFalse(daily_challenge(self.user)["ready"])
        self.assertEqual(SocialAction.objects.count(), 1)

    def test_refuge_task_is_accessible_without_duplicates_and_resets_daily(self):
        with patch("game.services.challenge_definition", return_value=DAILY_CHALLENGES[3]):
            save_refuge(self.user, "Mon jardin", "meadow", "none", [None] * 6)
            self.assertTrue(daily_challenge(self.user)["ready"])
            self.assertEqual(claim_daily_challenge(self.user), (True, 12))
            with patch(
                "django.utils.timezone.now", return_value=timezone.now() + timedelta(days=1)
            ):
                self.assertFalse(daily_challenge(self.user)["ready"])
                self.assertFalse(daily_challenge(self.user)["claimed"])
