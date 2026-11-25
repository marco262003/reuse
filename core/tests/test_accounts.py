"""Account rules (core/logic/accounts.py), through the endpoints and admin actions that use them."""
from datetime import timedelta

from django.contrib.sessions.models import Session
from django.core import mail
from django.core.cache import cache
from django.test import Client, TestCase
from django.utils import timezone

from core.models import AuditLog, BorrowRequest, Item, User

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


class DjangoAdminDeactivationTests(TestCase):
    def test_django_admin_deactivation_ends_sessions_and_cancels_requests(self):
        boss = User.objects.create_superuser("boss.acct@reuse.com", PASSWORD, first_name="Boss", last_name="Acct")
        student = member()
        now = timezone.now()
        req = BorrowRequest.objects.create(
            request_id="R09001", user=student, item=Item.objects.create(name="Projector", category="av", total_qty=3),
            quantity=1, reason="class_activity", borrow_at=now + timedelta(days=1), return_at=now + timedelta(days=2))
        Client().force_login(student)  # a live session that must end
        self.client.force_login(boss)
        self.client.post("/admin/core/user/", {"action": "deactivate_accounts", "_selected_action": [student.pk]})
        student.refresh_from_db()
        req.refresh_from_db()
        self.assertFalse(student.is_active)
        self.assertEqual(req.status, "canceled")
        self.assertFalse(any(s.get_decoded().get("_auth_user_id") == str(student.pk) for s in Session.objects.all()))
        self.assertTrue(AuditLog.objects.filter(action="account_deactivated", target_id=student.email).exists())
