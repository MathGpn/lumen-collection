import uuid
from unittest.mock import patch

from django.db import IntegrityError, transaction
from django.test import Client, TestCase
from django.urls import reverse

from game.gameplay import claim_objective, objective_cards, save_refuge, set_appearance
from game.models import (
    Creature,
    CreditMovement,
    Draw,
    ObjectiveClaim,
    OwnedCreature,
    Refuge,
    RefugeSlot,
    Wallet,
)
from game.services import EmailNotVerified, GameError, perform_draw

from .helpers import PASSWORD, make_user, seed_catalog


class GameplayTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        seed_catalog()
        cls.user = make_user()
        cls.other = make_user("other-gameplay@example.com")
        cls.mousse = Creature.objects.get(slug="mousse")

    def draw(self, count):
        with patch("game.services.choose_creature", return_value=self.mousse):
            for _ in range(count):
                perform_draw(self.user, uuid.uuid4())

    def populate_collection(self, count):
        for creature in Creature.objects.all()[:count]:
            OwnedCreature.objects.get_or_create(user=self.user, creature=creature)

    def test_objective_requires_progress_and_a_known_code(self):
        for code in ["first_steps", "missing"]:
            with self.subTest(code=code), self.assertRaises(GameError):
                claim_objective(self.user, code)
        self.assertFalse(ObjectiveClaim.objects.exists())
        self.assertFalse(OwnedCreature.objects.exists())
        self.assertEqual(Wallet.objects.get(user=self.user).balance, 10)

    def test_objective_grants_announced_creature_once_without_changing_draws_or_credits(self):
        self.draw(3)
        movements = CreditMovement.objects.count()
        claim, granted = claim_objective(self.user, "first_steps")
        replay, repeated = claim_objective(self.user, "first_steps")
        self.assertTrue(granted)
        self.assertFalse(repeated)
        self.assertEqual(claim.pk, replay.pk)
        self.assertEqual(claim.creature.slug, "sylve")
        self.assertEqual(
            OwnedCreature.objects.get(user=self.user, creature=claim.creature).count, 1
        )
        self.assertEqual(Draw.objects.count(), 3)
        self.assertEqual(Wallet.objects.get(user=self.user).balance, 7)
        self.assertEqual(CreditMovement.objects.count(), movements)
        self.assertFalse(objective_cards(self.user)[0]["ready"])
        self.assertTrue(objective_cards(self.user)[0]["claimed"])

    def test_all_three_thresholds_grant_their_announced_reward(self):
        Wallet.objects.filter(user=self.user).update(balance=50)
        for code, threshold, slug in [
            ("first_steps", 3, "sylve"),
            ("tidal_friend", 12, "ondine"),
            ("sunrise", 40, "helios"),
        ]:
            self.draw(threshold - self.user.draws.count())
            claim, granted = claim_objective(self.user, code)
            self.assertTrue(granted)
            self.assertEqual(claim.creature.slug, slug)
        self.assertEqual(self.user.draws.count(), 40)
        self.assertEqual(Wallet.objects.get(user=self.user).balance, 10)

    def test_reward_duplicate_preserves_appearance_and_counts_as_an_extra_copy(self):
        self.draw(3)
        sylve = Creature.objects.get(slug="sylve")
        owned = OwnedCreature.objects.create(
            user=self.user, creature=sylve, count=2, appearance="glow"
        )
        claim_objective(self.user, "first_steps")
        owned.refresh_from_db()
        self.assertEqual((owned.count, owned.appearance), (3, "glow"))

    def test_rewards_are_isolated_per_account(self):
        self.draw(3)
        with self.assertRaises(GameError):
            claim_objective(self.other, "first_steps")
        self.assertFalse(self.other.objective_claims.exists())

    def test_missing_reward_and_failed_claim_leave_inventory_unchanged(self):
        self.draw(3)
        Creature.objects.filter(slug="sylve").delete()
        with self.assertRaises(GameError):
            claim_objective(self.user, "first_steps")
        seed_catalog()
        with patch("game.gameplay.ObjectiveClaim.objects.create", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                claim_objective(self.user, "first_steps")
        self.assertFalse(self.user.collection.filter(creature__slug="sylve").exists())
        self.assertFalse(self.user.objective_claims.exists())

    def test_appearance_thresholds_keep_all_copies_and_credits(self):
        self.draw(1)
        with self.assertRaises(GameError):
            set_appearance(self.user, self.mousse.pk, "glow")
        self.draw(1)
        set_appearance(self.user, self.mousse.pk, "glow")
        with self.assertRaises(GameError):
            set_appearance(self.user, self.mousse.pk, "starlight")
        self.draw(2)
        owned = set_appearance(self.user, self.mousse.pk, "starlight")
        self.assertEqual(owned.count, 4)
        self.assertEqual(owned.appearance, "starlight")
        self.assertEqual(Wallet.objects.get(user=self.user).balance, 6)
        set_appearance(self.user, self.mousse.pk, "natural")
        with self.assertRaises(GameError):
            set_appearance(self.user, self.mousse.pk, "unknown")

    def test_appearance_cannot_modify_another_players_creature(self):
        self.draw(4)
        with self.assertRaises(GameError):
            set_appearance(self.other, self.mousse.pk, "glow")
        self.assertEqual(self.user.collection.get().appearance, "natural")

    def test_database_rejects_locked_or_unknown_appearances(self):
        owned = OwnedCreature.objects.create(user=self.user, creature=self.mousse)
        for appearance in ["glow", "starlight", "invalid"]:
            with self.subTest(appearance=appearance), self.assertRaises(IntegrityError):
                with transaction.atomic():
                    OwnedCreature.objects.filter(pk=owned.pk).update(appearance=appearance)

    def test_refuge_saves_reorders_and_removes_companions(self):
        self.populate_collection(8)
        companions = list(self.user.collection.order_by("pk")[:2])
        home = save_refuge(
            self.user,
            "Mon jardin",
            "coast",
            "stones",
            [companions[0].pk, None, companions[1].pk, None, None, None],
        )
        self.assertEqual(
            (home.name, home.theme, home.decoration), ("Mon jardin", "coast", "stones")
        )
        self.assertEqual(
            list(home.slots.values_list("position", "companion_id")),
            [(1, companions[0].pk), (3, companions[1].pk)],
        )
        save_refuge(self.user, "Mon jardin", "meadow", "none", [None] * 6)
        self.assertEqual(Refuge.objects.filter(user=self.user).count(), 1)
        self.assertFalse(home.slots.exists())
        self.assertEqual(self.user.collection.count(), 8)
        self.assertEqual(Wallet.objects.get(user=self.user).balance, 10)

    def test_invalid_refuge_changes_preserve_previous_layout(self):
        self.populate_collection(1)
        own = self.user.collection.get()
        other = OwnedCreature.objects.create(user=self.other, creature=self.mousse)
        home = save_refuge(self.user, "Chez moi", "meadow", "none", [own.pk] + [None] * 5)
        cases = [
            ("Chez moi", "night", "none", [own.pk] + [None] * 5),
            ("Chez moi", "meadow", "flowers", [own.pk] + [None] * 5),
            ("Chez moi", "meadow", "none", [other.pk] + [None] * 5),
            ("Chez moi", "meadow", "none", [own.pk, own.pk] + [None] * 4),
            ("Chez moi", "meadow", "none", [own.pk] * 7),
            (" ", "meadow", "none", [None] * 6),
            ("Chez moi", "unknown", "none", [None] * 6),
        ]
        for values in cases:
            with self.subTest(values=values), self.assertRaises(GameError):
                save_refuge(self.user, *values)
            home.refresh_from_db()
            self.assertEqual(home.name, "Chez moi")
            self.assertEqual(list(home.slots.values_list("companion_id", flat=True)), [own.pk])

    def test_twenty_species_unlock_night_and_lanterns(self):
        self.populate_collection(20)
        home = save_refuge(self.user, "Sous les étoiles", "night", "lanterns", [None] * 6)
        self.assertEqual((home.theme, home.decoration), ("night", "lanterns"))

    def test_unverified_account_cannot_claim_customize_or_save(self):
        self.draw(3)
        own = self.user.collection.get()
        self.user.email_verified = False
        self.user.save(update_fields=["email_verified"])
        for operation in [
            lambda: claim_objective(self.user, "first_steps"),
            lambda: set_appearance(self.user, self.mousse.pk, "glow"),
            lambda: save_refuge(self.user, "Mon refuge", "meadow", "none", [own.pk] + [None] * 5),
        ]:
            with self.assertRaises(EmailNotVerified):
                operation()
        self.assertFalse(ObjectiveClaim.objects.exists())
        self.assertFalse(Refuge.objects.exists())

    def test_pages_and_post_workflow_show_persistent_customizations(self):
        self.draw(4)
        own = self.user.collection.get()
        self.client.force_login(self.user)
        for name in ["collection", "objectives", "refuge", "play", "rules"]:
            with self.subTest(page=name):
                self.assertEqual(self.client.get(reverse(name)).status_code, 200)
        response = self.client.post(
            reverse("appearance", args=[self.mousse.pk]), {"appearance": "starlight"}
        )
        self.assertRedirects(response, reverse("collection"))
        response = self.client.post(
            reverse("refuge"),
            {"name": "Mon jardin", "theme": "meadow", "decoration": "none", "slot_2": own.pk},
        )
        self.assertRedirects(response, reverse("refuge"))
        response = self.client.get(reverse("refuge"))
        self.assertContains(response, "Mon jardin")
        self.assertContains(response, "appearance-starlight")
        self.assertContains(response, "Modifier l'emplacement 2, Mousse")
        self.assertEqual(
            self.client.get(reverse("objective_reward", args=["first_steps"])).status_code, 405
        )
        response = self.client.post(reverse("objective_reward", args=["first_steps"]))
        self.assertRedirects(response, reverse("objectives"))
        self.assertContains(self.client.get(reverse("objectives")), "Récompense reçue")

    def test_refuge_form_rejects_other_account_and_locked_theme(self):
        own = OwnedCreature.objects.create(user=self.other, creature=self.mousse)
        self.client.force_login(self.user)
        response = self.client.post(
            reverse("refuge"),
            {"name": "Mon jardin", "theme": "night", "decoration": "none", "slot_1": own.pk},
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("theme", response.context["form"].errors)
        self.assertIn("slot_1", response.context["form"].errors)
        self.assertFalse(Refuge.objects.exists())

    def test_new_actions_require_login_and_csrf(self):
        paths = [
            reverse("objective_reward", args=["first_steps"]),
            reverse("appearance", args=[self.mousse.pk]),
            reverse("refuge"),
        ]
        client = Client(enforce_csrf_checks=True)
        for path in paths:
            self.assertEqual(self.client.post(path).status_code, 302)
        client.force_login(self.user)
        for path in paths:
            self.assertEqual(client.post(path).status_code, 403)

    def test_account_deletion_removes_rewards_and_refuge(self):
        self.draw(3)
        claim_objective(self.user, "first_steps")
        own = self.user.collection.first()
        save_refuge(self.user, "Mon refuge", "meadow", "none", [own.pk] + [None] * 5)
        self.client.force_login(self.user)
        self.client.post(reverse("account"), {"password": PASSWORD, "confirm": "on"})
        self.assertFalse(ObjectiveClaim.objects.exists())
        self.assertFalse(Refuge.objects.exists())
        self.assertFalse(RefugeSlot.objects.exists())
