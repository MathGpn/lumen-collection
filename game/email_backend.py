import json
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from django.conf import settings
from django.core.mail.backends.base import BaseEmailBackend


class ResendBackend(BaseEmailBackend):
    def send_messages(self, email_messages):
        sent = 0
        for message in email_messages:
            payload = {
                "from": message.from_email,
                "to": message.to,
                "subject": message.subject,
                "text": message.body,
            }
            for content, mimetype in getattr(message, "alternatives", []):
                if mimetype == "text/html":
                    payload["html"] = content
            req = Request(
                "https://api.resend.com/emails",
                data=json.dumps(payload).encode(),
                headers={
                    "Authorization": f"Bearer {settings.RESEND_API_KEY}",
                    "Content-Type": "application/json",
                    "User-Agent": "Lumen/0.1",
                },
                method="POST",
            )
            try:
                with urlopen(req, timeout=10) as response:
                    if response.status != 200:
                        raise RuntimeError("Le service email n'a pas confirmé l'envoi.")
                sent += 1
            except (HTTPError, URLError, TimeoutError, RuntimeError):
                if not self.fail_silently:
                    # Do not log payloads, addresses, keys or token-bearing links.
                    raise RuntimeError(
                        "Le service email est temporairement indisponible."
                    ) from None
        return sent
