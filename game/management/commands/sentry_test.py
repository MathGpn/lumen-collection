import sentry_sdk
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Envoie une erreur synthétique à Sentry sans modifier le jeu."

    def handle(self, *args, **options):
        if not settings.SENTRY_ENABLED:
            raise CommandError("Renseigner SENTRY_DSN pour activer Sentry.")
        event_id = sentry_sdk.capture_exception(RuntimeError("Lumen Sentry configuration test"))
        sentry_sdk.flush(timeout=5)
        if not event_id:
            raise CommandError("Le SDK n'a pas accepté l'événement de test.")
        self.stdout.write(f"Événement de test : {event_id}")
        self.stdout.write(f"Environnement : {settings.SENTRY_ENVIRONMENT}")
        self.stdout.write("Vérifier sa réception dans Sentry > Issues.")
