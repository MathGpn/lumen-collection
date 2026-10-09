import re
import uuid
from datetime import datetime, timedelta
from datetime import timezone as dt_timezone
from unittest.mock import patch

from django.core import mail, signing
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from game.forms import SignupForm
from game.models import Creature, CreditMovement, Draw, OwnedCreature, RateBucket, User, Wallet
from game.services import (
    GameError,
    claim_daily,
    consume_rate,
    perform_draw,
    send_verification,
    verify_email,
)

from .helpers import PASSWORD, make_user, seed_catalog


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class AccountTests(TestCase):
    def setUp(self):
        seed_catalog()
        self.user = make_user()

    def test_signup_requires_adult_confirmation(self):
        form = SignupForm(
            {"email": "new@example.com", "password1": PASSWORD, "password2": PASSWORD}
        )
        self.assertFalse(form.is_valid())
        self.assertIn("adult", form.errors)

    def test_signup_sends_verification_and_grants_welcome(self):
        response = self.client.post(
            reverse("signup"),
            {
                "email": "NEW@EXAMPLE.COM",
                "password1": PASSWORD,
                "password2": PASSWORD,
                "nickname": "NouvelExplorateur",
                "adult": "on",
            },
        )
        self.assertRedirects(response, reverse("play"))
        user = User.objects.get(email="new@example.com")
        self.assertFalse(user.email_verified)
        self.assertEqual(user.wallet.balance, 10)
        self.assertEqual(len(mail.outbox), 1)
        token = re.search(r"/compte/verifier/([^/]+)/", mail.outbox[0].body).group(1)
        self.client.get(reverse("verify_email", args=[token]))
        user.refresh_from_db()
        self.assertFalse(user.email_verified, "Mail scanner GETs must not verify accounts")
        self.client.post(reverse("verify_email", args=[token]))
        user.refresh_from_db()
        self.assertTrue(user.email_verified)
        with self.assertRaises(GameError):
            verify_email(token)
        self.assertEqual(
            CreditMovement.objects.filter(wallet=user.wallet, kind="welcome").count(), 1
        )

    def test_invalid_expired_and_deleted_account_verification(self):
        with self.assertRaises(GameError):
            verify_email("bad-token")
        pending = make_user("waiting@example.com", verified=False)
        send_verification(pending)
        token = re.search(r"/compte/verifier/([^/]+)/", mail.outbox[0].body).group(1)
        with patch(
            "django.core.signing.time.time", return_value=timezone.now().timestamp() + 86401
        ):
            with self.assertRaises(GameError):
                verify_email(token)
        pending.delete()
        with self.assertRaises(GameError):
            verify_email(token)

    def test_signed_but_malformed_payload_is_rejected(self):
        for payload in [{}, {"id": "not-an-id", "email": self.user.email}, []]:
            token = signing.dumps(payload, salt="lumen.verify")
            with self.assertRaises(GameError):
                verify_email(token)

    def test_email_failure_leaves_account_recoverable(self):
        with patch("game.views.send_verification", side_effect=RuntimeError):
            response = self.client.post(
                reverse("signup"),
                {
                    "email": "recoverable@example.com",
                    "password1": PASSWORD,
                    "password2": PASSWORD,
                    "nickname": "NouvelExplorateur",
                    "adult": "on",
                },
            )
        self.assertRedirects(response, reverse("play"))
        self.assertEqual(User.objects.get(email="recoverable@example.com").wallet.balance, 10)

    def test_case_insensitive_login_and_wrong_password(self):
        response = self.client.post(
            reverse("login"), {"username": self.user.email.upper(), "password": PASSWORD}
        )
        self.assertRedirects(response, reverse("play"))
        self.client.logout()
        response = self.client.post(
            reverse("login"), {"username": self.user.email, "password": "wrong"}
        )
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_reset_email_and_complete_password_change(self):
        response = self.client.post(reverse("password_reset"), {"email": self.user.email})
        self.assertRedirects(response, reverse("password_reset_done"))
        self.assertEqual(len(mail.outbox), 1)
        url = re.search(r"https?://[^\s]+", mail.outbox[0].body).group(0)
        path = url.split("8000", 1)[-1] if "8000" in url else re.search(r"/compte/.*", url).group(0)
        response = self.client.get(path)
        confirm_url = response.url
        new_password = "Autre!Foret2027"
        response = self.client.post(
            confirm_url, {"new_password1": new_password, "new_password2": new_password}
        )
        self.assertRedirects(response, reverse("password_reset_complete"))
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(new_password))
        response = self.client.get(path)
        self.assertContains(response, "Ce lien a expiré")

    def test_unknown_reset_email_has_same_confirmation(self):
        response = self.client.post(reverse("password_reset"), {"email": "absent@example.com"})
        self.assertRedirects(response, reverse("password_reset_done"))
        self.assertEqual(len(mail.outbox), 0)

    def test_isolation_and_pages_render(self):
        other = make_user("other@example.com")
        perform_draw(other, uuid.uuid4())
        self.client.force_login(self.user)
        response = self.client.get(reverse("collection"))
        self.assertEqual(response.context["discovered"], 0)
        response = self.client.get(reverse("history"))
        self.assertEqual(response.context["page"].paginator.count, 0)
        for name in [
            "home",
            "play",
            "collection",
            "history",
            "account",
            "rules",
            "privacy",
            "password_reset",
        ]:
            with self.subTest(name=name):
                response = self.client.get(reverse(name))
                self.assertEqual(response.status_code, 200)
                self.assertIn("default-src 'self'", response["Content-Security-Policy"])
                self.assertEqual(response["Cache-Control"], "no-store")

    def test_rarity_filter_and_pagination(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("collection"), {"rarete": "rare"})
        self.assertEqual(len(response.context["creatures"]), 20)
        response = self.client.get(reverse("collection"), {"rarete": "invalid"})
        self.assertEqual(len(response.context["creatures"]), 100)
        self.assertEqual(response.context["selected_rarity"], "")
        Wallet.objects.filter(user=self.user).update(balance=30)
        for _ in range(21):
            perform_draw(self.user, uuid.uuid4())
        response = self.client.get(reverse("history"), {"page": "2"})
        self.assertEqual(len(response.context["page"]), 1)

    def test_collection_progress_uses_full_catalog_even_when_filtered(self):
        for creature in Creature.objects.all()[:20]:
            OwnedCreature.objects.create(user=self.user, creature=creature)
        self.client.force_login(self.user)
        for query in [{}, {"rarete": "legendary"}]:
            with self.subTest(query=query):
                response = self.client.get(reverse("collection"), query)
                self.assertEqual(len(response.context["progress_steps"]), 100)
                self.assertEqual(sum(response.context["progress_steps"]), 20)
                self.assertContains(response, 'aria-valuemax="100"')
                self.assertContains(response, 'aria-valuenow="20"')
                self.assertContains(response, 'class="is-discovered"', count=20)

    def test_play_empty_balance_message_depends_on_daily_bonus(self):
        self.client.force_login(self.user)
        Wallet.objects.filter(user=self.user).update(balance=0)
        response = self.client.get(reverse("play"))
        self.assertContains(response, "Réclame ton bonus quotidien pour continuer")
        claim_daily(self.user)
        Wallet.objects.filter(user=self.user).update(balance=0)
        response = self.client.get(reverse("play"))
        self.assertContains(response, "Prochain bonus à minuit, heure de Paris.")
        self.assertNotContains(response, "Réclame ton bonus quotidien pour continuer")

    def test_play_unverified_account_explains_disabled_actions(self):
        self.user.email_verified = False
        self.user.save(update_fields=["email_verified"])
        self.client.force_login(self.user)
        response = self.client.get(reverse("play"))
        self.assertContains(response, "Vérifie ton adresse email pour ouvrir une capsule.")
        self.assertContains(response, "Vérifie ton email pour recevoir le bonus")
        self.assertNotContains(response, "Bonus reçu aujourd'hui")

    def test_play_duplicate_heading_survives_reload(self):
        creature = Creature.objects.get(slug="mousse")
        with patch("game.services.choose_creature", return_value=creature):
            perform_draw(self.user, uuid.uuid4())
            perform_draw(self.user, uuid.uuid4())
        self.client.force_login(self.user)
        response = self.client.get(reverse("play"))
        self.assertContains(response, "Les retrouvailles font aussi plaisir.")
        self.assertNotContains(response, "Un nouvel ami dans l'archipel.")

    def test_draw_json_reports_current_state_after_last_credit_and_on_rejection(self):
        self.client.force_login(self.user)
        claim_daily(self.user)
        Wallet.objects.filter(user=self.user).update(balance=1)
        request_id = str(uuid.uuid4())
        data = self.client.post(
            reverse("draw"), {"request_id": request_id}, HTTP_ACCEPT="application/json"
        ).json()
        self.assertEqual(data["balance"], 0)
        self.assertFalse(data["daily_available"])
        self.assertTrue(data["email_verified"])
        self.assertIn("Prochain bonus à minuit", data["draw_message"])
        replay = self.client.post(
            reverse("draw"), {"request_id": request_id}, HTTP_ACCEPT="application/json"
        ).json()
        self.assertEqual(data["id"], replay["id"])
        self.assertEqual(Draw.objects.filter(user=self.user).count(), 1)
        response = self.client.post(
            reverse("draw"), {"request_id": uuid.uuid4()}, HTTP_ACCEPT="application/json"
        )
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["balance"], 0)
        self.assertIn("Prochain bonus à minuit", response.json()["draw_message"])

    def test_game_actions_require_post_and_login(self):
        for name in ["play", "collection", "history", "account", "draw", "daily"]:
            response = self.client.get(reverse(name))
            self.assertEqual(response.status_code, 302)
        self.client.force_login(self.user)
        for name in ["draw", "daily", "resend_verification", "logout"]:
            self.assertEqual(self.client.get(reverse(name)).status_code, 405)

    def test_csrf_required_for_draw_and_daily(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)
        for name in ["draw", "daily"]:
            self.assertEqual(
                client.post(reverse(name), {"request_id": uuid.uuid4()}).status_code, 403
            )
        client.get(reverse("play"))
        response = client.post(
            reverse("draw"),
            {"request_id": uuid.uuid4()},
            HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value,
            HTTP_ACCEPT="application/json",
        )
        self.assertEqual(response.status_code, 200)

    def test_draw_endpoint_validation_and_idempotency(self):
        self.client.force_login(self.user)
        response = self.client.post(
            reverse("draw"), {"request_id": "bad"}, HTTP_ACCEPT="application/json"
        )
        self.assertEqual(response.status_code, 400)
        request_id = str(uuid.uuid4())
        data = self.client.post(
            reverse("draw"), {"request_id": request_id}, HTTP_ACCEPT="application/json"
        ).json()
        repeated = self.client.post(
            reverse("draw"), {"request_id": request_id}, HTTP_ACCEPT="application/json"
        ).json()
        self.assertEqual(data["id"], repeated["id"])
        self.assertEqual(repeated["balance"], 9)
        self.assertEqual(data["discovered"], 1)
        self.assertIn(".svg", data["image"])

    def test_unverified_endpoint_rejects_draw(self):
        self.user.email_verified = False
        self.user.save(update_fields=["email_verified"])
        self.client.force_login(self.user)
        response = self.client.post(
            reverse("draw"), {"request_id": uuid.uuid4()}, HTTP_ACCEPT="application/json"
        )
        self.assertEqual(response.status_code, 403)
        self.assertFalse(Draw.objects.exists())

    def test_delete_requires_password_and_cascades_all_personal_data(self):
        perform_draw(self.user, uuid.uuid4())
        self.client.force_login(self.user)
        response = self.client.post(reverse("account"), {"password": "wrong", "confirm": "on"})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(User.objects.filter(pk=self.user.pk).exists())
        response = self.client.post(reverse("account"), {"password": PASSWORD, "confirm": "on"})
        self.assertRedirects(response, reverse("home"))
        for model in [User, Wallet, Draw, OwnedCreature, CreditMovement]:
            self.assertEqual(model.objects.count(), 0)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_rate_limits_shared_in_database_and_expired_buckets_purged(self):
        self.assertTrue(consume_rate("test", "identity", 1, 60))
        self.assertFalse(consume_rate("test", "identity", 1, 60))
        self.assertNotIn("identity", RateBucket.objects.get().key)
        with patch("django.utils.timezone.now", return_value=timezone.now() + timedelta(minutes=3)):
            self.assertTrue(consume_rate("test", "identity", 1, 60))
        self.assertEqual(RateBucket.objects.count(), 1)

    def test_rate_limit_resets_at_fixed_window_boundary(self):
        boundary = datetime(2026, 10, 9, 17, 40, tzinfo=dt_timezone.utc)
        with patch("django.utils.timezone.now", return_value=boundary - timedelta(seconds=1)):
            self.assertTrue(consume_rate("test", "identity", 1, 600))
            self.assertFalse(consume_rate("test", "identity", 1, 600))
        with patch("django.utils.timezone.now", return_value=boundary):
            self.assertTrue(consume_rate("test", "identity", 1, 600))
            self.assertFalse(consume_rate("test", "identity", 1, 600))

    def test_login_rate_limited_and_forwarded_header_cannot_bypass(self):
        # Keep all attempts in one window, even if the CI run crosses a ten-minute boundary.
        now = datetime(2026, 10, 9, 17, 35, tzinfo=dt_timezone.utc)
        with patch("django.utils.timezone.now", return_value=now):
            for _ in range(10):
                response = self.client.post(
                    reverse("login"), {"username": self.user.email, "password": "bad"}
                )
                self.assertEqual(response.status_code, 200)
            response = self.client.post(
                reverse("login"),
                {"username": self.user.email, "password": PASSWORD},
                HTTP_X_FORWARDED_FOR="1.2.3.4",
            )
            self.assertEqual(response.status_code, 429)
            self.assertNotIn("_auth_user_id", self.client.session)

    def test_metrics_staff_only(self):
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(reverse("metrics")).status_code, 403)
        self.user.is_staff = True
        self.user.save(update_fields=["is_staff"])
        response = self.client.get(reverse("metrics"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["accounts"], 1)

    def test_health_database_check(self):
        self.assertEqual(self.client.get(reverse("health")).json(), {"status": "ok"})
