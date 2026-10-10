from django.db import IntegrityError, transaction
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from game import market
from game.models import Creature, Discovery, DiscoveryReaction, FixedSale, OwnedCreature, TradeOffer
from game.reactions import reaction_options, record_reaction
from game.services import GameError

from .helpers import make_user, seed_catalog


class CompatiblePlayerTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        seed_catalog()
        cls.user = make_user("matching@example.invalid")
        cls.partner = make_user("matching-partner@example.invalid")
        cls.third = make_user("matching-third@example.invalid")
        cls.common = Creature.objects.get(slug="mousse")
        cls.rare = Creature.objects.get(slug="astral")
        cls.legendary = Creature.objects.get(slug="helios")
        cls.other_common = (
            Creature.objects.filter(rarity="common").exclude(pk=cls.common.pk).first()
        )
        OwnedCreature.objects.create(user=cls.user, creature=cls.common, count=2)
        OwnedCreature.objects.create(user=cls.partner, creature=cls.rare, count=2)
        for creature in (cls.common, cls.rare):
            OwnedCreature.objects.create(user=cls.third, creature=creature, count=2)

    def test_finds_mutually_useful_partners_with_species_counts(self):
        players = market.compatible_players(self.user)
        self.assertEqual([player.pk for player in players], [self.partner.pk])
        self.assertEqual(
            (players[0].give_count, players[0].receive_count, players[0].match_count), (1, 1, 1)
        )
        OwnedCreature.objects.filter(user=self.partner).update(count=5)
        self.assertEqual(market.compatible_players(self.user)[0].receive_count, 1)

    def test_last_copies_and_one_sided_matches_are_excluded(self):
        OwnedCreature.objects.filter(user=self.partner).update(count=1)
        self.assertEqual(market.compatible_players(self.user), [])
        OwnedCreature.objects.filter(user=self.partner).update(count=2)
        OwnedCreature.objects.create(user=self.partner, creature=self.common, count=1)
        self.assertEqual(market.compatible_players(self.user), [])
        OwnedCreature.objects.filter(user=self.partner, creature=self.common).delete()
        OwnedCreature.objects.create(user=self.user, creature=self.rare, count=1)
        self.assertEqual(market.compatible_players(self.user), [])

    def test_reservations_are_excluded_on_both_sides(self):
        for owner, creature, wanted in (
            (self.user, self.common, self.rare),
            (self.partner, self.rare, self.common),
        ):
            for kind in ("trade", "auction", "sale"):
                with self.subTest(owner=owner.pk, kind=kind):
                    if kind == "trade":
                        reservation = market.create_trade(
                            owner, self.third.pk, creature.pk, wanted.pk
                        )
                    elif kind == "auction":
                        reservation = market.create_auction(owner, creature.pk, 3)
                    else:
                        reservation = FixedSale.objects.create(
                            seller=owner, creature=creature, price=3
                        )
                    self.assertEqual(market.compatible_players(self.user), [])
                    reservation.delete()

    def test_combined_reservations_keep_a_partner_until_the_last_surplus_is_reserved(self):
        OwnedCreature.objects.filter(user=self.partner).update(count=5)
        market.create_trade(self.partner, self.third.pk, self.rare.pk, self.common.pk)
        market.create_auction(self.partner, self.rare.pk, 3)
        FixedSale.objects.create(seller=self.partner, creature=self.rare, price=3)
        self.assertEqual(market.compatible_players(self.user)[0].receive_count, 1)
        FixedSale.objects.create(seller=self.partner, creature=self.rare, price=3)
        self.assertEqual(market.compatible_players(self.user), [])

    def test_expired_trade_no_longer_hides_a_partner(self):
        trade = market.create_trade(self.partner, self.third.pk, self.rare.pk, self.common.pk)
        TradeOffer.objects.filter(pk=trade.pk).update(expires_at=timezone.now())
        self.assertEqual([p.pk for p in market.compatible_players(self.user)], [self.partner.pk])

    def test_rank_is_balanced_bounded_and_ties_are_stable(self):
        OwnedCreature.objects.create(user=self.user, creature=self.other_common, count=2)
        better = make_user("matching-better@example.invalid")
        for creature in (self.rare, self.legendary):
            OwnedCreature.objects.create(user=better, creature=creature, count=2)
        for index in range(7):
            other = make_user(f"matching-extra-{index}@example.invalid")
            OwnedCreature.objects.create(user=other, creature=self.rare, count=2)
        players = market.compatible_players(self.user, limit=2)
        self.assertEqual([p.pk for p in players], [better.pk, self.partner.pk])
        self.assertEqual(players[0].match_count, 2)
        self.assertEqual(len(market.compatible_players(self.user)), 6)

    def test_matching_uses_five_queries_regardless_of_player_count(self):
        for index in range(5):
            other = make_user(f"matching-queries-{index}@example.invalid")
            OwnedCreature.objects.create(user=other, creature=self.rare, count=2)
        with self.assertNumQueries(5):
            players = market.compatible_players(self.user)
        self.assertEqual(len(players), 6)

    def test_self_inactive_and_unverified_accounts_are_excluded(self):
        for field in ("is_active", "email_verified"):
            with self.subTest(field=field):
                setattr(self.partner, field, False)
                self.partner.save(update_fields=[field])
                self.assertEqual(market.compatible_players(self.user), [])
                setattr(self.partner, field, True)
                self.partner.save(update_fields=[field])
        self.user.email_verified = False
        self.assertEqual(market.compatible_players(self.user), [])

    def test_market_shows_compatible_players_without_creating_proposals(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("trades"))
        self.assertContains(response, "Des joueurs compatibles avec ta collection")
        self.assertContains(response, self.partner.display_name)
        self.assertContains(response, f"?player={self.partner.pk}#echanges")
        self.assertNotContains(response, self.partner.email)
        self.assertFalse(TradeOffer.objects.exists())


class DiscoveryReactionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        seed_catalog()
        cls.author = make_user("reaction-author@example.invalid")
        cls.user = make_user("reaction-reader@example.invalid")
        cls.third = make_user("reaction-third@example.invalid")
        creature = Creature.objects.get(slug="helios")
        owned = OwnedCreature.objects.create(user=cls.author, creature=creature)
        cls.event = Discovery.objects.create(companion=owned, source="draw")

    def url(self, event=None):
        return reverse("discovery_react", args=[(event or self.event).pk])

    def test_replays_changes_and_removals_keep_one_reaction_per_player(self):
        for kind, _ in DiscoveryReaction.KINDS:
            record_reaction(self.user, self.event.pk, kind)
            record_reaction(self.user, self.event.pk, kind)
            self.assertEqual(DiscoveryReaction.objects.count(), 1)
            self.assertEqual(DiscoveryReaction.objects.get().kind, kind)
        record_reaction(self.user, self.event.pk, "bravo", "remove")
        self.assertEqual(DiscoveryReaction.objects.get().kind, "wanted")
        for _ in range(2):
            record_reaction(self.user, self.event.pk, "wanted", "remove")
        self.assertFalse(DiscoveryReaction.objects.exists())

    def test_counts_and_selected_reaction_are_private_and_batched(self):
        record_reaction(self.user, self.event.pk, "bravo")
        record_reaction(self.third, self.event.pk, "bravo")
        with self.assertNumQueries(2):
            options = reaction_options([self.event], self.user)[self.event.pk]
        self.assertEqual(
            [(o["count"], o["selected"]) for o in options], [(2, True), (0, False), (0, False)]
        )
        record_reaction(self.user, self.event.pk, "lucky")
        options = reaction_options([self.event], self.third)[self.event.pk]
        self.assertEqual(
            [(o["count"], o["selected"]) for o in options], [(1, True), (1, False), (0, False)]
        )
        self.third.is_active = False
        self.third.save(update_fields=["is_active"])
        self.assertEqual(reaction_options([self.event], self.user)[self.event.pk][0]["count"], 0)

    def test_database_rejects_duplicate_and_invalid_reactions(self):
        DiscoveryReaction.objects.create(user=self.user, discovery=self.event, kind="bravo")
        with self.assertRaises(IntegrityError), transaction.atomic():
            DiscoveryReaction.objects.create(user=self.user, discovery=self.event, kind="wanted")
        with self.assertRaises(IntegrityError), transaction.atomic():
            DiscoveryReaction.objects.create(user=self.third, discovery=self.event, kind="invalid")

    def test_self_unverified_and_invalid_actions_are_rejected(self):
        for user, kind, action in (
            (self.author, "bravo", "set"),
            (self.user, "invalid", "set"),
            (self.user, "bravo", "toggle"),
        ):
            with self.subTest(user=user.pk, kind=kind, action=action), self.assertRaises(GameError):
                record_reaction(user, self.event.pk, kind, action)
        self.user.email_verified = False
        self.user.save(update_fields=["email_verified"])
        with self.assertRaises(GameError):
            record_reaction(self.user, self.event.pk, "bravo")
        self.assertFalse(DiscoveryReaction.objects.exists())

    def test_hidden_discoveries_reject_reactions(self):
        self.event.source = "objective"
        self.event.save(update_fields=["source"])
        self.client.force_login(self.user)
        self.assertEqual(self.client.post(self.url(), {"kind": "bravo"}).status_code, 404)
        self.event.source = "draw"
        self.event.save(update_fields=["source"])
        self.author.is_active = False
        self.author.save(update_fields=["is_active"])
        with self.assertRaises(GameError):
            record_reaction(self.user, self.event.pk, "bravo")
        self.assertEqual(self.client.post(self.url(), {"kind": "bravo"}).status_code, 404)
        self.assertFalse(DiscoveryReaction.objects.exists())

    def test_endpoint_authentication_csrf_validation_and_rate_limit(self):
        self.assertEqual(self.client.post(self.url(), {"kind": "bravo"}).status_code, 302)
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(self.url()).status_code, 405)
        csrf = Client(enforce_csrf_checks=True)
        csrf.force_login(self.user)
        self.assertEqual(csrf.post(self.url(), {"kind": "bravo"}).status_code, 403)
        self.assertEqual(
            self.client.post(
                self.url(), {"kind": "invalid"}, HTTP_ACCEPT="application/json"
            ).status_code,
            400,
        )
        self.user.email_verified = False
        self.user.save(update_fields=["email_verified"])
        self.assertEqual(
            self.client.post(
                self.url(), {"kind": "bravo"}, HTTP_ACCEPT="application/json"
            ).status_code,
            403,
        )
        self.user.email_verified = True
        self.user.save(update_fields=["email_verified"])
        for _ in range(38):
            self.assertEqual(self.client.post(self.url(), {"kind": "bravo"}).status_code, 302)
        self.assertEqual(self.client.post(self.url(), {"kind": "bravo"}).status_code, 429)
        self.assertEqual(DiscoveryReaction.objects.count(), 1)

    def test_json_response_and_html_fallback_preserve_page_without_external_redirect(self):
        self.client.force_login(self.user)
        response = self.client.post(self.url(), {"kind": "wanted"}, HTTP_ACCEPT="application/json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["reactions"][2]["count"], 1)
        self.assertTrue(response.json()["reactions"][2]["selected"])
        self.assertNotContains(response, self.user.email)
        self.assertNotContains(response, self.author.email)
        response = self.client.post(self.url(), {"kind": "bravo", "page": "2"})
        self.assertEqual(response.url, f"{reverse('echoes')}?page=2#echo-{self.event.pk}")
        response = self.client.post(
            self.url(), {"kind": "bravo", "page": "https://example.invalid"}
        )
        self.assertEqual(response.url, f"{reverse('echoes')}?page=1#echo-{self.event.pk}")

    def test_feed_marks_selection_and_author_only_sees_counts(self):
        record_reaction(self.user, self.event.pk, "bravo")
        self.client.force_login(self.user)
        response = self.client.get(reverse("echoes"))
        self.assertContains(response, 'aria-pressed="true"')
        self.assertContains(response, "Bravo : 1 réaction")
        self.client.force_login(self.author)
        response = self.client.get(reverse("echoes"))
        self.assertContains(response, 'class="echo-reaction reaction-summary"', count=3)
        self.assertNotContains(response, 'data-kind="bravo"')

    def test_reactions_are_removed_with_reactor_or_discovery_author(self):
        record_reaction(self.user, self.event.pk, "bravo")
        record_reaction(self.third, self.event.pk, "wanted")
        self.user.delete()
        self.assertEqual(DiscoveryReaction.objects.count(), 1)
        self.author.delete()
        self.assertFalse(DiscoveryReaction.objects.exists())
