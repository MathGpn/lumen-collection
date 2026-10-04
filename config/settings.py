import os
from pathlib import Path
from urllib.parse import urlparse

import dj_database_url
from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

from .monitoring import configure_sentry

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")
DEBUG = os.getenv("DEBUG", "false").lower() == "true"
SECRET_KEY = os.getenv("SECRET_KEY", "")
if not SECRET_KEY:
    if not DEBUG:
        raise ImproperlyConfigured("SECRET_KEY est obligatoire hors développement.")
    SECRET_KEY = "development-only-lumen-do-not-use-in-production"

SITE_URL = os.getenv("SITE_URL", "http://127.0.0.1:8000").rstrip("/")
if not DEBUG and (not SITE_URL.startswith("https://") or "localhost" in SITE_URL):
    raise ImproperlyConfigured("SITE_URL doit être l'adresse HTTPS publique.")
ALLOWED_HOSTS = list(
    filter(None, os.getenv("ALLOWED_HOSTS", "localhost,127.0.0.1" if DEBUG else "").split(","))
)
if os.getenv("RENDER_EXTERNAL_HOSTNAME"):
    ALLOWED_HOSTS.append(os.environ["RENDER_EXTERNAL_HOSTNAME"])
if urlparse(SITE_URL).hostname:
    ALLOWED_HOSTS.append(urlparse(SITE_URL).hostname)
CSRF_TRUSTED_ORIGINS = [SITE_URL]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "game",
]
MIDDLEWARE = [
    "config.telemetry.TelemetryMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "game.middleware.SecurityHeadersMiddleware",
]
ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "game.context_processors.game_context",
            ]
        },
    }
]

database_url = os.getenv("DATABASE_URL", "")
if not database_url and not DEBUG:
    raise ImproperlyConfigured("DATABASE_URL PostgreSQL est obligatoire en production.")
DATABASES = (
    {"default": dj_database_url.parse(database_url, conn_max_age=0, conn_health_checks=True)}
    if database_url
    else {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": BASE_DIR / "db.sqlite3"}}
)
if not DEBUG and DATABASES["default"]["ENGINE"] != "django.db.backends.postgresql":
    raise ImproperlyConfigured("PostgreSQL est requis pour les verrous de crédits en production.")
AUTH_USER_MODEL = "game.User"
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        "OPTIONS": {"min_length": 10},
    },
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]
LANGUAGE_CODE = "fr-fr"
TIME_ZONE = "Europe/Paris"
USE_I18N = True
USE_TZ = True
STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {
        "BACKEND": (
            "django.contrib.staticfiles.storage.StaticFilesStorage"
            if DEBUG
            else "whitenoise.storage.CompressedManifestStaticFilesStorage"
        )
    },
}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "play"
LOGOUT_REDIRECT_URL = "home"
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_AGE = 60 * 60 * 24 * 14
SESSION_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SECURE = not DEBUG
SECURE_SSL_REDIRECT = not DEBUG
SECURE_HSTS_SECONDS = 31536000 if not DEBUG else 0
SECURE_HSTS_INCLUDE_SUBDOMAINS = not DEBUG
SECURE_HSTS_PRELOAD = not DEBUG
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"
# Set only when deployed behind Render's trusted TLS-terminating proxy.
if os.getenv("RENDER") == "true":
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

EMAIL_BACKEND = os.getenv(
    "EMAIL_BACKEND",
    "django.core.mail.backends.console.EmailBackend"
    if DEBUG
    else "game.email_backend.ResendBackend",
)
RESEND_API_KEY = os.getenv("RESEND_API_KEY", "")
DEFAULT_FROM_EMAIL = os.getenv("DEFAULT_FROM_EMAIL", "Lumen <bonjour@example.com>")
SUPPORT_EMAIL = os.getenv("SUPPORT_EMAIL", "")
OPERATOR_NAME = os.getenv("OPERATOR_NAME", "")
OPERATOR_ADDRESS = os.getenv("OPERATOR_ADDRESS", "")
if not DEBUG and (not RESEND_API_KEY or "example.com" in DEFAULT_FROM_EMAIL):
    raise ImproperlyConfigured("Configurer Resend et une adresse d'envoi vérifiée.")
if not DEBUG and not all([SUPPORT_EMAIL, OPERATOR_NAME, OPERATOR_ADDRESS]):
    raise ImproperlyConfigured("Renseigner SUPPORT_EMAIL, OPERATOR_NAME et OPERATOR_ADDRESS.")
PASSWORD_RESET_TIMEOUT = 3600
# OTLP/HTTP exporters also honor standard per-signal endpoints, headers and timeouts.
# Export threads are started by serving workers only, not migrations/build commands.
OTEL_ENABLED = os.getenv("OTEL_ENABLED", "false").lower() == "true"
OTEL_SERVICE_NAME = os.getenv("OTEL_SERVICE_NAME", "lumen-web")
OTEL_ENVIRONMENT = os.getenv("OTEL_ENVIRONMENT", "development" if DEBUG else "production")
LUMEN_LOG_FILE = os.getenv("LUMEN_LOG_FILE", "")
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()
if LOG_LEVEL not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
    raise ImproperlyConfigured("LOG_LEVEL doit être DEBUG, INFO, WARNING, ERROR ou CRITICAL.")
try:
    OTEL_TRACES_SAMPLE_RATIO = float(os.getenv("OTEL_TRACES_SAMPLE_RATIO", "1.0"))
    if not 0 <= OTEL_TRACES_SAMPLE_RATIO <= 1:
        raise ValueError
except ValueError as error:
    raise ImproperlyConfigured("OTEL_TRACES_SAMPLE_RATIO doit être entre 0 et 1.") from error

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "standard": {"format": "%(asctime)s %(levelname)s %(name)s %(message)s"},
        "json": {"()": "config.logging.JSONLogFormatter"},
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "json" if LUMEN_LOG_FILE else "standard",
        }
    },
    # Django's default console handler plus propagation to root duplicates errors.
    "loggers": {"django": {"handlers": ["console"], "level": LOG_LEVEL, "propagate": False}},
    "root": {"handlers": ["console"], "level": LOG_LEVEL},
}

SENTRY_DSN = os.getenv("SENTRY_DSN", "").strip()
SENTRY_ENABLED = bool(SENTRY_DSN)
SENTRY_ENVIRONMENT = os.getenv("SENTRY_ENVIRONMENT", "development" if DEBUG else "production")
SENTRY_RELEASE = os.getenv("SENTRY_RELEASE") or os.getenv("RENDER_GIT_COMMIT") or None
configure_sentry(SENTRY_DSN, SENTRY_ENVIRONMENT, SENTRY_RELEASE)

POSTHOG_PROJECT_API_KEY = os.getenv("POSTHOG_PROJECT_API_KEY", "").strip()
POSTHOG_HOST = os.getenv("POSTHOG_HOST", "https://eu.i.posthog.com").rstrip("/")
POSTHOG_ENABLED = bool(POSTHOG_PROJECT_API_KEY)
POSTHOG_ENVIRONMENT = os.getenv("POSTHOG_ENVIRONMENT", "development" if DEBUG else "production")
if POSTHOG_ENABLED and POSTHOG_HOST not in {"https://eu.i.posthog.com", "https://us.i.posthog.com"}:
    raise ImproperlyConfigured("POSTHOG_HOST doit être l'endpoint d'ingestion UE ou US de PostHog.")
