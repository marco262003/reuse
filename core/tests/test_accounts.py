"""Account rules (core/logic/accounts.py), through the endpoints and admin actions that use them."""
from django.core import mail
from django.core.cache import cache
from django.test import TestCase

from core.models import User

PASSWORD = "Strong@123"


def member(verified=True):
    return User.objects.create_user(email="acct@g.batstate-u.edu.ph", password=PASSWORD, first_name="Acc",
                                    last_name="Member", mobile="+639175550101", is_email_verified=verified)


class ResendVerificationTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_sends_one_new_link_then_asks_to_wait(self):
        user = member(verified=False)
        ask = lambda: self.client.post("/api/auth/resend-verification/", {"email": user.email}, content_type="application/json")
        self.assertEqual(ask().status_code, 200)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("/verify-email/", mail.outbox[0].body)
        again = ask()
        self.assertEqual((again.status_code, again.json()["message"]), (429, "Please wait a minute before asking for another link."))
