import io
import uuid
from datetime import timedelta
from unittest.mock import patch

from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from game import market
from game.models import Auction, Creature, Notification, OwnedCreature, User, Wallet

from .helpers import grant_market_daily, make_user, seed_catalog


class AuctionNotificationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        seed_catalog()
        cls.seller = make_user("alerts-seller@example.invalid")
        cls.buyer = make_user("alerts-buyer@example.invalid")
        cls.other = make_user("alerts-other@example.invalid")
        cls.unverified = make_user("alerts-pending@example.invalid", verified=False)
        cls.inactive = make_user("alerts-inactive@example.invalid")
        User.objects.filter(pk=cls.inactive.pk).update(is_active=False)
        for user in (cls.seller, cls.buyer, cls.other):
            grant_market_daily(user)
        cls.creature = Creature.objects.get(slug="mousse")
        OwnedCreature.objects.create(user=cls.seller, creature=cls.creature, count=2)

    def auction(self, **kwargs):
        return market.create_auction(self.seller, self.creature.pk, 3, **kwargs)

    def notes(self, auction, event):
        return Notification.objects.filter(event_key=f"auction:{auction.pk}:{event}")

    def test_creation_announces_once_to_other_active_verified_players(self):
        token = uuid.uuid4()
        auction = self.auction(request_id=token)
        self.assertEqual(self.auction(request_id=token).pk, auction.pk)
        notes = self.notes(auction, "created")
        self.assertSetEqual(
            set(notes.values_list("user_id", flat=True)),
            {
                self.buyer.pk,
                self.other.pk,
            },
        )
        for note in notes:
            self.assertIn(self.creature.name, note.message)
            self.assertIn("3 crédits", note.message)
            self.assertEqual(note.destination, reverse("auctions") + "#encheres")
            self.assertIsNone(note.read_at)
        self.assertFalse(self.seller.notifications.exists())

    def test_failed_creation_rolls_back_the_auction_and_announcement(self):
        with (
            patch("game.notifications.Notification.objects.bulk_create", side_effect=RuntimeError),
            self.assertRaises(RuntimeError),
        ):
            self.auction()
        self.assertFalse(Auction.objects.exists())
        self.assertFalse(Notification.objects.exists())
        self.assertEqual(market.available_duplicates(self.seller.pk, self.creature.pk), 1)

    def test_reminder_starts_at_ten_minutes_and_is_never_replayed(self):
        auction = self.auction()
        deadline = timezone.now() + timedelta(hours=1)
        Auction.objects.filter(pk=auction.pk).update(ends_at=deadline)
        with patch(
            "game.market.timezone.now", return_value=deadline - timedelta(minutes=10, seconds=1)
        ):
            market.settle_market()
        self.assertFalse(self.notes(auction, "ending").exists())
        with patch("game.market.timezone.now", return_value=deadline - timedelta(minutes=10)):
            call_command("settle_market", stdout=io.StringIO())
        notes = self.notes(auction, "ending")
        self.assertSetEqual(
            set(notes.values_list("user_id", flat=True)),
            {
                self.seller.pk,
                self.buyer.pk,
                self.other.pk,
            },
        )
        auction.refresh_from_db()
        self.assertEqual(auction.ending_notified_at, deadline - timedelta(minutes=10))
        ids = set(notes.values_list("pk", flat=True))
        notes.update(read_at=timezone.now())
        with patch("game.market.timezone.now", return_value=deadline - timedelta(minutes=5)):
            market.settle_market()
            market.settle_market()
        self.assertSetEqual(set(notes.values_list("pk", flat=True)), ids)
        self.assertFalse(notes.filter(read_at__isnull=True).exists())

    def test_polling_generates_a_reminder_and_returns_the_updated_unread_count(self):
        auction = self.auction()
        Auction.objects.filter(pk=auction.pk).update(ends_at=timezone.now() + timedelta(minutes=9))
        self.client.force_login(self.buyer)
        response = self.client.get(reverse("notification_updates"))
        self.assertEqual(response.json()["unread"], 2)
        self.client.get(reverse("notifications"))
        self.assertEqual(self.notes(auction, "ending").filter(user=self.buyer).count(), 1)

    def test_overdue_and_cancelled_auctions_do_not_send_a_reminder(self):
        overdue = self.auction()
        Auction.objects.filter(pk=overdue.pk).update(ends_at=timezone.now())
        market.settle_market()
        overdue.refresh_from_db()
        self.assertEqual(overdue.status, "expired")
        self.assertFalse(self.notes(overdue, "ending").exists())
        cancelled = self.auction()
        market.cancel_auction(self.seller, cancelled.pk)
        Auction.objects.filter(pk=cancelled.pk).update(
            ends_at=timezone.now() + timedelta(minutes=5)
        )
        market.settle_market()
        self.assertFalse(self.notes(cancelled, "ending").exists())

    def test_reminder_failure_rolls_back_and_can_be_retried(self):
        auction = self.auction()
        Auction.objects.filter(pk=auction.pk).update(ends_at=timezone.now() + timedelta(minutes=5))
        with (
            patch("game.market.Auction.save", side_effect=RuntimeError),
            self.assertRaises(RuntimeError),
        ):
            market.settle_market()
        auction.refresh_from_db()
        self.assertIsNone(auction.ending_notified_at)
        self.assertFalse(self.notes(auction, "ending").exists())
        market.settle_market()
        self.assertEqual(self.notes(auction, "ending").count(), 3)

    def test_only_the_displaced_bidder_receives_the_outbid_alert(self):
        auction = self.auction()
        market.bid_on_auction(self.buyer, auction.pk, 3)
        market.bid_on_auction(self.buyer, auction.pk, 4)
        self.assertFalse(Notification.objects.filter(event_key__contains=":outbid:").exists())
        market.bid_on_auction(self.other, auction.pk, 5)
        note = self.notes(auction, "outbid:3").get()
        self.assertEqual(note.user_id, self.buyer.pk)
        self.assertIn("dépassée", note.message)
        self.assertEqual(Wallet.objects.get(user=self.buyer).market_balance, 10)

    def test_buy_now_explicitly_notifies_participants_once_and_stops_reminders(self):
        auction = self.auction(buy_now_price=8)
        market.bid_on_auction(self.other, auction.pk, 4)
        self.assertTrue(market.buy_now(self.buyer, auction.pk))
        self.assertFalse(market.buy_now(self.buyer, auction.pk))
        sold = self.notes(auction, "sold")
        self.assertSetEqual(
            set(sold.values_list("user_id", flat=True)),
            {
                self.seller.pk,
                self.buyer.pk,
            },
        )
        for note in sold:
            self.assertIn("Achat immédiat", note.message)
            self.assertIn("8 crédits", note.message)
            self.assertEqual(note.destination, reverse("auctions") + "#historique-encheres")
        refund = self.notes(auction, "buy-now-refund").get()
        self.assertEqual(refund.user_id, self.other.pk)
        self.assertIn("remboursés", refund.message)
        self.assertEqual(Wallet.objects.get(user=self.other).market_balance, 10)
        market.settle_market()
        self.assertFalse(self.notes(auction, "ending").exists())

    def test_auction_badges_follow_the_current_players_collection(self):
        self.auction()
        self.client.force_login(self.buyer)
        response = self.client.get(reverse("auctions"))
        self.assertTrue(response.context["auction_page"][0].missing)
        self.assertContains(response, 'class="missing-badge">À découvrir', count=1)
        OwnedCreature.objects.create(user=self.buyer, creature=self.creature, count=1)
        response = self.client.get(reverse("auctions"))
        self.assertFalse(response.context["auction_page"][0].missing)
        self.assertNotContains(response, 'class="missing-badge"')

    def test_read_button_is_above_the_notifications_and_only_marks_rendered_ids(self):
        self.auction()
        self.client.force_login(self.buyer)
        response = self.client.get(reverse("notifications"))
        html = response.content.decode()
        self.assertLess(
            html.index("Marquer cette page comme lue"), html.index('<article class="form-panel')
        )
        rendered = list(response.context["page"])
        later = Notification.objects.create(
            user=self.buyer,
            event_key="later",
            message="Une nouvelle alerte",
            destination="/encheres/",
        )
        self.client.post(reverse("notifications_read"), {"notification": [n.pk for n in rendered]})
        later.refresh_from_db()
        self.assertIsNone(later.read_at)
        self.assertFalse(
            Notification.objects.filter(
                pk__in=[n.pk for n in rendered], read_at__isnull=True
            ).exists()
        )
