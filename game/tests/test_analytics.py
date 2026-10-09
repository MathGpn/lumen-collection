import uuid
from io import StringIO
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import transaction
from django.test import TestCase, override_settings
from posthog.request import APIError

from game.analytics import analytics_id, track
from game.forms import SignupForm
from game.models import Creature, Draw, User, Wallet
from game.services import perform_draw

from .helpers import PASSWORD, make_user, seed_catalog


@override_settings(
    POSTHOG_ENABLED=True,
    POSTHOG_PROJECT_API_KEY="test-project-key",
    POSTHOG_HOST="https://eu.i.posthog.com",
    POSTHOG_ENVIRONMENT="test",
)
class AnalyticsTests(TestCase):
    def setUp(self):
        seed_catalog()
        self.user = make_user()
        self.user.analytics_consent = True
        self.user.save(update_fields=["analytics_consent"])
        self.creature = Creature.objects.get(slug="mousse")
        self.client.force_login(self.user)

    def test_disabled_tracking_does_not_create_a_client(self):
        with (
            override_settings(POSTHOG_ENABLED=False),
            patch("game.analytics.analytics_client") as sdk,
        ):
            track(self.user.pk, "game_viewed")
        sdk.assert_not_called()

    def test_consent_required_and_properties_filtered(self):
        with patch("game.analytics.analytics_client") as sdk:
            User.objects.filter(pk=self.user.pk).update(analytics_consent=False)
            with self.captureOnCommitCallbacks(execute=True):
                track(self.user.pk, "game_viewed")
            sdk.assert_not_called()
            User.objects.filter(pk=self.user.pk).update(analytics_consent=True)
            with self.captureOnCommitCallbacks(execute=True):
                track(
                    self.user.pk,
                    "refuge_saved",
                    {
                        "theme": "meadow",
                        "companions_count": 1,
                        "email": self.user.email,
                        "name": "Personal refuge name",
                        "token": "secret",
                    },
                )
            captured = sdk.return_value.capture.call_args
            self.assertEqual(captured.args, ("refuge_saved",))
            self.assertEqual(
                captured.kwargs["properties"],
                {
                    "theme": "meadow",
                    "companions_count": 1,
                    "$process_person_profile": False,
                    "environment": "test",
                },
            )
            self.assertEqual(captured.kwargs["distinct_id"], analytics_id(self.user.pk))
            self.assertNotIn(self.user.email, str(captured))

    def test_draw_tracked_once_after_commit_and_not_on_replay(self):
        request_id = uuid.uuid4()
        with (
            patch("game.analytics.analytics_client") as sdk,
            patch("game.services.choose_creature", return_value=self.creature),
        ):
            with self.captureOnCommitCallbacks(execute=True):
                original, _ = perform_draw(self.user, request_id)
                repeated, _ = perform_draw(self.user, request_id)
                sdk.assert_not_called()
            self.assertEqual(original.pk, repeated.pk)
            sdk.return_value.capture.assert_called_once()
            args = sdk.return_value.capture.call_args
            self.assertEqual(args.args, ("capsule_opened",))
            self.assertTrue(args.kwargs["properties"]["new_discovery"])
            uuid.UUID(args.kwargs["uuid"])

    def test_rolled_back_transaction_is_not_tracked(self):
        with patch("game.analytics.analytics_client") as sdk:
            with self.captureOnCommitCallbacks(execute=True):
                with self.assertRaises(RuntimeError), transaction.atomic():
                    perform_draw(self.user, uuid.uuid4())
                    raise RuntimeError("rollback")
            sdk.assert_not_called()
        self.assertFalse(Draw.objects.filter(user=self.user).exists())
        self.assertEqual(Wallet.objects.get(user=self.user).balance, 10)

    def test_consent_revoked_before_callback_skips_event(self):
        with patch("game.analytics.analytics_client") as sdk:
            with self.captureOnCommitCallbacks(execute=True):
                perform_draw(self.user, uuid.uuid4())
                User.objects.filter(pk=self.user.pk).update(analytics_consent=False)
            sdk.assert_not_called()

    def test_deleted_account_skips_pending_event(self):
        with patch("game.analytics.analytics_client") as sdk:
            with self.captureOnCommitCallbacks(execute=True):
                track(self.user.pk, "game_viewed")
                self.user.delete()
            sdk.assert_not_called()

    def test_provider_failure_does_not_fail_or_undo_draw(self):
        with patch("game.analytics.analytics_client", side_effect=RuntimeError):
            with self.assertLogs("game.analytics", level="WARNING"):
                with self.captureOnCommitCallbacks(execute=True):
                    _, balance = perform_draw(self.user, uuid.uuid4())
        self.assertEqual(balance, 9)
        self.assertEqual(Wallet.objects.get(user=self.user).balance, 9)
        self.assertEqual(Draw.objects.filter(user=self.user).count(), 1)

    def test_unknown_event_is_not_sent(self):
        with patch("game.analytics.analytics_client") as sdk:
            track(self.user.pk, "arbitrary-event", {"email": self.user.email})
        sdk.assert_not_called()

    def test_test_command_uses_a_synthetic_identity(self):
        output = StringIO()
        with patch("game.management.commands.posthog_test.create_analytics_client") as sdk:
            sdk.return_value.capture.return_value = "event-test"
            call_command("posthog_test", stdout=output)
            args = sdk.return_value.capture.call_args
            self.assertEqual(args.kwargs["distinct_id"], "lumen-configuration-test")
            self.assertEqual(args.args, ("analytics_configuration_test",))
            sdk.assert_called_once_with(
                "test-project-key", "https://eu.i.posthog.com", sync_mode=True
            )
            sdk.return_value.shutdown.assert_called_once()
            self.assertIn("event-test", output.getvalue())

    def test_test_command_fails_when_delivery_is_not_accepted(self):
        output = StringIO()
        with patch("game.management.commands.posthog_test.create_analytics_client") as sdk:
            sdk.return_value.capture.return_value = None
            with self.assertRaisesMessage(CommandError, "Échec de l'envoi PostHog"):
                call_command("posthog_test", stdout=output)
            sdk.return_value.shutdown.assert_called_once()
        self.assertNotIn("accepté", output.getvalue())

    def test_test_command_rejects_actual_sdk_http_failure(self):
        with (
            patch("posthog.client.batch_post", side_effect=APIError(401, "Unauthorized")),
            self.assertLogs("posthog", level="ERROR"),
        ):
            with self.assertRaisesMessage(CommandError, "Échec de l'envoi PostHog"):
                call_command("posthog_test", stdout=StringIO())

    def test_test_command_requires_a_key(self):
        with override_settings(POSTHOG_ENABLED=False):
            with self.assertRaisesMessage(CommandError, "POSTHOG_PROJECT_API_KEY"):
                call_command("posthog_test")

    def test_consent_can_be_changed_and_reference_survives_withdrawal(self):
        response = self.client.post("/compte/statistiques/", {})
        self.assertRedirects(response, "/compte/")
        self.user.refresh_from_db()
        self.assertFalse(self.user.analytics_consent)
        self.assertContains(self.client.get("/compte/"), analytics_id(self.user.pk))
        self.client.post("/compte/statistiques/", {"analytics_consent": "on"})
        self.user.refresh_from_db()
        self.assertTrue(self.user.analytics_consent)

    def test_consent_change_requires_login_post_and_csrf(self):
        from django.test import Client

        self.assertEqual(self.client.get("/compte/statistiques/").status_code, 405)
        protected = Client(enforce_csrf_checks=True)
        protected.force_login(self.user)
        self.assertEqual(protected.post("/compte/statistiques/", {}).status_code, 403)
        self.client.logout()
        self.assertRedirects(
            self.client.post("/compte/statistiques/", {}),
            "/compte/connexion/?next=/compte/statistiques/",
        )

    def test_optional_signup_choice_defaults_to_false(self):
        form = SignupForm(
            {
                "email": "optional@example.invalid",
                "password1": PASSWORD,
                "password2": PASSWORD,
                "nickname": "NouvelExplorateur",
                "adult": True,
            }
        )
        self.assertTrue(form.is_valid(), form.errors)
        self.assertFalse(form.save().analytics_consent)

    def test_signup_without_configuration_ignores_injected_consent(self):
        with override_settings(POSTHOG_ENABLED=False):
            form = SignupForm(
                {
                    "email": "disabled@example.invalid",
                    "password1": PASSWORD,
                    "password2": PASSWORD,
                    "nickname": "NouvelExplorateur",
                    "adult": True,
                    "analytics_consent": True,
                }
            )
            self.assertTrue(form.is_valid(), form.errors)
            self.assertFalse(form.save().analytics_consent)
