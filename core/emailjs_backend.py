"""
Django email backend that sends through EmailJS's REST API (https://www.emailjs.com).

EmailJS sends with the email account connected to the EmailJS service (for example a
Gmail account), so DEFAULT_FROM_EMAIL is not used. Every email goes through one EmailJS
template whose Subject is {{subject}}, whose To Email is {{to_email}} and whose content
shows {{message}}. Each recipient gets its own call.

The call is made by the server with the private key. Sending from the browser instead
would put the sign-in codes and links in the page before they are sent.
"""
import json
import logging
import threading
import time
import urllib.error
import urllib.request

from django.conf import settings
from django.core.mail.backends.base import BaseEmailBackend

log = logging.getLogger(__name__)

API_URL = "https://api.emailjs.com/api/v1.0/email/send"
# EmailJS sits behind Cloudflare, which answers Python's default User-Agent with "error code: 1010".
USER_AGENT = "REUSE-server/1.0"
TIMEOUT_SECONDS = 15
MIN_SECONDS_BETWEEN_CALLS = 1.1  # EmailJS accepts one request per second

_lock = threading.Lock()
_last_call = 0.0


class EmailJSError(Exception):
    """EmailJS refused the email or could not be reached."""


class EmailJSBackend(BaseEmailBackend):
    def send_messages(self, email_messages):
        sent = 0
        for message in email_messages:
            try:
                for recipient in message.recipients():
                    _send_one(recipient, message.subject, message.body)
            except EmailJSError:
                if not self.fail_silently:
                    raise
                log.exception("EmailJS could not send %r", message.subject)
                continue
            sent += 1
        return sent


def _send_one(to_email, subject, body):
    global _last_call
    payload = {
        "service_id": settings.EMAILJS_SERVICE_ID,
        "template_id": settings.EMAILJS_TEMPLATE_ID,
        "user_id": settings.EMAILJS_PUBLIC_KEY,
        "accessToken": settings.EMAILJS_PRIVATE_KEY,
        "template_params": {"to_email": to_email, "subject": subject, "message": body},
    }
    request = urllib.request.Request(
        API_URL, data=json.dumps(payload).encode("utf-8"), method="POST",
        headers={"Content-Type": "application/json", "User-Agent": USER_AGENT},
    )
    with _lock:  # one call at a time, at most one per second
        wait = MIN_SECONDS_BETWEEN_CALLS - (time.monotonic() - _last_call)
        if wait > 0:
            time.sleep(wait)
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
                response.read()
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:300]
            raise EmailJSError(f"EmailJS refused the email ({exc.code}): {detail}") from exc
        except OSError as exc:  # URLError, timeouts, connection resets
            raise EmailJSError(f"EmailJS could not be reached: {exc}") from exc
        finally:
            _last_call = time.monotonic()
