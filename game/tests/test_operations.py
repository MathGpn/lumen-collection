import io
import json
import uuid
from unittest.mock import MagicMock, patch
from urllib.error import URLError

from django.core import mail
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings

from game.models import Wallet
from game.services import claim_daily, perform_draw

from .helpers import make_user, seed_catalog


class OperationTests(TestCase):
    def test_audit_detects_incoherent_wallet(self):
        seed_catalog()
        user = make_user()
        perform_draw(user, uuid.uuid4())
        claim_daily(user)
        output = io.StringIO()
        call_command("audit_credits", stdout=output)
        self.assertIn("correspondent", output.getvalue())
        Wallet.objects.filter(user=user).update(balance=999)
        with self.assertRaises(CommandError):
            call_command("audit_credits", stdout=io.StringIO(), stderr=io.StringIO())

    @override_settings(
        EMAIL_BACKEND="game.email_backend.ResendBackend",
        RESEND_API_KEY="test-placeholder",
        DEFAULT_FROM_EMAIL="Lumen <bonjour@lumen.example.org>",
    )
    def test_resend_payload_and_failure_handling(self):
        response = MagicMock()
        response.__enter__.return_value.status = 200
        with patch("game.email_backend.urlopen", return_value=response) as opener:
            self.assertEqual(mail.send_mail("Test", "Contenu", None, ["test@example.com"]), 1)
        request = opener.call_args.args[0]
        data = json.loads(request.data)
        self.assertEqual(data["to"], ["test@example.com"])
        self.assertEqual(data["text"], "Contenu")
        self.assertEqual(request.full_url, "https://api.resend.com/emails")
        with patch("game.email_backend.urlopen", side_effect=URLError("not logged")):
            with self.assertRaisesRegex(RuntimeError, "temporairement indisponible"):
                mail.send_mail("Test", "Contenu", None, ["test@example.com"])
            self.assertEqual(
                mail.send_mail("Test", "Contenu", None, ["test@example.com"], fail_silently=True), 0
            )
