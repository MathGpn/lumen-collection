from django.core.management.base import BaseCommand, CommandError

from game.releases import load_releases


class Command(BaseCommand):
    help = "Validate the player-facing release notes shipped with this version."

    def handle(self, *args, **options):
        try:
            releases = load_releases()
        except (ValueError, KeyError, TypeError) as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(self.style.SUCCESS(f"{len(releases)} version(s) validée(s)."))
