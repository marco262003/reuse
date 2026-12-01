"""
Run with:  python manage.py test core.tests_security
Regression tests for the security review: face re-enrolment, face-template key rotation,
the Django admin login, the administrator command, and the Due Soon label.
"""
import os
from datetime import timedelta
from io import StringIO
from unittest import mock

import numpy as np
from cryptography.fernet import Fernet
from django.core.management import CommandError, call_command
from django.test import Client, TestCase, override_settings
from django.utils import timezone

from core.idscan import faces
from core.models import Borrowing, BorrowRequest, Item, RegistrationDraft, User
from core.api.serializers import borrowing_dict
from core.tests.testing import BEN, FakeOCR, fake_storage, lines, picture
from core.tests.test_face_login import PASSWORD, FaceLoginCase, post

OLD_KEY = Fernet.generate_key().decode()
NEW_KEY = Fernet.generate_key().decode()


class FaceReEnrolmentTests(FaceLoginCase):
    def test_password_alone_cannot_replace_an_enrolled_face(self):
        """self.user is enrolled with ANA's face; an attacker (BEN) knows only the password."""
        before = bytes(self.user.face_template)
        FakeOCR.reset()
        FakeOCR.lines = lines("REYES, BEN")
        attacker = Client()
        self.assertEqual(self.password_step(attacker).json()["next"], "face_scan")
        with fake_storage() as files:
            start = post(attacker, "/api/registration/upload-id/", {"side": "front", "content_type": "image/png", "size": 100})
            files[start.json()["upload"]["fields"]["key"]] = picture(person=BEN)
            post(attacker, "/api/registration/extract-id/")
            res = post(attacker, "/api/auth/enroll-id/", {"consent": True})
        self.assertEqual((res.status_code, res.json()["code"]), (409, "already_enrolled"))
        self.user.refresh_from_db()
        self.assertEqual(bytes(self.user.face_template), before)
        self.assertEqual(self.scan(client=attacker, person=BEN).status_code, 401)
        self.assertFalse(self.logged_in(attacker))


class DjangoAdminLoginTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser("admin@reuse.com", PASSWORD, first_name="R", last_name="A")

    def test_django_admin_login_page_sends_people_to_the_reuse_login(self):
        res = self.client.get("/admin/login/")
        self.assertEqual(res.status_code, 302)
        self.assertTrue(res["Location"].startswith("/login/"))

    def test_password_posted_to_the_django_admin_does_not_log_in(self):
        self.client.post("/admin/login/", {"username": "admin@reuse.com", "password": PASSWORD})
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertEqual(self.client.get("/admin/").status_code, 302)

    def test_signed_in_staff_still_reach_the_django_admin(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get("/admin/").status_code, 200)


class FaceKeyRotationTests(TestCase):
    def test_new_key_reads_old_templates_and_rotation_moves_them_over(self):
        vector = faces.unit(np.arange(1, 129, dtype=np.float32))
        with self.settings(FACE_TEMPLATE_KEY=OLD_KEY):
            user = User.objects.create_user("a@g.batstate-u.edu.ph", PASSWORD, first_name="A", last_name="B",
                                            face_template=faces.seal(vector))
            draft = RegistrationDraft.objects.create(expires_at=timezone.now() + timedelta(hours=1),
                                                     face_template=faces.seal(vector))
        with self.settings(FACE_TEMPLATE_KEY=NEW_KEY):
            self.assertIsNone(faces.unseal(user.face_template))  # the new key alone can't read old data

        with self.settings(FACE_TEMPLATE_KEY=f"{NEW_KEY},{OLD_KEY}"):
            np.testing.assert_allclose(faces.unseal(user.face_template), vector)  # still readable meanwhile
            out = StringIO()
            call_command("rotate_face_key", stdout=out)
            self.assertIn("2 face template(s) re-encrypted", out.getvalue())

        user.refresh_from_db()
        draft.refresh_from_db()
        with self.settings(FACE_TEMPLATE_KEY=NEW_KEY):  # the old key can now be dropped
            np.testing.assert_allclose(faces.unseal(user.face_template), vector)
            np.testing.assert_allclose(faces.unseal(draft.face_template), vector)

    def test_unreadable_templates_are_left_and_reported(self):
        with self.settings(FACE_TEMPLATE_KEY=OLD_KEY):
            User.objects.create_user("a@g.batstate-u.edu.ph", PASSWORD, first_name="A", last_name="B",
                                     face_template=faces.seal(np.ones(8, dtype=np.float32)))
        with self.settings(FACE_TEMPLATE_KEY=NEW_KEY):
            out = StringIO()
            call_command("rotate_face_key", stdout=out)
        self.assertIn("1 template(s) could not be read", out.getvalue())


class CreateAdminCommandTests(TestCase):
    def run_command(self, **env):
        clean = {k: v for k, v in os.environ.items() if not k.startswith("REUSE_ADMIN_")}
        with mock.patch.dict(os.environ, {**clean, **env}, clear=True):
            call_command("create_reuse_admin", stdout=StringIO())

    def test_there_is_no_default_password(self):
        with self.assertRaisesMessage(CommandError, "Set REUSE_ADMIN_PASSWORD"):
            self.run_command()
        self.assertFalse(User.objects.exists())

    def test_weak_password_is_refused(self):
        with self.assertRaisesMessage(CommandError, "too weak"):
            self.run_command(REUSE_ADMIN_PASSWORD="admin123")

    def test_strong_password_creates_the_administrator(self):
        self.run_command(REUSE_ADMIN_PASSWORD="Str0ng!Admin")
        admin = User.objects.get(email="admin@reuse.com")
        self.assertTrue(admin.is_superuser and admin.check_password("Str0ng!Admin"))


@override_settings(DUE_SOON_HOURS=24)
class BorrowingStatusLabelTests(TestCase):
    def borrowing(self, due_in, returned=False):
        user = User.objects.create_user(f"u{Borrowing.objects.count()}@g.batstate-u.edu.ph", PASSWORD,
                                        first_name="A", last_name="B")
        item = Item.objects.create(name="Projector", category="av", total_qty=5)
        now = timezone.now()
        n = Borrowing.objects.count() + 1
        req = BorrowRequest.objects.create(request_id=f"R{n:05d}", user=user, item=item, quantity=1, borrow_at=now,
                                           return_at=now + due_in, reason="class_activity", status="fulfilled")
        return Borrowing.objects.create(
            borrowing_id=f"B{n:05d}", request=req, user=user, item=item, quantity=1, picked_up_at=now,
            due_at=now + due_in, status="returned" if returned else "active",
            returned_at=now if returned else None,
        )

    def label(self, b):
        data = borrowing_dict(b)
        return data["status"], data["status_label"]

    def test_labels_follow_the_due_soon_window(self):
        self.assertEqual(self.label(self.borrowing(timedelta(days=10))), ("active", "Active"))
        self.assertEqual(self.label(self.borrowing(timedelta(hours=5))), ("due_soon", "Due Soon"))
        self.assertEqual(self.label(self.borrowing(timedelta(hours=-1))), ("overdue", "Overdue"))
        self.assertEqual(self.label(self.borrowing(timedelta(days=10), returned=True)), ("returned", "Returned"))


class StaffWhoAlsoBorrowTests(TestCase):
    """One account with both roles: it can borrow, but never handles its own transactions."""

    def setUp(self):
        self.me = User.objects.create_user("me@g.batstate-u.edu.ph", PASSWORD, first_name="Me", last_name="Admin",
                                           is_staff=True, is_email_verified=True)
        self.other_admin = User.objects.create_superuser("other@reuse.com", PASSWORD, first_name="O", last_name="A")
        self.item = Item.objects.create(name="Projector", category="av", total_qty=3)
        self.client.force_login(self.me)
        now = timezone.localtime() + timedelta(days=1)
        res = self.client.post("/api/requests/", data={
            "item_id": self.item.pk, "quantity": 1, "reason": "class_activity",
            "borrow_date": now.date().isoformat(), "borrow_time": "09:00",
            "return_date": (now + timedelta(days=2)).date().isoformat(), "return_time": "17:00",
        }, content_type="application/json")
        self.assertEqual(res.status_code, 201)  # staff can request items like any borrower
        self.req = BorrowRequest.objects.get()

    def test_staff_can_open_the_user_pages_and_switch_between_views(self):
        for url in ("/dashboard/", "/browse/", "/requests/", "/borrowed/", "/profile/", "/notifications/"):
            self.assertEqual(self.client.get(url).status_code, 200, url)
        self.assertContains(self.client.get("/dashboard/"), "Admin View")
        self.assertContains(self.client.get("/admin-dashboard/"), "User View")

    def test_regular_users_see_no_admin_switch(self):
        student = User.objects.create_user("s@g.batstate-u.edu.ph", PASSWORD, first_name="S", last_name="T")
        self.client.force_login(student)
        self.assertNotContains(self.client.get("/dashboard/"), "Admin View")
        self.assertEqual(self.client.get("/admin-dashboard/").status_code, 302)

    def act(self, action, client=None):
        return (client or self.client).post(f"/admin-dashboard/requests/{self.req.pk}/{action}/",
                                            {"rejection_reason": "No."})

    def test_cannot_approve_or_reject_own_request_but_another_admin_can(self):
        page = self.client.get("/admin-dashboard/requests/")
        self.assertContains(page, "Your own request")
        self.assertNotContains(page, f"/admin-dashboard/requests/{self.req.pk}/approve/")
        for action in ("approve", "reject"):
            self.act(action)
            self.req.refresh_from_db()
            self.assertEqual(self.req.status, "pending", action)

        other = Client()
        other.force_login(self.other_admin)
        self.act("approve", other)
        self.req.refresh_from_db()
        self.assertEqual(self.req.status, "approved")

    def test_cannot_confirm_own_pickup_or_return(self):
        from core.logic.borrowing import ServiceError, approve_request, confirm_pickup, confirm_return
        approve_request(self.req.pk, self.other_admin)
        self.act("pickup")
        self.req.refresh_from_db()
        self.assertEqual(self.req.status, "approved")
        with self.assertRaises(ServiceError) as caught:
            confirm_pickup(self.req.pk, self.me)
        self.assertEqual(caught.exception.code, "own_transaction")

        borrowing = confirm_pickup(self.req.pk, self.other_admin)
        self.assertContains(self.client.get("/admin-dashboard/borrowings/"), "Your own borrowing")
        self.client.post(f"/admin-dashboard/borrowings/{borrowing.pk}/return/", {"condition": "good"})
        borrowing.refresh_from_db()
        self.assertEqual(borrowing.status, "active")
        confirm_return(borrowing.pk, self.other_admin, condition="good")
        borrowing.refresh_from_db()
        self.assertEqual(borrowing.status, "returned")

    def test_can_still_cancel_own_request_from_the_user_side(self):
        res = self.client.post(f"/api/requests/{self.req.request_id}/cancel/", content_type="application/json")
        self.assertEqual(res.status_code, 200)


class StaffLoginLandingTests(FaceLoginCase):
    def test_staff_land_on_the_admin_dashboard_after_the_face_scan(self):
        User.objects.filter(pk=self.user.pk).update(is_staff=True)
        self.password_step()
        self.assertEqual(self.scan().json()["redirect"], "/admin-dashboard/")


class QuickWinRulesTests(TestCase):
    """Staff-account protection and the borrowing housekeeping rules."""

    def setUp(self):
        self.boss = User.objects.create_superuser("boss@reuse.com", PASSWORD, first_name="B", last_name="S")
        self.staff = User.objects.create_user("staff@g.batstate-u.edu.ph", PASSWORD, first_name="S", last_name="A",
                                              is_staff=True, mobile="+639170000001")
        self.other_staff = User.objects.create_user("staff2@g.batstate-u.edu.ph", PASSWORD, first_name="T",
                                                    last_name="B", is_staff=True, mobile="+639170000002")
        self.student = User.objects.create_user("kid@g.batstate-u.edu.ph", PASSWORD, first_name="K", last_name="D",
                                                mobile="+639170000003")
        self.item = Item.objects.create(name="Projector", category="av", total_qty=3)

    def make_request(self, borrow_in=timedelta(hours=2), status="pending", user=None):
        from core.logic.borrowing import approve_request
        now = timezone.now()
        n = BorrowRequest.objects.count() + 1
        req = BorrowRequest.objects.create(
            request_id=f"R{n:05d}", user=user or self.student, item=self.item, quantity=1,
            borrow_at=now + borrow_in, return_at=now + borrow_in + timedelta(days=1), reason="class_activity",
        )
        if status == "approved":  # approved back when the request was still valid
            with mock.patch("django.utils.timezone.now", return_value=req.borrow_at - timedelta(hours=1)):
                approve_request(req.pk, self.boss)
            req.refresh_from_db()
        return req

    # --- staff accounts -------------------------------------------------------
    def test_staff_cannot_change_another_staff_account_but_a_superuser_can(self):
        c = Client()
        c.force_login(self.staff)
        form = {"first_name": "T", "last_name": "B", "email": "attacker@g.batstate-u.edu.ph",
                "mobile": "+639170000002", "user_type": "staff"}
        c.post(f"/admin-dashboard/users/{self.other_staff.pk}/", form)
        c.post(f"/admin-dashboard/users/{self.other_staff.pk}/toggle/")
        c.post(f"/admin-dashboard/users/{self.other_staff.pk}/delete/")
        self.other_staff.refresh_from_db()
        self.assertEqual((self.other_staff.email, self.other_staff.is_active),
                         ("staff2@g.batstate-u.edu.ph", True))

        c.post(f"/admin-dashboard/users/{self.student.pk}/toggle/")  # ordinary accounts are still fine
        self.student.refresh_from_db()
        self.assertFalse(self.student.is_active)

        boss = Client()
        boss.force_login(self.boss)
        boss.post(f"/admin-dashboard/users/{self.other_staff.pk}/toggle/")
        self.other_staff.refresh_from_db()
        self.assertFalse(self.other_staff.is_active)

    # --- B1/B2: stale requests -------------------------------------------------
    def test_stale_pending_and_unclaimed_reservations_are_closed_and_stock_returns(self):
        from core.logic.borrowing import expire_stale_requests
        old_pending = self.make_request(borrow_in=-timedelta(hours=30))
        old_reserved = self.make_request(borrow_in=-timedelta(hours=30), status="approved")
        fresh = self.make_request(borrow_in=timedelta(hours=2), status="approved")
        self.item.refresh_from_db()
        self.assertEqual(self.item.reserved_qty, 2)

        self.assertEqual(expire_stale_requests(), (1, 1))
        for req in (old_pending, old_reserved, fresh):
            req.refresh_from_db()
        self.assertEqual((old_pending.status, old_reserved.status, fresh.status), ("rejected", "canceled", "approved"))
        self.item.refresh_from_db()
        self.assertEqual(self.item.reserved_qty, 1)
        self.assertEqual(expire_stale_requests(), (0, 0))  # running it again changes nothing

    def test_scheduled_command_runs_the_expiry(self):
        self.make_request(borrow_in=-timedelta(hours=30), status="approved")
        out = StringIO()
        call_command("process_due_notifications", stdout=out)
        self.assertIn("1 unclaimed reservation(s) released", out.getvalue())

    def test_request_past_its_borrow_time_cannot_be_approved(self):
        from core.logic.borrowing import ServiceError, approve_request
        req = self.make_request(borrow_in=-timedelta(hours=30))
        with self.assertRaisesMessage(ServiceError, "has passed"):
            approve_request(req.pk, self.boss)
        # Professor's feedback: a pending request expires at its borrow time, with no grace period.
        recent = self.make_request(borrow_in=-timedelta(minutes=10))
        with self.assertRaisesMessage(ServiceError, "has expired"):
            approve_request(recent.pk, self.boss)
        approve_request(self.make_request(borrow_in=timedelta(minutes=10)).pk, self.boss)

    # --- B5: deactivation frees stock ---------------------------------------------
    def test_deactivating_an_account_closes_its_open_requests(self):
        pending = self.make_request()
        reserved = self.make_request(status="approved")
        c = Client()
        c.force_login(self.boss)
        c.post(f"/admin-dashboard/users/{self.student.pk}/toggle/")
        pending.refresh_from_db()
        reserved.refresh_from_db()
        self.item.refresh_from_db()
        self.assertEqual((pending.status, reserved.status, self.item.reserved_qty), ("canceled", "canceled", 0))

    # --- B6: archived items and deactivated users -------------------------------
    def test_archived_items_and_deactivated_users_are_not_lent(self):
        from core.logic.borrowing import ServiceError, approve_request, confirm_pickup
        req = self.make_request()
        Item.objects.filter(pk=self.item.pk).update(is_active=False)
        with self.assertRaisesMessage(ServiceError, "archived"):
            approve_request(req.pk, self.boss)
        Item.objects.filter(pk=self.item.pk).update(is_active=True)
        reserved = self.make_request(status="approved")
        User.objects.filter(pk=self.student.pk).update(is_active=False)
        with self.assertRaisesMessage(ServiceError, "deactivated"):
            confirm_pickup(reserved.pk, self.boss)

    # --- B8: return condition ----------------------------------------------------
    def test_return_condition_must_be_a_real_condition(self):
        from core.logic.borrowing import confirm_pickup
        reserved = self.make_request(status="approved")
        borrowing = confirm_pickup(reserved.pk, self.boss)
        c = Client()
        c.force_login(self.boss)
        c.post(f"/admin-dashboard/borrowings/{borrowing.pk}/return/", {"condition": "junk"})
        borrowing.refresh_from_db()
        self.item.refresh_from_db()
        self.assertEqual((borrowing.status, self.item.condition), ("active", "good"))
        c.post(f"/admin-dashboard/borrowings/{borrowing.pk}/return/", {"condition": "fair"})
        borrowing.refresh_from_db()
        self.assertEqual(borrowing.status, "returned")

