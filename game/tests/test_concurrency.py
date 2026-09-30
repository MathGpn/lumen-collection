import uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest import skipUnless

from django.db import close_old_connections, connection
from django.test import TransactionTestCase

from game.models import CreditMovement, Draw, OwnedCreature, Wallet
from game.services import GameError, claim_daily, perform_draw

from .helpers import make_user, seed_catalog


@skipUnless(connection.vendor == "postgresql", "Concurrency requires real PostgreSQL row locks")
class PostgresConcurrencyTests(TransactionTestCase):
    def setUp(self):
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
        self.assertEqual(Wallet.objects.get(user=self.user).balance, 13)
        self.assertEqual(CreditMovement.objects.filter(kind="daily").count(), 1)
