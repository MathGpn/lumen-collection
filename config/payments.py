"""Only Stripe test credentials are accepted by this integration."""

from django.core.exceptions import ImproperlyConfigured


def validate_stripe_settings(enabled, secret_key, webhook_secret):
    if secret_key and not secret_key.startswith("sk_test_"):
        raise ImproperlyConfigured("Stripe : seule une clé sk_test_ est autorisée.")
    if webhook_secret and not webhook_secret.startswith("whsec_"):
        raise ImproperlyConfigured("Stripe : secret de signature webhook invalide.")
    if enabled and (not secret_key or not webhook_secret):
        raise ImproperlyConfigured("Stripe : configurer les deux secrets de test avant activation.")
