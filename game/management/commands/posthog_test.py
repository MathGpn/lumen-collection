import os
import uuid

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from game.analytics import analytics_client


class Command(BaseCommand):
    help = "Soumet un événement PostHog synthétique sans données de joueur."

    def handle(self, *args, **options):
        if not settings.POSTHOG_ENABLED:
            raise CommandError("Renseigner POSTHOG_PROJECT_API_KEY pour activer PostHog.")
        client = analytics_client(
            settings.POSTHOG_PROJECT_API_KEY, settings.POSTHOG_HOST, os.getpid()
        )
        event_id = client.capture(
            "analytics_configuration_test",
            distinct_id="lumen-configuration-test",
            properties={
                "$process_person_profile": False,
                "environment": settings.POSTHOG_ENVIRONMENT,
            },
            uuid=str(uuid.uuid4()),
        )
        client.flush()
        if not event_id:
            raise CommandError("Le SDK n'a pas accepté l'événement de test.")
        self.stdout.write(f"Événement de test : {event_id}")
        self.stdout.write(f"Environnement : {settings.POSTHOG_ENVIRONMENT}")
        self.stdout.write("Vérifier sa réception dans PostHog > Activity.")
