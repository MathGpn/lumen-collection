from collections import Counter
from pathlib import Path

from django.conf import settings
from django.test import TestCase
from django.urls import reverse

from game.catalog import CATALOG, RARITIES, RARITY_ORDER
from game.forms import RefugeForm
from game.gameplay import save_refuge
from game.models import Creature, OwnedCreature, Refuge, User

from .helpers import make_user, seed_catalog


class ExpansionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        seed_catalog()
        cls.viewer = make_user("viewer@example.invalid")
        cls.owner = make_user("owner@example.invalid")
        cls.first = OwnedCreature.objects.create(
            user=cls.owner, creature=Creature.objects.get(slug="mousse"), count=20
        )
        cls.second = OwnedCreature.objects.create(
            user=cls.owner, creature=Creature.objects.get(slug="eternite")
        )
        save_refuge(
            cls.owner,
            "Le jardin des étoiles",
            "meadow",
            "none",
            [cls.first.pk, None, None, None, None, None],
        )

    def setUp(self):
        self.client.force_login(self.viewer)

    def test_catalog_has_100_unique_species_and_art(self):
        self.assertEqual(len(CATALOG), 100)
        self.assertEqual(Creature.objects.count(), 100)
        self.assertEqual(len({entry[0] for entry in CATALOG}), 100)
        self.assertEqual(sum(weight for _, _, weight in RARITIES), 100)
        self.assertEqual(
            Counter(c.rarity for c in Creature.objects.all()),
            {
                "common": 30,
                "uncommon": 25,
                "rare": 20,
                "epic": 12,
                "legendary": 8,
                "superlegend": 5,
            },
        )
        for creature in Creature.objects.all():
            self.assertTrue((Path(settings.BASE_DIR) / "static" / creature.image_path).exists())

    def test_collection_sorted_and_all_rarities_filterable(self):
        response = self.client.get(reverse("collection"))
        ranks = [RARITY_ORDER[c.rarity] for c in response.context["creatures"]]
        self.assertEqual(ranks, sorted(ranks))
        for rarity, _, _ in RARITIES:
            response = self.client.get(reverse("collection"), {"rarete": rarity})
            self.assertTrue(response.context["creatures"])
            self.assertTrue(all(c.rarity == rarity for c in response.context["creatures"]))

    def test_ranking_counts_species_and_shares_ties(self):
        third = make_user("third@example.invalid")
        for owned in (self.first, self.second):
            OwnedCreature.objects.create(user=third, creature=owned.creature)
        inactive = make_user("inactive@example.invalid")
        User.objects.filter(pk=inactive.pk).update(is_active=False)
        response = self.client.get(reverse("leaderboard"))
        rows = list(response.context["page"])
        self.assertEqual(
            [(p.pk, p.discovered, p.rank) for p in rows],
            [
                (self.owner.pk, 2, 1),
                (third.pk, 2, 1),
                (self.viewer.pk, 0, 3),
            ],
        )
        self.assertEqual(response.context["my_rank"], 3)
        for player in (self.owner, third, self.viewer, inactive):
            self.assertNotContains(response, player.email)

    def test_ties_keep_their_rank_across_pages(self):
        User.objects.bulk_create([User(email=f"rank-{i}@example.invalid") for i in range(35)])
        response = self.client.get(reverse("leaderboard"), {"page": 2})
        self.assertTrue(response.context["page"])
        self.assertTrue(all(p.rank == 2 for p in response.context["page"]))

    def test_visits_are_read_only_and_show_the_owner(self):
        response = self.client.get(reverse("player_collection", args=[self.owner.pk]))
        self.assertEqual(response.context["discovered"], 2)
        self.assertContains(response, "Mousse")
        self.assertNotContains(response, 'class="appearance-form"')
        response = self.client.get(reverse("player_refuge", args=[self.owner.pk]))
        self.assertContains(response, "Le jardin des étoiles")
        self.assertContains(response, "Mousse")
        self.assertNotContains(response, 'id="refuge-editor"')
        self.assertNotContains(response, self.owner.email)
        response = self.client.post(
            reverse("player_refuge", args=[self.owner.pk]),
            {
                "name": "Changed",
                "theme": "meadow",
                "decoration": "none",
            },
        )
        self.assertEqual(response.status_code, 405)
        self.assertEqual(Refuge.objects.get(user=self.owner).name, "Le jardin des étoiles")

    def test_empty_missing_and_inactive_profiles(self):
        response = self.client.get(reverse("player_refuge", args=[self.viewer.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Refuge.objects.filter(user=self.viewer).exists())
        User.objects.filter(pk=self.owner.pk).update(is_active=False)
        for route in ("player_collection", "player_refuge"):
            self.assertEqual(self.client.get(reverse(route, args=[self.owner.pk])).status_code, 404)
            self.assertEqual(self.client.get(reverse(route, args=[999999])).status_code, 404)
        self.client.logout()
        self.assertEqual(self.client.get(reverse("leaderboard")).status_code, 302)

    def test_refuge_choices_exclude_companions_in_other_slots(self):
        form = RefugeForm(self.owner, initial={"slot_1": self.first.pk})
        self.assertIn(self.first, form.fields["slot_1"].queryset)
        self.assertNotIn(self.first, form.fields["slot_2"].queryset)
        self.assertIn(self.second, form.fields["slot_2"].queryset)
        self.assertFalse(form.fields["slot_2"].queryset.filter(user=self.viewer).exists())

    def test_refuge_allows_swaps_but_rejects_duplicates(self):
        data = {
            "name": "Refuge",
            "theme": "meadow",
            "decoration": "none",
            "slot_1": self.second.pk,
            "slot_2": self.first.pk,
        }
        self.assertTrue(RefugeForm(self.owner, data, initial={"slot_1": self.first.pk}).is_valid())
        data["slot_2"] = self.second.pk
        self.assertFalse(RefugeForm(self.owner, data).is_valid())
