"""Isolated browser tests: no emails or external telemetry."""

import os
from copy import deepcopy

os.environ["DEBUG"] = "true"
os.environ["STRIPE_TEST_PAYMENTS_ENABLED"] = "false"
os.environ["STRIPE_SECRET_KEY"] = ""
os.environ["STRIPE_WEBHOOK_SECRET"] = ""
os.environ["SENTRY_DSN"] = ""
os.environ["POSTHOG_PROJECT_API_KEY"] = ""
os.environ["EMAIL_BACKEND"] = "django.core.mail.backends.locmem.EmailBackend"
# Playwright's synchronous API owns a loop; ORM calls here are sequential test setup/assertions.
# This flag exists only in the browser-test subprocess, never in production settings.
os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"

from . import settings as base_settings  # noqa: E402
from .settings import *  # noqa: E402,F403

ALLOWED_HOSTS = ["localhost", "127.0.0.1", "testserver"]
SITE_URL = "http://localhost"
CSRF_TRUSTED_ORIGINS = []
MEDIA_URL = "/media/"
DATABASES = deepcopy(base_settings.DATABASES)
if DATABASES["default"]["ENGINE"] == "django.db.backends.postgresql":
    DATABASES["default"].setdefault("TEST", {})["NAME"] = "test_lumen_e2e"
