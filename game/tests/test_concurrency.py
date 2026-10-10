import uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest import skipUnless
from unittest.mock import patch

from django.db import close_old_connections, connection
from django.test import TransactionTestCase

from game import market
from game.gameplay import claim_objective, save_refuge
from game.models import (
    CapsuleInventory,
    CapsulePurchase,
    Creature,
    CreditMovement,
    DailyOffer,
    DailyReward,
    Discovery,
    DiscoveryReaction,
    Draw,
    ObjectiveClaim,
    OwnedCreature,
    Refuge,
    Wallet,
)
from game.reactions import record_reaction
from game.services import (
    DAILY_CHALLENGES,
    GameError,
    buy_capsule,
    claim_daily,
    claim_daily_challenge,
    claim_market_mission,
    perform_draw,
)

from .helpers import grant_market_daily, make_user, seed_catalog


@skipUnless(connection.vendor == "postgresql", "Concurrency requires real PostgreSQL row locks")
class PostgresConcurrencyTests(TransactionTestCase):
    def setUp(self):
        patcher = patch("game.services.challenge_definition", return_value=DAILY_CHALLENGES[0])
        patcher.start()
        self.addCleanup(patcher.stop)
        seed_catalog()
        self.user = make_user()

    def concurrently(self, operation, workers=2):
        barrier = Barrier(workers)

        def worker():
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                try:
                    return operation()
                except GameError:
                    return None
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = [pool.submit(worker) for _ in range(workers)]
            return [future.result(timeout=15) for future in futures]

    def test_two_requests_cannot_spend_one_credit_twice(self):
        Wallet.objects.filter(user=self.user).update(balance=1)
        results = self.concurrently(lambda: perform_draw(self.user, uuid.uuid4()))
        self.assertEqual(sum(result is not None for result in results), 1)
        self.assertEqual(Wallet.objects.get(user=self.user).balance, 0)
        self.assertEqual(Draw.objects.count(), 1)
        self.assertEqual(OwnedCreature.objects.count(), 1)
        self.assertEqual(CreditMovement.objects.filter(kind="draw").count(), 1)

    def test_simultaneous_same_id_debits_once(self):
        request_id = uuid.uuid4()
        results = self.concurrently(lambda: perform_draw(self.user, request_id), workers=4)
        self.assertEqual(len({result[0].pk for result in results}), 1)
        self.assertEqual(Wallet.objects.get(user=self.user).balance, 9)
        self.assertEqual(Draw.objects.count(), 1)

    def test_daily_simultaneous_claims_grant_once(self):
        results = self.concurrently(lambda: claim_daily(self.user), workers=4)
        self.assertEqual(sum(result[0] for result in results), 1)
        self.assertEqual(Wallet.objects.get(user=self.user).balance, 15)
        self.assertEqual(CreditMovement.objects.filter(kind="daily").count(), 1)

    def test_challenge_simultaneous_claims_grant_once(self):
        for _ in range(3):
            perform_draw(self.user, uuid.uuid4())
        results = self.concurrently(lambda: claim_daily_challenge(self.user), workers=4)
        self.assertEqual(sum(result[0] for result in results), 1)
        self.assertEqual(Wallet.objects.get(user=self.user).balance, 9)
        self.assertEqual(CreditMovement.objects.filter(kind="challenge").count(), 1)

    def test_objective_simultaneous_claims_grant_one_copy(self):
        for _ in range(3):
            perform_draw(self.user, uuid.uuid4())
        before = OwnedCreature.objects.filter(user=self.user, creature__slug="sylve").first()
        count = before.count if before else 0
        results = self.concurrently(lambda: claim_objective(self.user, "first_steps"), workers=4)
        self.assertEqual(sum(result[1] for result in results), 1)
        self.assertEqual(ObjectiveClaim.objects.count(), 1)
        self.assertEqual(
            OwnedCreature.objects.get(user=self.user, creature__slug="sylve").count, count + 1
        )
        self.assertEqual(Wallet.objects.get(user=self.user).balance, 7)

    def test_concurrent_refuge_updates_never_mix_layouts(self):
        companions = [
            OwnedCreature.objects.create(user=self.user, creature=creature)
            for creature in Creature.objects.all()[:2]
        ]
        layouts = [
            [companions[0].pk, None, None, None, None, None],
            [None, companions[1].pk, None, None, None, None],
        ]
        barrier = Barrier(2)

        def worker(layout):
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                save_refuge(self.user, "Mon refuge", "meadow", "none", layout)
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(worker, layout) for layout in layouts]
            for future in futures:
                future.result(timeout=15)
        home = Refuge.objects.get(user=self.user)
        self.assertIn(
            list(home.slots.values_list("position", "companion_id")),
            [[(1, companions[0].pk)], [(2, companions[1].pk)]],
        )

    def test_concurrent_announcements_reserve_only_one_duplicate(self):
        creature = Creature.objects.get(slug="mousse")
        OwnedCreature.objects.create(user=self.user, creature=creature, count=2)
        results = self.concurrently(lambda: market.create_auction(self.user, creature.pk, 3))
        self.assertEqual(sum(result is not None for result in results), 1)

    def test_concurrent_trade_acceptance_transfers_only_once(self):
        other = make_user("parallel-trade@example.invalid")
        first, second = list(Creature.objects.all()[:2])
        OwnedCreature.objects.create(user=self.user, creature=first, count=2)
        OwnedCreature.objects.create(user=other, creature=second, count=2)
        trade = market.create_trade(self.user, other.pk, first.pk, second.pk)
        results = self.concurrently(lambda: market.respond_trade(other, trade.pk, "accept"))
        self.assertEqual(sum(bool(result) for result in results), 1)
        self.assertEqual(OwnedCreature.objects.get(user=other, creature=first).count, 1)
        self.assertEqual(OwnedCreature.objects.get(user=self.user, creature=first).count, 1)

    def test_concurrent_bids_cannot_spend_the_same_credits(self):
        other = make_user("parallel-bid@example.invalid")
        grant_market_daily(other)
        creature = Creature.objects.get(slug="mousse")
        OwnedCreature.objects.create(user=self.user, creature=creature, count=3)
        auctions = [market.create_auction(self.user, creature.pk, 3) for _ in range(2)]
        barrier = Barrier(2)

        def worker(auction):
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                try:
                    return market.bid_on_auction(other, auction.pk, 7)
                except GameError:
                    return False
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(worker, auctions))
        self.assertEqual(sum(results), 1)
        self.assertEqual(Wallet.objects.get(user=other).market_balance, 3)

    def test_concurrent_shop_purchases_charge_once(self):
        grant_market_daily(self.user)
        offer = market.daily_offers()[0]
        offer.price = 3
        offer.save()
        results = self.concurrently(lambda: market.buy_daily_offer(self.user, offer.pk), workers=4)
        self.assertEqual(sum(bool(result) for result in results), 1)
        self.assertEqual(Wallet.objects.get(user=self.user).market_balance, 7)

    def test_concurrent_market_daily_grants_credit_once(self):
        results = self.concurrently(lambda: grant_market_daily(self.user), workers=4)
        self.assertEqual(sum(bool(result) for result in results), 1)
        self.assertEqual(Wallet.objects.get(user=self.user).market_balance, 10)
        self.assertEqual(Wallet.objects.get(user=self.user).balance, 10)

    def test_concurrent_market_mission_claims_credit_once(self):
        for _ in range(3):
            perform_draw(self.user, uuid.uuid4())
        results = self.concurrently(lambda: claim_market_mission(self.user), workers=4)
        self.assertEqual(sum(bool(result) for result in results), 1)
        self.assertEqual(Wallet.objects.get(user=self.user).market_balance, 5)
        self.assertEqual(Wallet.objects.get(user=self.user).balance, 7)

    def test_concurrent_buy_now_transfers_once(self):
        buyer = make_user("parallel-buy-now@example.invalid")
        grant_market_daily(buyer)
        creature = Creature.objects.get(slug="mousse")
        OwnedCreature.objects.create(user=self.user, creature=creature, count=2)
        auction = market.create_auction(self.user, creature.pk, 3, buy_now_price=8)
        results = self.concurrently(lambda: market.buy_now(buyer, auction.pk), workers=4)
        self.assertEqual(sum(bool(result) for result in results), 1)
        self.assertEqual(Wallet.objects.get(user=buyer).market_balance, 2)
        self.assertEqual(Wallet.objects.get(user=self.user).market_balance, 8)
        self.assertEqual(OwnedCreature.objects.get(user=buyer, creature=creature).count, 1)

    def test_concurrent_capsule_purchase_same_id_charges_once(self):
        Wallet.objects.filter(user=self.user).update(market_balance=20)
        key = uuid.uuid4()
        results = self.concurrently(lambda: buy_capsule(self.user, "rare", key), workers=4)
        self.assertEqual(sum(result[1] for result in results), 1)
        self.assertEqual(CapsulePurchase.objects.count(), 1)
        self.assertEqual(CapsuleInventory.objects.get(user=self.user).quantity, 1)
        self.assertEqual(Wallet.objects.get(user=self.user).market_balance, 0)

    def test_concurrent_capsule_purchases_cannot_overspend(self):
        Wallet.objects.filter(user=self.user).update(market_balance=20)
        results = self.concurrently(lambda: buy_capsule(self.user, "rare", uuid.uuid4()))
        self.assertEqual(sum(result is not None for result in results), 1)
        self.assertEqual(CapsuleInventory.objects.get(user=self.user).quantity, 1)

    def test_concurrent_premium_draws_cannot_consume_one_capsule_twice(self):
        CapsuleInventory.objects.create(user=self.user, capsule_type="rare", quantity=1)
        results = self.concurrently(lambda: perform_draw(self.user, uuid.uuid4(), "rare"))
        self.assertEqual(sum(result is not None for result in results), 1)
        self.assertEqual(Draw.objects.count(), 1)
        self.assertEqual(CapsuleInventory.objects.get(user=self.user).quantity, 0)
        self.assertEqual(Wallet.objects.get(user=self.user).balance, 10)

    def test_concurrent_premium_draw_retries_return_same_result(self):
        CapsuleInventory.objects.create(user=self.user, capsule_type="rare", quantity=1)
        key = uuid.uuid4()
        results = self.concurrently(lambda: perform_draw(self.user, key, "rare"), workers=4)
        self.assertEqual(len({result[0].pk for result in results}), 1)
        self.assertEqual(Draw.objects.count(), 1)

    def test_concurrent_daily_capsule_rewards_grant_once(self):
        from datetime import timedelta

        from django.utils import timezone

        from game.services import grant_market_daily as grant

        DailyReward.objects.create(
            user=self.user,
            day=timezone.localdate() - timedelta(days=1),
            cycle_day=2,
            kind="credits",
            amount=15,
        )
        results = self.concurrently(lambda: grant(self.user), workers=4)
        self.assertEqual(sum(results), 1)
        self.assertEqual(DailyReward.objects.count(), 2)
        self.assertEqual(CapsuleInventory.objects.get(user=self.user).quantity, 1)

    def test_concurrent_daily_shop_generation_is_shared(self):
        results = self.concurrently(market.daily_offers, workers=4)
        self.assertEqual(len({tuple(o.pk for o in result) for result in results}), 1)
        self.assertEqual(DailyOffer.objects.count(), 6)

    def test_concurrent_reaction_retries_record_only_one_choice(self):
        author = make_user("parallel-reaction-author@example.invalid")
        creature = Creature.objects.get(slug="helios")
        owned = OwnedCreature.objects.create(user=author, creature=creature)
        event = Discovery.objects.create(companion=owned, source="draw")
        results = self.concurrently(
            lambda: record_reaction(self.user, event.pk, "bravo"), workers=4
        )
        self.assertEqual(len({result.pk for result in results}), 1)
        self.assertEqual(DiscoveryReaction.objects.filter(user=self.user).count(), 1)
        self.assertEqual(DiscoveryReaction.objects.get(user=self.user).kind, "bravo")

    def test_weekly_concurrent_openings_only_grant_five(self):
        from game.rewards import open_weekly

        results = self.concurrently(lambda: open_weekly(self.user, uuid.uuid4()), workers=4)
        self.assertEqual(len({result.pk for result in results}), 1)
        self.assertEqual(Draw.objects.count(), 5)
        self.assertEqual(Wallet.objects.get(user=self.user).balance, 10)

    def test_quick_sale_retries_credit_once(self):
        from game.models import QuickSale

        creature = Creature.objects.get(slug="mousse")
        OwnedCreature.objects.create(user=self.user, creature=creature, count=3)
        key = uuid.uuid4()
        results = self.concurrently(
            lambda: market.quick_sell(self.user, creature.pk, 2, key), workers=4
        )
        self.assertEqual(len({result.pk for result in results}), 1)
        self.assertEqual(QuickSale.objects.count(), 1)
        self.assertEqual(OwnedCreature.objects.get(user=self.user, creature=creature).count, 1)
        self.assertEqual(Wallet.objects.get(user=self.user).market_balance, 2)

    def test_quick_sale_distinct_requests_preserve_last_copy(self):
        creature = Creature.objects.get(slug="mousse")
        OwnedCreature.objects.create(user=self.user, creature=creature, count=2)
        results = self.concurrently(
            lambda: market.quick_sell(self.user, creature.pk, 1, uuid.uuid4())
        )
        self.assertEqual(sum(result is not None for result in results), 1)
        self.assertEqual(OwnedCreature.objects.get(user=self.user, creature=creature).count, 1)

    def test_pity_concurrent_classics_advance_once_per_draw(self):
        from game.models import ClassicPity

        creature = Creature.objects.get(slug="mousse")
        ClassicPity.objects.create(user=self.user, misses=28)
        with patch("game.services.choose_creature", return_value=creature):
            self.concurrently(lambda: perform_draw(self.user, uuid.uuid4()))
        self.assertEqual(
            Draw.objects.filter(creature__rarity__in=["epic", "legendary", "superlegend"]).count(),
            1,
        )
        self.assertEqual(ClassicPity.objects.get(user=self.user).misses, 0)

    def test_quick_sale_competing_with_auction_reserves_once(self):
        creature = Creature.objects.get(slug="mousse")
        OwnedCreature.objects.create(user=self.user, creature=creature, count=2)
        operations = iter(
            [
                lambda: market.quick_sell(self.user, creature.pk, 1, uuid.uuid4()),
                lambda: market.create_auction(self.user, creature.pk, 2),
            ]
        )
        results = self.concurrently(lambda: next(operations)())
        self.assertEqual(sum(result is not None for result in results), 1)
        self.assertEqual(market.available_duplicates(self.user.pk, creature.pk), 0)

    def test_stripe_webhooks_and_return_credit_once(self):
        from game import payments
        from game.models import PaymentPurchase, StripeWebhookEvent
        from game.tests.test_payments import event_for, paid_session

        purchase = PaymentPurchase.objects.create(
            user=self.user,
            request_id=uuid.uuid4(),
            offer_code="credits_100",
            credits=100,
            amount_cents=199,
        )
        session = paid_session(purchase)
        with patch("game.payments.stripe_client") as client:
            client.return_value.v1.checkout.sessions.retrieve.return_value = session
            events = [event_for({"id": session["id"]}) for _ in range(4)]
            counter = iter(events)
            self.concurrently(lambda: payments.process_event(next(counter)), workers=4)
        self.concurrently(lambda: payments.apply_session(purchase.pk, session), workers=4)
        self.assertEqual(Wallet.objects.get(user=self.user).market_balance, 100)
        self.assertEqual(CreditMovement.objects.filter(kind="purchase").count(), 1)
        self.assertEqual(StripeWebhookEvent.objects.count(), 4)

    def test_stripe_credit_and_capsule_purchase_preserve_balance(self):
        from django.core.management import call_command

        from game import payments
        from game.models import PaymentPurchase
        from game.tests.test_payments import paid_session

        from .helpers import grant_market_daily

        grant_market_daily(self.user)
        CreditMovement.objects.create(
            wallet=self.user.wallet, currency="market", kind="sale", amount=20, reference="setup"
        )
        Wallet.objects.filter(user=self.user).update(market_balance=30)
        purchase = PaymentPurchase.objects.create(
            user=self.user,
            request_id=uuid.uuid4(),
            offer_code="credits_100",
            credits=100,
            amount_cents=199,
        )
        session = paid_session(purchase)
        request_id = uuid.uuid4()
        operations = iter(
            [
                lambda: payments.apply_session(purchase.pk, session),
                lambda: buy_capsule(self.user, "rare", request_id),
            ]
        )
        self.concurrently(lambda: next(operations)())
        self.assertEqual(Wallet.objects.get(user=self.user).market_balance, 110)
        self.assertEqual(
            CapsuleInventory.objects.get(user=self.user, capsule_type="rare").quantity, 1
        )
        call_command("audit_credits")
