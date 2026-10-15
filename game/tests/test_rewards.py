import io
import uuid
from datetime import datetime, timedelta
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from game import market
from game.capsules import WEEKLY_SLOTS, weekly_probabilities
from game.models import (
    CapsuleInventory,
    ClassicPity,
    DailyReward,
    Draw,
    OwnedCreature,
    QuickSale,
    Wallet,
    WeeklyOpening,
)
from game.rewards import STREAK_REWARDS, choose_minimum, history_misses, open_weekly, reveal_weekly
from game.services import GameError, game_state, grant_market_daily, perform_draw

from .helpers import make_user, seed_catalog


class RewardsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        seed_catalog()
        cls.user = make_user("new-rewards@example.invalid")
        cls.common = market.Creature.objects.filter(rarity="common").first()
        cls.epic = market.Creature.objects.filter(rarity="epic").first()

    def test_weekly_minimums_sorted_five_draws_and_no_debit(self):
        with patch("game.rewards.secrets.randbelow", return_value=0):
            result = open_weekly(self.user, uuid.uuid4())
        draws = list(result.ordered_draws)
        self.assertEqual(
            [d.creature.rarity for d in draws], ["common", "uncommon", "rare", "rare", "epic"]
        )
        self.assertEqual(sum(self.user.collection.values_list("count", flat=True)), 5)
        self.assertEqual(Wallet.objects.get(user=self.user).balance, 10)
        self.assertEqual(game_state(self.user)["pity_remaining"], 30)
        self.assertEqual(self.user.draws.count(), 5)
        self.assertEqual(open_weekly(self.user, uuid.uuid4()).pk, result.pk)
        self.assertEqual(self.user.draws.count(), 5)
        call_command("audit_credits", stdout=io.StringIO())

    def test_weekly_monday_midnight_and_old_request_replay(self):
        sunday = datetime(2026, 10, 11, 23, 59, tzinfo=ZoneInfo("Europe/Paris"))
        token = uuid.uuid4()
        with patch("django.utils.timezone.now", return_value=sunday):
            first = open_weekly(self.user, token)
        with patch("django.utils.timezone.now", return_value=sunday + timedelta(minutes=2)):
            self.assertEqual(open_weekly(self.user, token).pk, first.pk)
            second = open_weekly(self.user, uuid.uuid4())
        self.assertEqual((second.week - first.week).days, 7)
        self.assertEqual(self.user.draws.count(), 10)

    def test_weekly_failure_rolls_back_everything(self):
        with patch("game.rewards.Draw.objects.create", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                open_weekly(self.user, uuid.uuid4())
        self.assertFalse(WeeklyOpening.objects.exists())
        self.assertFalse(self.user.collection.exists())

    def test_conditioned_epic_probabilities_exact_boundaries(self):
        for roll, rarity in [
            (0, "epic"),
            (39, "epic"),
            (40, "legendary"),
            (54, "legendary"),
            (55, "superlegend"),
            (59, "superlegend"),
        ]:
            with (
                self.subTest(roll=roll),
                patch("game.rewards.secrets.randbelow", return_value=roll),
            ):
                self.assertEqual(choose_minimum("epic").rarity, rarity)

    def test_weekly_top_rarities_have_fixed_exact_boundaries_in_every_slot(self):
        for minimum, distribution in WEEKLY_SLOTS:
            self.assertEqual(sum(distribution), 100)
            for roll, rarity in (
                (979, "epic"),
                (980, "legendary"),
                (994, "legendary"),
                (995, "superlegend"),
                (999, "superlegend"),
            ):
                with (
                    self.subTest(minimum=minimum, roll=roll),
                    patch("game.rewards.secrets.randbelow", return_value=roll) as random,
                ):
                    self.assertEqual(choose_minimum(minimum, distribution).rarity, rarity)
                    random.assert_called_once_with(1000)
        self.assertEqual(len(weekly_probabilities()), 5)
        self.client.force_login(self.user)
        self.assertContains(self.client.get(reverse("rules")), "9,61 %")

    def test_weekly_unrevealed_results_are_not_shown_as_latest_capsule(self):
        open_weekly(self.user, uuid.uuid4())
        self.client.force_login(self.user)
        response = self.client.get(reverse("play"))
        self.assertIsNone(response.context["latest"])
        self.assertEqual(len(response.context["weekly_data"]["results"]), 5)

    def test_weekly_progress_survives_new_session_and_next_day_without_replay(self):
        self.client.force_login(self.user)
        opening = open_weekly(self.user, uuid.uuid4())
        url = reverse("weekly_reveal", args=[opening.pk])
        for position in range(1, 6):
            response = self.client.post(url, {"position": position})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()["revealed_count"], position)
            # A response lost in transit may be retried without changing progress.
            self.assertEqual(self.client.post(url, {"position": position}).json(), response.json())
        fresh = Client()
        fresh.force_login(self.user)
        with patch(
            "django.utils.timezone.localdate", return_value=opening.week + timedelta(days=6)
        ):
            response = fresh.get(reverse("play"))
            self.assertIsNone(response.context["weekly_data"])
            self.assertNotContains(response, 'id="weekly-data"')
            self.assertNotContains(response, 'class="weekly-result ')
            self.assertContains(response, "Capsule déjà ouverte cette semaine")
            replay = fresh.post(
                reverse("weekly_open"),
                {"request_id": uuid.uuid4()},
                HTTP_ACCEPT="application/json",
            ).json()
            self.assertEqual(replay["results"], [])
            self.assertEqual(replay["revealed_count"], 5)
        self.assertEqual(self.user.draws.count(), 5)
        with patch(
            "django.utils.timezone.localdate", return_value=opening.week + timedelta(days=7)
        ):
            response = fresh.get(reverse("play"))
            self.assertIsNone(response.context["weekly_opening"])
            following = open_weekly(self.user, uuid.uuid4())
            self.assertEqual(following.revealed_count, 0)
            self.assertEqual(self.user.draws.count(), 10)

    def test_weekly_partial_progress_is_authoritative_on_page_reload(self):
        opening = open_weekly(self.user, uuid.uuid4())
        reveal_weekly(self.user, opening.pk, 1)
        reveal_weekly(self.user, opening.pk, 2)
        self.client.force_login(self.user)
        data = self.client.get(reverse("play")).context["weekly_data"]
        self.assertEqual(data["revealed_count"], 2)
        self.assertEqual(len(data["results"]), 5)
        self.assertEqual(data["reveal_url"], reverse("weekly_reveal", args=[opening.pk]))

    def test_weekly_reveal_checks_owner_order_csrf_and_method(self):
        opening = open_weekly(self.user, uuid.uuid4())
        url = reverse("weekly_reveal", args=[opening.pk])
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(url).status_code, 405)
        csrf = Client(enforce_csrf_checks=True)
        csrf.force_login(self.user)
        self.assertEqual(csrf.post(url, {"position": 1}).status_code, 403)
        for position in ["", "abc", "1.5", -1, 0, 6]:
            with self.subTest(position=position):
                self.assertEqual(self.client.post(url, {"position": position}).status_code, 400)
        self.assertEqual(self.client.post(url, {"position": 2}).status_code, 409)
        other = make_user("weekly-other@example.invalid")
        self.client.force_login(other)
        self.assertEqual(self.client.post(url, {"position": 1}).status_code, 409)
        opening.refresh_from_db()
        self.assertEqual(opening.revealed_count, 0)

    def test_weekly_without_javascript_is_completed_after_redirect(self):
        self.client.force_login(self.user)
        response = self.client.post(reverse("weekly_open"), {"request_id": uuid.uuid4()})
        self.assertRedirects(response, reverse("play"))
        self.assertEqual(WeeklyOpening.objects.get(user=self.user).revealed_count, 5)
        self.assertIsNone(self.client.get(reverse("play")).context["weekly_data"])

    def test_pity_thirtieth_guaranteed_and_retry_does_not_advance(self):
        ClassicPity.objects.create(user=self.user, misses=28)
        token = uuid.uuid4()
        with patch("game.services.choose_creature", return_value=self.common):
            perform_draw(self.user, token)
            perform_draw(self.user, token)
        self.assertEqual(ClassicPity.objects.get(user=self.user).misses, 29)
        with patch("game.services.choose_creature") as normal:
            draw, _ = perform_draw(self.user, uuid.uuid4())
        normal.assert_not_called()
        self.assertIn(draw.creature.rarity, {"epic", "legendary", "superlegend"})
        self.assertEqual(ClassicPity.objects.get(user=self.user).misses, 0)
        self.assertEqual(Wallet.objects.get(user=self.user).balance, 8)

    def test_pity_natural_epic_resets_and_premium_is_independent(self):
        ClassicPity.objects.create(user=self.user, misses=15)
        CapsuleInventory.objects.create(user=self.user, capsule_type="epic", quantity=1)
        with patch("game.services.choose_creature", return_value=self.epic):
            perform_draw(self.user, uuid.uuid4(), "epic")
            self.assertEqual(ClassicPity.objects.get(user=self.user).misses, 15)
            perform_draw(self.user, uuid.uuid4())
        self.assertEqual(ClassicPity.objects.get(user=self.user).misses, 0)

    def test_pity_failed_draw_does_not_change_counter_or_wallet(self):
        ClassicPity.objects.create(user=self.user, misses=29)
        with patch("game.services.Draw.objects.create", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                perform_draw(self.user, uuid.uuid4())
        self.assertEqual(ClassicPity.objects.get(user=self.user).misses, 29)
        self.assertEqual(Wallet.objects.get(user=self.user).balance, 10)

    def test_historical_initialization_caps_at_29_and_ignores_premium(self):
        Draw.objects.bulk_create(
            [
                Draw(user=self.user, request_id=uuid.uuid4(), creature=self.common, was_new=False)
                for _ in range(35)
            ]
        )
        Draw.objects.create(
            user=self.user,
            request_id=uuid.uuid4(),
            creature=self.epic,
            was_new=False,
            capsule_type="epic",
        )
        self.assertEqual(history_misses(self.user), 29)
        self.assertEqual(game_state(self.user)["pity_remaining"], 1)
        draw, _ = perform_draw(self.user, uuid.uuid4())
        self.assertIn(draw.creature.rarity, {"epic", "legendary", "superlegend"})

    def test_streak_seven_rewards_restart_then_missed_day_reset(self):
        start = timezone.localdate()
        for i in range(8):
            with patch("django.utils.timezone.localdate", return_value=start + timedelta(days=i)):
                self.assertTrue(grant_market_daily(self.user))
                self.assertFalse(grant_market_daily(self.user))
            reward = DailyReward.objects.get(user=self.user, day=start + timedelta(days=i))
            self.assertEqual((reward.kind, reward.amount), STREAK_REWARDS[i % 7])
            self.assertEqual(reward.cycle_day, i % 7 + 1)
        with patch("django.utils.timezone.localdate", return_value=start + timedelta(days=10)):
            grant_market_daily(self.user)
        self.assertEqual(DailyReward.objects.latest("day").cycle_day, 1)
        self.assertEqual(Wallet.objects.get(user=self.user).market_balance, 135)
        self.assertEqual(
            CapsuleInventory.objects.get(user=self.user, capsule_type="rare").quantity, 1
        )
        self.assertEqual(
            CapsuleInventory.objects.get(user=self.user, capsule_type="epic").quantity, 1
        )
        call_command("audit_credits", stdout=io.StringIO())

    def test_legacy_reward_does_not_extend_streak(self):
        today = timezone.localdate()
        DailyReward.objects.create(user=self.user, day=today, kind="rare", amount=1)
        self.assertFalse(grant_market_daily(self.user))
        with patch("django.utils.timezone.localdate", return_value=today + timedelta(days=1)):
            grant_market_daily(self.user)
        self.assertEqual(DailyReward.objects.latest("day").cycle_day, 1)

    def test_all_sale_prices_and_appearance_thresholds(self):
        for rarity, price in market.QUICK_SALE_PRICES.items():
            creature = market.Creature.objects.filter(rarity=rarity).first()
            owned = OwnedCreature.objects.create(
                user=self.user, creature=creature, count=4, appearance="starlight"
            )
            token = uuid.uuid4()
            sale = market.quick_sell(self.user, creature.pk, 2, token)
            self.assertEqual((sale.quantity, sale.unit_price), (2, price))
            self.assertEqual(market.quick_sell(self.user, creature.pk, 2, token).pk, sale.pk)
            owned.refresh_from_db()
            self.assertEqual((owned.count, owned.appearance), (2, "glow"))
            market.quick_sell(self.user, creature.pk, 1, uuid.uuid4())
            owned.refresh_from_db()
            self.assertEqual((owned.count, owned.appearance), (1, "natural"))
        self.assertEqual(
            Wallet.objects.get(user=self.user).market_balance,
            3 * sum(market.QUICK_SALE_PRICES.values()),
        )
        call_command("audit_credits", stdout=io.StringIO())

    def test_reserved_and_last_copies_cannot_be_sold(self):
        other = make_user("reserved-sale@example.invalid")
        wanted = market.Creature.objects.filter(rarity="rare").first()
        OwnedCreature.objects.create(user=other, creature=wanted, count=2)
        OwnedCreature.objects.create(user=self.user, creature=self.common, count=4)
        market.create_auction(self.user, self.common.pk, 2)
        market.create_trade(self.user, other.pk, self.common.pk, wanted.pk)
        market.quick_sell(self.user, self.common.pk, 1, uuid.uuid4())
        for quantity in [1, 0, -1, 1.5, True, 100]:
            with self.subTest(quantity=quantity), self.assertRaises(GameError):
                market.quick_sell(self.user, self.common.pk, quantity, uuid.uuid4())
        self.assertEqual(QuickSale.objects.count(), 1)

    def test_sale_rollback_restores_collection_and_credits(self):
        OwnedCreature.objects.create(user=self.user, creature=self.common, count=2)
        with patch("game.market.credit", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                market.quick_sell(self.user, self.common.pk, 1, uuid.uuid4())
        self.assertEqual(self.user.collection.get().count, 2)
        self.assertFalse(QuickSale.objects.exists())

    def test_weekly_and_sale_routes_require_post_csrf_verification(self):
        self.client.force_login(self.user)
        urls = [reverse("weekly_open"), reverse("quick_sale", args=[self.common.pk])]
        csrf = Client(enforce_csrf_checks=True)
        csrf.force_login(self.user)
        for url in urls:
            self.assertEqual(self.client.get(url).status_code, 405)
            self.assertEqual(csrf.post(url).status_code, 403)
        response = self.client.post(
            urls[0], {"request_id": str(uuid.uuid4())}, HTTP_ACCEPT="application/json"
        )
        self.assertEqual(len(response.json()["results"]), 5)
        unverified = make_user("weekly-unverified@example.invalid", verified=False)
        with self.assertRaises(GameError):
            open_weekly(unverified, uuid.uuid4())

    def test_sale_filters_preserved_and_read_only_collection_has_no_sale(self):
        OwnedCreature.objects.create(user=self.user, creature=self.common, count=2)
        self.client.force_login(self.user)
        self.assertContains(self.client.get(reverse("collection")), "Vendre mes doublons")
        response = self.client.post(
            reverse("quick_sale", args=[self.common.pk]),
            {
                "quantity": 1,
                "request_id": str(uuid.uuid4()),
                "q": self.common.name,
                "rarete": "common",
            },
        )
        self.assertIn("rarete=common", response.url)
        other = make_user("collection-viewer@example.invalid")
        self.client.force_login(other)
        self.assertNotContains(
            self.client.get(reverse("player_collection", args=[self.user.pk])),
            "Vendre mes doublons",
        )

    def test_auction_updates_settle_expiry_and_validate_ids(self):
        OwnedCreature.objects.create(user=self.user, creature=self.common, count=2)
        auction = market.create_auction(self.user, self.common.pk, 2)
        market.Auction.objects.filter(pk=auction.pk).update(
            ends_at=timezone.now() - timedelta(seconds=1)
        )
        self.client.force_login(self.user)
        url = reverse("auction_updates")
        response = self.client.get(url, {"ids": str(auction.pk)})
        self.assertEqual(response.json()["auctions"][0]["status"], "expired")
        self.assertIn("server_time", response.json())
        for ids in ["abc", "-1", "9999999999999999999999999", ",".join(str(i) for i in range(21))]:
            self.assertEqual(self.client.get(url, {"ids": ids}).status_code, 400)

    def test_weekly_slots_require_positions_one_to_five(self):
        opening = open_weekly(self.user, uuid.uuid4())
        for position in [None, 0, 6]:
            with (
                self.subTest(position=position),
                self.assertRaises(IntegrityError),
                transaction.atomic(),
            ):
                Draw.objects.create(
                    user=self.user,
                    request_id=uuid.uuid4(),
                    creature=self.common,
                    was_new=False,
                    capsule_type="weekly",
                    weekly_opening=opening,
                    weekly_position=position,
                )
        self.assertEqual(opening.draws.count(), 5)
