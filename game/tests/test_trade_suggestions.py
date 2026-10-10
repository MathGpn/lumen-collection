import uuid

from django.test import TestCase
from django.urls import reverse

from game import market
from game.market_forms import TradeForm
from game.models import Auction, Creature, FixedSale, OwnedCreature, TradeOffer

from .helpers import make_user, seed_catalog


class TradeSuggestionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        seed_catalog()
        cls.user = make_user("suggestions@example.invalid")
        cls.partner = make_user("suggestions-partner@example.invalid")
        cls.third = make_user("suggestions-third@example.invalid")
        cls.common = Creature.objects.get(slug="mousse")
        cls.rare = Creature.objects.get(slug="astral")
        cls.other_common = (
            Creature.objects.filter(rarity="common").exclude(pk=cls.common.pk).first()
        )
        cls.legendary = Creature.objects.get(slug="helios")
        OwnedCreature.objects.create(user=cls.user, creature=cls.common, count=2)
        OwnedCreature.objects.create(user=cls.partner, creature=cls.rare, count=2)
        for creature in (cls.common, cls.rare):
            OwnedCreature.objects.create(user=cls.third, creature=creature, count=2)

    def test_mutual_missing_species_are_suggested_and_preselected(self):
        form = TradeForm(self.user, self.partner)
        self.assertEqual(form.suggestions, [{"offered": self.common, "wanted": self.rare}])
        self.assertEqual(form.initial["offered"], self.common.pk)
        self.assertEqual(form.initial["wanted"], self.rare.pk)
        self.assertIn("Lui manque", str(form["offered"]))
        self.assertIn("Te manque", str(form["wanted"]))

    def test_owned_species_stay_available_manually_after_useful_duplicates(self):
        OwnedCreature.objects.create(user=self.partner, creature=self.common, count=1)
        OwnedCreature.objects.create(user=self.user, creature=self.other_common, count=2)
        form = TradeForm(self.user, self.partner)
        self.assertEqual([s["offered"] for s in form.suggestions], [self.other_common])
        self.assertEqual(list(form.fields["offered"].queryset), [self.other_common, self.common])
        data = {
            "recipient": self.partner.pk,
            "offered": self.common.pk,
            "wanted": self.rare.pk,
            "request_id": uuid.uuid4(),
        }
        self.assertTrue(TradeForm(self.user, self.partner, data).is_valid())

    def test_pairs_with_closer_rarities_rank_first_and_list_is_bounded(self):
        OwnedCreature.objects.create(user=self.partner, creature=self.other_common, count=2)
        OwnedCreature.objects.create(user=self.user, creature=self.legendary, count=2)
        form = TradeForm(self.user, self.partner)
        self.assertEqual(form.suggestions[0], {"offered": self.common, "wanted": self.other_common})
        species = list(Creature.objects.all()[:10])
        self.assertEqual(len(market.suggested_trades(species, species)), 6)

    def test_all_reservation_types_are_excluded_on_both_sides(self):
        for owner, creature, other_creature in (
            (self.user, self.common, self.rare),
            (self.partner, self.rare, self.common),
        ):
            for kind in ("trade", "auction", "sale"):
                with self.subTest(owner=owner.pk, kind=kind):
                    if kind == "trade":
                        reservation = market.create_trade(
                            owner, self.third.pk, creature.pk, other_creature.pk
                        )
                    elif kind == "auction":
                        reservation = market.create_auction(owner, creature.pk, 3)
                    else:
                        reservation = FixedSale.objects.create(
                            seller=owner, creature=creature, price=3
                        )
                    self.assertEqual(TradeForm(self.user, self.partner).suggestions, [])
                    reservation.delete()

    def test_last_copies_and_one_sided_benefits_do_not_produce_suggestions(self):
        OwnedCreature.objects.filter(user=self.partner, creature=self.rare).update(count=1)
        self.assertEqual(TradeForm(self.user, self.partner).suggestions, [])
        OwnedCreature.objects.filter(user=self.partner, creature=self.rare).update(count=2)
        OwnedCreature.objects.create(user=self.user, creature=self.rare, count=1)
        self.assertEqual(TradeForm(self.user, self.partner).suggestions, [])
        self.client.force_login(self.user)
        response = self.client.get(reverse("trades"), {"player": self.partner.pk})
        self.assertContains(response, "Aucun échange de doublons disponibles")
        self.assertContains(response, 'id="trade-form"')

    def test_chosen_suggestion_prefills_without_creating_a_trade(self):
        OwnedCreature.objects.create(user=self.partner, creature=self.other_common, count=2)
        self.client.force_login(self.user)
        response = self.client.get(
            reverse("trades"),
            {"player": self.partner.pk, "offered": self.common.pk, "wanted": self.rare.pk},
        )
        self.assertContains(response, "Des échanges qui complètent vos collections")
        self.assertEqual(response.context["trade_form"]["wanted"].value(), str(self.rare.pk))
        self.assertFalse(TradeOffer.objects.exists())
        self.assertFalse(Auction.objects.exists())
        self.assertFalse(FixedSale.objects.exists())
        self.assertNotContains(response, self.partner.email)

    def test_bound_form_keeps_choices_and_invalid_prefills_are_discarded(self):
        OwnedCreature.objects.create(user=self.partner, creature=self.other_common, count=2)
        form = TradeForm(
            self.user,
            self.partner,
            {
                "recipient": self.partner.pk,
                "offered": self.common.pk,
                "wanted": self.rare.pk,
                "request_id": "invalid",
            },
        )
        self.assertFalse(form.is_valid())
        self.assertEqual(form["wanted"].value(), self.rare.pk)
        unbound = TradeForm(self.user, self.partner, initial={"offered": "bad", "wanted": -1})
        self.assertEqual(unbound.initial["offered"], self.common.pk)
        self.assertEqual(unbound.initial["wanted"], self.other_common.pk)

    def test_invalid_partners_have_no_suggestions(self):
        self.client.force_login(self.user)
        self.partner.email_verified = False
        self.partner.save(update_fields=["email_verified"])
        for player in (self.user.pk, self.partner.pk, "invalid"):
            with self.subTest(player=player):
                response = self.client.get(reverse("trades"), {"player": player})
                self.assertEqual(response.context["trade_suggestions"], [])
                self.assertNotContains(response, 'id="trade-form"')
