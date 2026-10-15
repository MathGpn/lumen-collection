import re
import subprocess

from django.core.management.base import BaseCommand, CommandError

from game.releases import load_releases


class Command(BaseCommand):
    help = "Validate the player-facing release notes shipped with this version."

    def add_arguments(self, parser):
        parser.add_argument(
            "--check-tags", action="store_true", help="Require notes for every local release tag."
        )

    def handle(self, *args, **options):
        try:
            releases = load_releases()
        except (ValueError, KeyError, TypeError) as exc:
            raise CommandError(str(exc)) from exc
        if options["check_tags"]:
            try:
                result = subprocess.run(
                    ["git", "tag", "--list"],
                    check=True,
                    capture_output=True,
                    text=True,
                )
            except (OSError, subprocess.CalledProcessError) as exc:
                raise CommandError("Impossible de lire les tags Git.") from exc
            tags = {
                tag.removeprefix("v")
                for tag in result.stdout.splitlines()
                if re.fullmatch(r"v?\d+\.\d+\.\d+(?:-[\w.-]+)?", tag)
            }
            missing = tags - {release["version"] for release in releases}
            if missing:
                raise CommandError("Versions sans nouveautés : " + ", ".join(sorted(missing)))
        self.stdout.write(self.style.SUCCESS(f"{len(releases)} version(s) validée(s)."))
