import io
import subprocess
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase


class ReleaseTagChecksTests(SimpleTestCase):
    def test_build_validation_does_not_require_git(self):
        with patch("game.management.commands.check_releases.subprocess.run") as git:
            call_command("check_releases", stdout=io.StringIO())
        git.assert_not_called()

    def test_tag_validation_accepts_published_versions_and_v_prefix(self):
        result = subprocess.CompletedProcess([], 0, "v2.2.0\n2.1.0\nunrelated-tag\n")
        with patch("game.management.commands.check_releases.subprocess.run", return_value=result):
            call_command("check_releases", check_tags=True, stdout=io.StringIO())

    def test_a_tag_without_notes_fails_validation(self):
        result = subprocess.CompletedProcess([], 0, "2.2.0\nv3.0.0\n")
        with (
            patch("game.management.commands.check_releases.subprocess.run", return_value=result),
            self.assertRaisesRegex(CommandError, "Versions sans nouveautés : 3.0.0"),
        ):
            call_command("check_releases", check_tags=True, stdout=io.StringIO())

    def test_git_failure_reports_a_clear_error(self):
        with (
            patch("game.management.commands.check_releases.subprocess.run", side_effect=OSError),
            self.assertRaisesRegex(CommandError, "Impossible de lire les tags Git"),
        ):
            call_command("check_releases", check_tags=True, stdout=io.StringIO())
