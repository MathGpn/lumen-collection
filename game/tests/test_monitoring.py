from io import StringIO
from unittest.mock import patch

import sentry_sdk
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import Client, SimpleTestCase, TestCase, override_settings
from django.urls import path
from sentry_sdk.integrations.django import DjangoIntegration
from sentry_sdk.integrations.logging import LoggingIntegration
from sentry_sdk.transport import Transport

from config.monitoring import configure_sentry, scrub_event


def failing_view(request):
    raise RuntimeError("Synthetic Django monitoring failure")


urlpatterns = [path("monitoring-failure/", failing_view)]


class MemoryTransport(Transport):
    def __init__(self):
        super().__init__()
        self.events = []

    def capture_envelope(self, envelope):
        for item in envelope.items:
            if item.type == "event":
                self.events.append(item.payload.json)


class MonitoringTests(SimpleTestCase):
    def test_empty_dsn_does_not_initialize_sdk(self):
        with patch("config.monitoring.sentry_sdk.init") as initialize:
            configure_sentry("", "production", "commit")
        initialize.assert_not_called()

    def test_init_uses_error_reporting_and_privacy_options(self):
        with patch("config.monitoring.sentry_sdk.init") as initialize:
            configure_sentry("https://key@o0.ingest.sentry.io/1", "production", "commit")
        options = initialize.call_args.kwargs
        self.assertEqual(options["environment"], "production")
        self.assertEqual(options["release"], "commit")
        self.assertFalse(options["send_default_pii"])
        self.assertFalse(options["include_local_variables"])
        self.assertEqual(options["max_request_body_size"], "never")
        self.assertEqual(options["traces_sample_rate"], 0)
        self.assertFalse(options["enable_logs"])
        self.assertTrue(any(isinstance(i, DjangoIntegration) for i in options["integrations"]))
        self.assertTrue(any(isinstance(i, LoggingIntegration) for i in options["integrations"]))

    @override_settings(SITE_URL="https://lumen.invalid")
    def test_request_tokens_and_account_data_are_removed(self):
        event = {
            "user": {"email": "player@example.com", "ip_address": "127.0.0.1"},
            "extra": {"password": "secret"},
            "breadcrumbs": {"values": [{"message": "SELECT player@example.com"}]},
            "request": {
                "url": "https://lumen.invalid/compte/reinitialiser/UID/TOKEN/?secret=value",
                "method": "POST",
                "data": {"password": "secret"},
                "headers": {"Cookie": "sessionid=secret"},
                "env": {"REMOTE_ADDR": "127.0.0.1"},
            },
            "exception": {
                "values": [
                    {
                        "type": "IntegrityError",
                        "value": "constraint failed\nDETAIL: Failing row player@example.com",
                        "stacktrace": {
                            "frames": [{"function": "draw", "vars": {"token": "secret"}}]
                        },
                    }
                ]
            },
        }
        sanitized = scrub_event(event, {})
        self.assertEqual(
            sanitized["request"],
            {
                "method": "POST",
                "url": "https://lumen.invalid/compte/reinitialiser/<uidb64>/<token>/",
            },
        )
        self.assertNotIn("user", sanitized)
        self.assertNotIn("extra", sanitized)
        self.assertNotIn("breadcrumbs", sanitized)
        exception = sanitized["exception"]["values"][0]
        self.assertEqual(exception["value"], "constraint failed\n[database details removed]")
        self.assertEqual(exception["stacktrace"]["frames"], [{"function": "draw"}])

    def test_email_and_urls_are_removed_from_exception_text(self):
        event = {
            "exception": {
                "values": [{"value": "player@example.com https://lumen.invalid/?token=secret"}]
            },
            "logentry": {"message": "Password %s", "params": ["secret"], "formatted": "secret"},
        }
        sanitized = scrub_event(event, {})
        self.assertEqual(
            sanitized["exception"]["values"][0]["value"], "[email removed] [url removed]"
        )
        self.assertNotIn("secret", str(sanitized))

    @override_settings(SENTRY_ENABLED=False)
    def test_test_command_requires_configuration(self):
        with self.assertRaisesMessage(CommandError, "SENTRY_DSN"):
            call_command("sentry_test")

    @override_settings(SENTRY_ENABLED=True, SENTRY_ENVIRONMENT="test")
    def test_test_command_submits_synthetic_exception_and_flushes(self):
        output = StringIO()
        with (
            patch("sentry_sdk.capture_exception", return_value="event-test") as capture,
            patch("sentry_sdk.flush") as flush,
        ):
            call_command("sentry_test", stdout=output)
        self.assertIsInstance(capture.call_args.args[0], RuntimeError)
        self.assertEqual(str(capture.call_args.args[0]), "Lumen Sentry configuration test")
        flush.assert_called_once_with(timeout=5)
        self.assertIn("event-test", output.getvalue())
        self.assertIn("Sentry → Issues", output.getvalue())

    @override_settings(
        ROOT_URLCONF=__name__, ALLOWED_HOSTS=["testserver"], SITE_URL="https://lumen.invalid"
    )
    def test_django_500_reaches_transport_once_without_form_or_cookies(self):
        transport = MemoryTransport()
        real_init = sentry_sdk.init

        def initialize_with_memory(**options):
            return real_init(**options, transport=transport)

        previous_client = sentry_sdk.get_client()
        try:
            with patch("config.monitoring.sentry_sdk.init", side_effect=initialize_with_memory):
                configure_sentry("https://key@o0.ingest.sentry.io/1", "test", "commit-test")
            client = Client(raise_request_exception=False)
            client.cookies["test-cookie"] = "private-cookie"
            with self.assertLogs("django.request", level="ERROR"):
                response = client.post(
                    "/monitoring-failure/?token=secret", {"password": "private-form"}
                )
            self.assertEqual(response.status_code, 500)
            self.assertEqual(len(transport.events), 1)
            event = transport.events[0]
            self.assertEqual(event["environment"], "test")
            self.assertEqual(event["release"], "commit-test")
            self.assertEqual(event["exception"]["values"][-1]["type"], "RuntimeError")
            self.assertNotIn("private-form", str(event))
            self.assertNotIn("private-cookie", str(event))
            self.assertNotIn("token=secret", str(event))
        finally:
            sentry_sdk.get_client().close()
            sentry_sdk.get_global_scope().set_client(previous_client)


class MonitoringPrivacyTests(TestCase):
    @override_settings(SENTRY_ENABLED=False)
    def test_privacy_page_without_sentry(self):
        self.assertNotContains(self.client.get("/confidentialite/"), "Suivi des erreurs")

    @override_settings(SENTRY_ENABLED=True)
    def test_privacy_page_with_sentry(self):
        self.assertContains(self.client.get("/confidentialite/"), "Sentry reçoit des rapports")
