import uuid

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from game.analytics import create_analytics_client


class Command(BaseCommand):
    help = "Soumet un événement PostHog synthétique sans données de joueur."

    def handle(self, *args, **options):
        if not settings.POSTHOG_ENABLED:
            raise CommandError("Renseigner POSTHOG_PROJECT_API_KEY pour activer PostHog.")
        client = create_analytics_client(
            settings.POSTHOG_PROJECT_API_KEY, settings.POSTHOG_HOST, sync_mode=True
        )
        try:
            event_id = client.capture(
                "analytics_configuration_test",
                distinct_id="lumen-configuration-test",
                properties={
                    "$process_person_profile": False,
                    "environment": settings.POSTHOG_ENVIRONMENT,
                },
                uuid=str(uuid.uuid4()),
            )
        finally:
            client.shutdown()
        if not event_id:
            raise CommandError(
                "Échec de l'envoi PostHog. Vérifier la clé du projet, sa région et l'accès réseau."
            )
        self.stdout.write(f"Événement accepté par l'endpoint PostHog : {event_id}")
        self.stdout.write(f"Endpoint : {settings.POSTHOG_HOST}")
        self.stdout.write(f"Environnement : {settings.POSTHOG_ENVIRONMENT}")
        self.stdout.write("Vérifier sa réception dans PostHog > Activity.")
