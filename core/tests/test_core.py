"""Run with:  python manage.py test"""
import json
import re
import threading
import time
import unittest
from datetime import timedelta
from io import StringIO
from unittest.mock import patch

from django.core import mail
from django.core.cache import cache
from django.core.management import call_command
from django.db import connection, transaction
from django.test import Client, TestCase, TransactionTestCase, override_settings
from django.utils import timezone

from core.logic import borrowing as borrowing_logic
from core.models import (
    Borrowing, BorrowingStatus, BorrowRequest, Delivery, DeliveryStatus, Item, ItemSubscription, Notification, NotificationType,
    PasswordResetCode, RequestStatus, User,
)
from core.logic.notifications import create_notification, deliver_one

PASSWORD = "Strong@123"


def post(client, url, data, method="post", **extra):
    return getattr(client, method)(url, data=json.dumps(data), content_type="application/json", **extra)


def schedule(length_hours=48):
    start = timezone.localtime().replace(hour=9, minute=0, second=0, microsecond=0) + timedelta(days=1)
    end = start + timedelta(hours=length_hours)
    return {
        "borrow_date": start.strftime("%Y-%m-%d"), "borrow_time": start.strftime("%H:%M"),
        "return_date": end.strftime("%Y-%m-%d"), "return_time": end.strftime("%H:%M"),
    }


def make_user(email="ana@g.batstate-u.edu.ph", mobile="+639171111111", verified=True):
    return User.objects.create_user(
        email=email, password=PASSWORD, first_name="Ana", middle_name="Reyes", last_name="Cruz", mobile=mobile,
        user_type="student", is_email_verified=verified,
    )


def request_payload(item, quantity=1, **extra):
    data = {"item_id": item.pk, "quantity": quantity, "reason": "class_activity", **schedule()}
    data.update(extra)
    return data


class LoginPasswordTests(TestCase):
    """The password step only. Registration is in tests_registration.py, the face step in tests_face_login.py."""

    def test_unknown_email_and_wrong_password_look_the_same(self):
        make_user()
        for email in ("nobody@g.batstate-u.edu.ph", "ana@g.batstate-u.edu.ph", "ana@gmail.com"):
            res = post(self.client, "/api/auth/login/", {"email": email, "password": "wrong"})
            self.assertEqual((res.status_code, res.json()["message"]), (401, "Email or password is incorrect."), email)
            self.assertEqual(res.json()["errors"], {})

    def test_unverified_is_only_revealed_after_a_correct_password(self):
        user = make_user(verified=False)
        res = post(self.client, "/api/auth/login/", {"email": user.email, "password": "wrong"})
        self.assertEqual(res.json()["message"], "Email or password is incorrect.")
        res = post(self.client, "/api/auth/login/", {"email": user.email, "password": PASSWORD})
        self.assertEqual(res.status_code, 403)
        self.assertEqual(res.json()["message"], "Account not verified. Please verify your email before logging in.")

    def test_email_verification_link(self):
        user = make_user(verified=False)
        from core.logic.accounts import make_verify_token
        res = self.client.get(f"/verify-email/{make_verify_token(user)}/")
        self.assertEqual(res.status_code, 302)
        user.refresh_from_db()
        self.assertTrue(user.is_email_verified)
        self.assertTrue(Notification.objects.filter(user=user, type=NotificationType.ACCOUNT_VERIFIED).exists())

    @override_settings(BEHIND_PROXY=True, LOGIN_MAX_FAILURES=2)
    def test_behind_ngrok_a_stranger_cannot_lock_the_owner_out(self):
        user = make_user("lock@g.batstate-u.edu.ph", "+639174444444")
        # ngrok adds the real address last; the stranger writes the owner's address in front of it.
        stranger = {"HTTP_X_FORWARDED_FOR": "198.51.100.7, 203.0.113.9", "REMOTE_ADDR": "127.0.0.1"}
        for _ in range(3):
            res = post(self.client, "/api/auth/login/", {"email": user.email, "password": "wrong"}, **stranger)
        self.assertEqual(res.status_code, 429)

        owner = {"HTTP_X_FORWARDED_FOR": "198.51.100.7", "REMOTE_ADDR": "127.0.0.1"}
        res = post(Client(), "/api/auth/login/", {"email": user.email, "password": PASSWORD}, **owner)
        self.assertEqual(res.status_code, 200)

    @override_settings(LOGIN_MAX_FAILURES=2)
    def test_without_a_proxy_the_forwarded_header_is_ignored(self):
        user = make_user("noproxy@g.batstate-u.edu.ph", "+639175555555")
        for n in range(3):  # a new made-up address each time must not reset the count
            res = post(self.client, "/api/auth/login/", {"email": user.email, "password": "wrong"},
                       HTTP_X_FORWARDED_FOR=f"203.0.113.{n}")
        self.assertEqual(res.status_code, 429)

    def test_a_proxy_without_behind_proxy_set_is_reported_once(self):
        from core.logic import security
        with patch.object(security, "_proxy_warning_shown", False), self.assertLogs("core.logic.security", "WARNING") as logs:
            self.client.get("/login/", HTTP_X_FORWARDED_FOR="203.0.113.9")
            self.client.get("/login/", HTTP_X_FORWARDED_FOR="203.0.113.9")
        self.assertEqual(len(logs.records), 1)
        self.assertIn("DJANGO_BEHIND_PROXY=1", logs.output[0])

    def test_deactivated_account_cannot_log_in(self):
        user = make_user()
        user.is_active = False
        user.save()
        res = post(self.client, "/api/auth/login/", {"email": user.email, "password": PASSWORD})
        self.assertEqual(res.status_code, 403)


class PasswordResetTests(TestCase):
    def setUp(self):
        cache.clear()  # the per-address limit counts across tests: every test client is 127.0.0.1
        self.user = make_user()

    def test_full_reset_flow_with_cooldown(self):
        res = post(self.client, "/api/auth/reset/send-code/", {"identifier": self.user.email})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["cooldown"], 60)
        code = re.search(r"code is (\d{6})", mail.outbox[0].body).group(1)

        res = post(self.client, "/api/auth/reset/send-code/", {"identifier": self.user.email})
        self.assertEqual(res.status_code, 200)  # the same answer as always, so it shows nothing...
        self.assertEqual(len(mail.outbox), 1)  # ...but the 60-second cooldown means no second code

        res = post(self.client, "/api/auth/reset/change-password/", {"password": "New@12345", "confirm_password": "New@12345"})
        self.assertEqual(res.status_code, 403)  # cannot skip code verification

        res = post(self.client, "/api/auth/reset/verify-code/", {"identifier": self.user.email, "code": "000000"})
        self.assertEqual(res.json()["message"], "Invalid or expired verification code.")

        res = post(self.client, "/api/auth/reset/verify-code/", {"identifier": self.user.email, "code": code})
        self.assertEqual(res.status_code, 200)

        res = post(self.client, "/api/auth/reset/change-password/", {"password": "New@12345", "confirm_password": "New@12345"})
        self.assertEqual(res.json()["message"], "Your password has been changed successfully.")
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("New@12345"))

    def test_a_stranger_cannot_tell_who_is_registered(self):
        known = post(self.client, "/api/auth/reset/send-code/", {"identifier": self.user.email})
        unknown = post(self.client, "/api/auth/reset/send-code/", {"identifier": "nobody@g.batstate-u.edu.ph"})
        self.assertEqual((unknown.status_code, unknown.json()), (known.status_code, known.json()))
        self.assertEqual(len(mail.outbox), 1)
        for phone in (self.user.mobile, "+639179999999"):
            res = post(self.client, "/api/auth/reset/send-code/", {"identifier": phone})
            self.assertEqual(res.json()["message"], "If this mobile number is registered, we sent a verification code to it.")

        res = post(self.client, "/api/auth/reset/verify-code/", {"identifier": "nobody@g.batstate-u.edu.ph", "code": "123456"})
        self.assertEqual((res.status_code, res.json()["message"]), (400, "Invalid or expired verification code."))

    def test_a_failed_sms_answers_like_an_unregistered_number(self):
        unknown = post(self.client, "/api/auth/reset/send-code/", {"identifier": "+639179999999"})
        with patch("core.logic.accounts.send_sms", side_effect=RuntimeError("SMS service down")):
            known = post(self.client, "/api/auth/reset/send-code/", {"identifier": self.user.mobile})
        self.assertEqual((known.status_code, known.json()), (unknown.status_code, unknown.json()))
        self.assertFalse(PasswordResetCode.objects.exists())  # nothing was sent, so they may ask again at once

    @override_settings(RESET_MAX_SENDS_PER_IP_PER_HOUR=2)
    def test_one_address_can_only_ask_for_a_few_codes_an_hour(self):
        for n in range(2):
            res = post(self.client, "/api/auth/reset/send-code/", {"identifier": f"+63917000000{n}"})
            self.assertEqual(res.status_code, 200)
        res = post(self.client, "/api/auth/reset/send-code/", {"identifier": self.user.email})
        self.assertEqual(res.status_code, 429)
        self.assertEqual(mail.outbox, [])

    def test_expired_code(self):
        post(self.client, "/api/auth/reset/send-code/", {"identifier": self.user.email})
        code = re.search(r"code is (\d{6})", mail.outbox[0].body).group(1)
        PasswordResetCode.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        res = post(self.client, "/api/auth/reset/verify-code/", {"identifier": self.user.email, "code": code})
        self.assertEqual(res.json()["message"], "Invalid or expired verification code.")

    def test_code_is_burned_after_too_many_wrong_attempts(self):
        post(self.client, "/api/auth/reset/send-code/", {"identifier": self.user.email})
        code = re.search(r"code is (\d{6})", mail.outbox[0].body).group(1)
        for _ in range(5):
            post(self.client, "/api/auth/reset/verify-code/", {"identifier": self.user.email, "code": "111111"})
        res = post(self.client, "/api/auth/reset/verify-code/", {"identifier": self.user.email, "code": code})
        self.assertEqual(res.status_code, 400)


class InventoryFlowTests(TestCase):
    def setUp(self):
        self.user = make_user()
        self.other = make_user("ben@g.batstate-u.edu.ph", "+639172222222")
        self.admin = User.objects.create_superuser("admin@reuse.local", "Admin@12345", first_name="Admin", last_name="User")
        self.item = Item.objects.create(name="Projector", category="av", total_qty=3)
        self.client.force_login(self.user)

    def submit(self, quantity=1, **extra):
        return post(self.client, "/api/requests/", request_payload(self.item, quantity, **extra))

    def test_request_is_validated_against_availability(self):
        res = self.submit(quantity=5)
        self.assertEqual(res.status_code, 409)
        res = self.submit(quantity=2)
        self.assertEqual(res.status_code, 201)
        self.assertEqual(res.json()["request"]["id"], "R00001")
        self.assertEqual(res.json()["request"]["status"], "pending")

    def test_form_validation(self):
        res = self.submit(reason="other", reason_other="")
        self.assertIn("reason_other", res.json()["errors"])
        res = self.submit(borrow_date="2020-01-01")
        self.assertIn("borrow_date", res.json()["errors"])
        data = request_payload(self.item)
        data["return_date"], data["return_time"] = data["borrow_date"], data["borrow_time"]
        res = post(self.client, "/api/requests/", data)
        self.assertIn("return_date", res.json()["errors"])

    def test_borrow_lasts_at_least_three_hours_within_office_hours(self):
        day = (timezone.localdate() + timedelta(days=1)).isoformat()
        next_day = (timezone.localdate() + timedelta(days=2)).isoformat()
        cases = [  # borrow time, return day, return time -> field with the error, or None when accepted
            ("09:00", day, "11:59", "return_date"),       # 2 hours 59 minutes
            ("09:00", day, "12:00", None),                # exactly 3 hours
            ("06:30", day, "12:00", "borrow_date"),       # before the office opens
            ("17:00", next_day, "09:00", "borrow_date"),  # no pickups at closing time
            ("16:30", next_day, "07:00", None),           # a late pickup comes back the next morning
            ("09:00", day, "17:00", None),                # returns are taken until 5:00 PM
            ("09:00", day, "17:30", "return_date"),       # after closing
        ]
        for borrow, return_day, return_time, error in cases:
            res = self.submit(borrow_date=day, borrow_time=borrow, return_date=return_day, return_time=return_time)
            errors = res.json().get("errors", {})
            if error:
                self.assertIn(error, errors, (borrow, return_time))
            else:
                self.assertEqual(res.status_code, 201, (borrow, return_time, errors))
        res = self.submit(borrow_date=day, borrow_time="09:00", return_date=day, return_time="10:00")
        self.assertEqual(res.json()["errors"]["return_date"], "The item must be borrowed for at least 3 hours.")

    def test_full_lifecycle_and_inventory_counts(self):
        req = BorrowRequest.objects.get(request_id=self.submit(quantity=2).json()["request"]["id"])

        with self.captureOnCommitCallbacks(execute=True):
            borrowing_logic.approve_request(req.pk, self.admin)
        self.item.refresh_from_db()
        self.assertEqual((self.item.reserved_qty, self.item.available_qty), (2, 1))
        req.refresh_from_db()
        self.assertEqual(req.approval_id, "A00001")

        borrowing = borrowing_logic.confirm_pickup(req.pk, self.admin)
        self.assertEqual(borrowing.borrowing_id, "B00001")
        self.item.refresh_from_db()
        self.assertEqual((self.item.reserved_qty, self.item.borrowed_qty, self.item.times_borrowed), (0, 2, 1))

        res = self.client.get("/api/returns/")
        self.assertEqual(len(res.json()["returns"]), 1)

        with self.captureOnCommitCallbacks(execute=True):
            borrowing_logic.confirm_return(borrowing.pk, self.admin)
        self.item.refresh_from_db()
        self.assertEqual((self.item.borrowed_qty, self.item.available_qty), (0, 3))
        self.assertTrue(Notification.objects.filter(user=self.user, type=NotificationType.RETURN_CONFIRMED).exists())
        self.assertEqual(self.client.get("/api/returns/").json()["returns"], [])

    def test_dashboard_lists_reservations_ready_for_pickup(self):
        req = BorrowRequest.objects.get(request_id=self.submit().json()["request"]["id"])
        self.assertEqual(self.client.get("/api/dashboard/").json()["ready_for_pickup"], [])
        borrowing_logic.approve_request(req.pk, self.admin)
        ready = self.client.get("/api/dashboard/").json()["ready_for_pickup"]
        self.assertEqual([r["id"] for r in ready], [req.request_id])
        borrowing_logic.confirm_pickup(req.pk, self.admin)
        self.assertEqual(self.client.get("/api/dashboard/").json()["ready_for_pickup"], [])

    def test_old_returns_links_go_to_borrowed_page(self):
        res = self.client.get("/returns/?open=B00001")
        self.assertRedirects(res, "/borrowed/?open=B00001", fetch_redirect_response=False)
        self.assertEqual(self.client.get("/borrowed/").status_code, 200)

    def test_cannot_reserve_more_than_available(self):
        first = BorrowRequest.objects.get(request_id=self.submit(quantity=3).json()["request"]["id"])
        self.client.force_login(self.other)
        # A second request for 3 is allowed (still available at submit time) but approval must fail.
        second = BorrowRequest.objects.get(
            request_id=post(self.client, "/api/requests/", request_payload(self.item, 3)).json()["request"]["id"]
        )
        borrowing_logic.approve_request(first.pk, self.admin)
        with self.assertRaises(borrowing_logic.ServiceError):
            borrowing_logic.approve_request(second.pk, self.admin)
        self.item.refresh_from_db()
        self.assertEqual(self.item.reserved_qty, 3)

    def test_edit_and_cancel_rules(self):
        rid = self.submit(quantity=1).json()["request"]["id"]
        res = post(self.client, f"/api/requests/{rid}/", request_payload(self.item, 2), method="patch")
        self.assertEqual(res.json()["request"]["quantity"], 2)

        req = BorrowRequest.objects.get(request_id=rid)
        borrowing_logic.approve_request(req.pk, self.admin)
        res = post(self.client, f"/api/requests/{rid}/", request_payload(self.item, 1), method="patch")
        self.assertEqual(res.status_code, 409)  # approved reservations cannot be edited

        res = post(self.client, f"/api/requests/{rid}/cancel/", {})
        self.assertEqual(res.json()["request"]["status"], "canceled")
        self.item.refresh_from_db()
        self.assertEqual(self.item.reserved_qty, 0)  # released automatically
        self.assertTrue(Notification.objects.filter(type=NotificationType.RESERVATION_CANCELED).exists())

    def test_ids_are_never_reused(self):
        first = self.submit(quantity=1).json()["request"]["id"]
        post(self.client, f"/api/requests/{first}/cancel/", {})
        second = self.submit(quantity=1).json()["request"]["id"]
        self.assertNotEqual(first, second)

    def test_users_cannot_see_each_others_records(self):
        rid = self.submit().json()["request"]["id"]
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(f"/api/requests/{rid}/").status_code, 404)
        self.assertEqual(post(self.client, f"/api/requests/{rid}/cancel/", {}).status_code, 404)
        self.assertEqual(self.client.get(f"/api/receipts/{rid}/").status_code, 404)
        self.assertEqual(self.client.get("/api/requests/").json()["requests"], [])

    def test_one_receipt_per_transaction(self):
        rid = self.submit().json()["request"]["id"]
        req = BorrowRequest.objects.get(request_id=rid)
        listed = self.client.get("/api/requests/").json()["requests"][0]
        self.assertEqual(listed["receipt_id"], rid)
        self.assertNotIn("receipts", listed)

        first = self.client.get(f"/api/receipts/{rid}/").json()["receipt"]
        self.assertEqual((first["id"], first["approval_id"], first["borrowing_id"], first["return_id"]), (rid, None, None, None))

        borrowing_logic.approve_request(req.pk, self.admin)
        borrowing = borrowing_logic.confirm_pickup(req.pk, self.admin)
        borrowing_logic.confirm_return(borrowing.pk, self.admin)
        req.refresh_from_db()
        borrowing.refresh_from_db()
        ids = [rid, req.approval_id, borrowing.borrowing_id, borrowing.return_id]
        self.assertTrue(all(ids))

        # The request, approval, borrowing and return IDs all open the same single receipt.
        receipts = [self.client.get(f"/api/receipts/{i}/").json()["receipt"] for i in ids]
        for receipt in receipts:
            self.assertEqual(receipt, receipts[0])
        self.assertEqual((receipts[0]["id"], receipts[0]["status"]), (rid, "Returned"))
        self.assertEqual(receipts[0]["return_id"], borrowing.return_id)
        self.assertIsNotNone(receipts[0]["returned_at"])
        self.assertNotIn("type", receipts[0])
        detail = self.client.get(f"/api/borrowings/{borrowing.borrowing_id}/").json()["borrowing"]
        self.assertEqual(detail["receipt_id"], rid)

        # Nobody else can open any of them, and unknown IDs are 404.
        self.client.force_login(self.other)
        for i in ids + ["X00001", "R99999"]:
            self.assertEqual(self.client.get(f"/api/receipts/{i}/").status_code, 404, i)

    def test_anonymous_requests_are_rejected(self):
        self.client.logout()
        self.assertEqual(self.client.get("/api/items/").status_code, 401)
        self.assertEqual(self.client.get("/dashboard/").status_code, 302)

    def test_search_and_category_filter_work_together(self):
        Item.objects.create(name="Projector Screen", category="av", total_qty=1)
        Item.objects.create(name="Projector Lamp", category="tools", total_qty=1)
        res = self.client.get("/api/items/?q=proj&category=av")
        names = sorted(i["name"] for i in res.json()["items"])
        self.assertEqual(names, ["Projector", "Projector Screen"])


class AvailabilityNotificationTests(TestCase):
    def setUp(self):
        self.user = make_user()
        self.admin = User.objects.create_superuser("admin@reuse.local", "Admin@12345", first_name="Admin", last_name="User")
        self.item = Item.objects.create(name="Wireless Presenter", category="av", total_qty=1, repair_qty=1)
        self.client.force_login(self.user)

    def test_only_subscribers_are_notified_once(self):
        stranger = make_user("zed@g.batstate-u.edu.ph", "+639173333333")
        res = post(self.client, f"/api/items/{self.item.pk}/subscribe/", {})
        self.assertEqual(res.status_code, 200)

        with self.captureOnCommitCallbacks(execute=True):
            self.item.repair_qty = 0
            self.item.save()
            borrowing_logic.item_stock_changed(self.item, 0)
            borrowing_logic.item_stock_changed(self.item, 0)  # a second trigger must not duplicate

        notes = Notification.objects.filter(type=NotificationType.ITEM_AVAILABLE)
        self.assertEqual(notes.count(), 1)
        self.assertEqual(notes.first().user, self.user)
        self.assertEqual(notes.first().message, "Wireless Presenter is now available!")
        self.assertFalse(Notification.objects.filter(user=stranger).exists())
        self.assertTrue(ItemSubscription.objects.get(user=self.user).notified_at)

    def test_cannot_subscribe_to_an_available_item(self):
        self.item.repair_qty = 0
        self.item.save()
        res = post(self.client, f"/api/items/{self.item.pk}/subscribe/", {})
        self.assertEqual(res.status_code, 409)


class NotificationApiTests(TestCase):
    def setUp(self):
        self.user = make_user()
        self.client.force_login(self.user)
        for i in range(3):
            Notification.objects.create(user=self.user, type="item_available", message=f"n{i}")

    def test_mark_one_and_all_read_newest_first(self):
        data = self.client.get("/api/notifications/").json()["notifications"]
        self.assertEqual([n["message"] for n in data], ["n2", "n1", "n0"])
        post(self.client, f"/api/notifications/{data[0]['id']}/read/", {})
        self.assertEqual(self.client.get("/api/me/").json()["unread_count"], 2)
        post(self.client, "/api/notifications/read-all/", {})
        self.assertEqual(self.client.get("/api/me/").json()["unread_count"], 0)


class DueNotificationCommandTests(TestCase):
    def test_due_soon_and_overdue_created_once(self):
        from django.core.management import call_command

        user = make_user()
        admin = User.objects.create_superuser("admin@reuse.local", "Admin@12345", first_name="Admin", last_name="User")
        item = Item.objects.create(name="Projector", category="av", total_qty=2)
        for hours in (3, 5):
            req = BorrowRequest.objects.create(
                request_id=f"R9000{hours}", user=user, item=item, quantity=1,
                borrow_at=timezone.now(), return_at=timezone.now() + timedelta(hours=hours),
                reason="class_activity", status=RequestStatus.APPROVED,
            )
            item.reserved_qty += 1
            item.save()
            borrowing_logic.confirm_pickup(req.pk, admin)
        Borrowing.objects.filter(request__request_id="R90003").update(due_at=timezone.now() - timedelta(hours=1))

        call_command("process_due_notifications")
        call_command("process_due_notifications")  # running twice must not duplicate
        self.assertEqual(Notification.objects.filter(type=NotificationType.OVERDUE).count(), 1)
        self.assertEqual(Notification.objects.filter(type=NotificationType.DUE_SOON).count(), 1)


class CommandSendsBeforeExitingTests(TestCase):
    @override_settings(NOTIFY_IN_BACKGROUND=True)
    def test_reminders_made_by_the_command_are_emailed_before_it_returns(self):
        user = make_user()
        admin = User.objects.create_superuser("admin@reuse.local", "Admin@12345", first_name="Admin", last_name="User")
        item = Item.objects.create(name="Projector", category="av", total_qty=1, reserved_qty=1)
        req = BorrowRequest.objects.create(
            request_id="R90001", user=user, item=item, quantity=1, borrow_at=timezone.now(),
            return_at=timezone.now() + timedelta(hours=3), reason="class_activity", status=RequestStatus.APPROVED,
        )
        borrowing_logic.confirm_pickup(req.pk, admin)

        with self.captureOnCommitCallbacks(execute=True):
            call_command("process_due_notifications", stdout=StringIO())
        # The process exits right after: a send left to a background thread would be cut off.
        self.assertEqual([m.to for m in mail.outbox], [[user.email]])
        self.assertIn("Projector is due for return", mail.outbox[0].body)


class EmailAndSmsDeliveryTests(TestCase):
    """Email/SMS go out after the page answers; the scheduled command finishes any send that never happened."""

    def setUp(self):
        self.user = make_user()

    def notify(self):
        return create_notification(self.user, NotificationType.ITEM_AVAILABLE, "Projector is now available!",
                                   channels=("web", "email"))

    def test_email_is_recorded_as_pending_before_it_is_sent(self):
        note = self.notify()  # the send waits for the commit, which never comes in this test
        self.assertEqual(note.deliveries.get(channel="email").status, DeliveryStatus.PENDING)

    def test_command_sends_an_email_that_was_never_sent(self):
        note = self.notify()
        Notification.objects.filter(pk=note.pk).update(created_at=timezone.now() - timedelta(minutes=10))
        fresh = self.notify()  # its sender may still be on the way: leave it alone

        call_command("process_due_notifications", stdout=StringIO())
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(note.deliveries.get(channel="email").status, DeliveryStatus.SENT)
        self.assertEqual(fresh.deliveries.get(channel="email").status, DeliveryStatus.PENDING)

    def test_messages_older_than_a_day_are_skipped_not_sent_late(self):
        old_failed, old_pending, recent_failed = self.notify(), self.notify(), self.notify()
        Notification.objects.filter(pk__in=[old_failed.pk, old_pending.pk]).update(
            created_at=timezone.now() - timedelta(days=2))
        Notification.objects.filter(pk=recent_failed.pk).update(created_at=timezone.now() - timedelta(hours=1))
        Delivery.objects.filter(notification__in=[old_failed, recent_failed], channel="email").update(
            status=DeliveryStatus.FAILED, attempts=1, attempted_at=timezone.now() - timedelta(hours=1))

        call_command("process_due_notifications", stdout=StringIO())
        self.assertEqual(len(mail.outbox), 1)  # only the recent one goes out
        for note in (old_failed, old_pending):
            delivery = note.deliveries.get(channel="email")
            self.assertEqual((delivery.status, delivery.error), (DeliveryStatus.SKIPPED, "Too old to send."))
        self.assertEqual(recent_failed.deliveries.get(channel="email").status, DeliveryStatus.SENT)

    def test_an_old_overdue_reminder_is_still_retried_while_the_item_is_out(self):
        now = timezone.now()
        item = Item.objects.create(name="Projector", category="av", total_qty=3)

        def overdue_note(code, status, attempts):
            req = BorrowRequest.objects.create(
                request_id=f"R{code}", user=self.user, item=item, quantity=1, reason="class_activity",
                borrow_at=now - timedelta(days=3), return_at=now - timedelta(days=2), status=RequestStatus.FULFILLED)
            borrowing = Borrowing.objects.create(
                borrowing_id=f"B{code}", request=req, user=self.user, item=item, quantity=1,
                picked_up_at=now - timedelta(days=3), due_at=now - timedelta(days=2), status=status)
            note = create_notification(self.user, NotificationType.OVERDUE, f"B{code} is overdue.", borrowing=borrowing,
                                       dedupe_key=f"overdue:{borrowing.pk}", channels=("web", "email"))
            Notification.objects.filter(pk=note.pk).update(created_at=now - timedelta(days=2))
            Delivery.objects.filter(notification=note, channel="email").update(
                status=DeliveryStatus.FAILED, attempts=attempts, attempted_at=now - timedelta(hours=1))
            return note

        overdue = overdue_note("00001", BorrowingStatus.ACTIVE, attempts=1)
        worn_out = overdue_note("00002", BorrowingStatus.ACTIVE, attempts=3)
        returned = overdue_note("00003", BorrowingStatus.RETURNED, attempts=1)

        call_command("process_due_notifications", stdout=StringIO())
        self.assertEqual(overdue.deliveries.get(channel="email").status, DeliveryStatus.SENT)
        self.assertEqual(worn_out.deliveries.get(channel="email").status, DeliveryStatus.FAILED)  # 3 tries is the cap
        self.assertEqual(returned.deliveries.get(channel="email").status, DeliveryStatus.SKIPPED)  # already back
        self.assertEqual(len(mail.outbox), 1)

    def test_an_email_another_sender_is_sending_is_not_sent_twice(self):
        note = self.notify()
        note.deliveries.filter(channel="email").update(attempts=1, attempted_at=timezone.now())
        self.assertIsNone(deliver_one(note, "email"))
        self.assertEqual(mail.outbox, [])

    def test_two_retries_of_a_failed_email_send_it_once(self):
        note = self.notify()
        note.deliveries.filter(channel="email").update(status=DeliveryStatus.FAILED, attempts=1,
                                                       attempted_at=timezone.now() - timedelta(minutes=20))
        stale = Delivery.objects.get(notification=note, channel="email")
        with patch("core.logic.notifications.Delivery.objects.get_or_create", return_value=(stale, False)):
            deliver_one(note, "email")
            deliver_one(note, "email")  # a second command run that read the same failed row
        self.assertEqual(len(mail.outbox), 1)


@unittest.skipUnless(connection.vendor == "postgresql", "the sender thread needs committed rows")
class BackgroundSendingTests(TransactionTestCase):
    @override_settings(NOTIFY_IN_BACKGROUND=True)
    def test_email_is_sent_off_the_request_thread(self):
        user = make_user()
        sent_on = []
        done = threading.Event()

        def fake_send_mail(*args, **kwargs):
            sent_on.append(threading.current_thread())
            done.set()

        with patch("core.logic.notifications.send_mail", fake_send_mail):
            with transaction.atomic():
                note = create_notification(user, NotificationType.ITEM_AVAILABLE, "Projector is now available!",
                                           channels=("web", "email"))
            self.assertTrue(done.wait(10), "the background sender never sent the email")
        self.assertNotEqual(sent_on, [threading.current_thread()])
        for _ in range(50):  # the sender saves the result right after sending
            if note.deliveries.get(channel="email").status == DeliveryStatus.SENT:
                break
            time.sleep(0.1)
        self.assertEqual(note.deliveries.get(channel="email").status, DeliveryStatus.SENT)


class CustomAdminPagesTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(
            email="admin@reuse.com", password="Admin@1234", first_name="REUSE", last_name="Administrator",
            user_type="staff",
        )
        self.client.force_login(self.admin)

    def test_custom_admin_pages_render(self):
        for url in (
            "/admin-dashboard/", "/admin-dashboard/items/", "/admin-dashboard/requests/", "/admin-dashboard/borrowings/", "/admin-dashboard/returns/",
            "/admin-dashboard/users/", "/admin-dashboard/notifications/",
        ):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)

    def test_requests_list_puts_pending_first(self):
        user = make_user()
        item = Item.objects.create(name="Projector", category="av", total_qty=3)
        client = Client()
        client.force_login(user)
        first = post(client, "/api/requests/", request_payload(item)).json()["request"]["id"]
        second = post(client, "/api/requests/", request_payload(item, 2)).json()["request"]["id"]
        borrowing_logic.approve_request(BorrowRequest.objects.get(request_id=second).pk, self.admin)
        listed = [r.request_id for r in self.client.get("/admin-dashboard/requests/").context["requests"]]
        self.assertEqual(listed, [first, second])

    def test_static_urls_change_with_the_file(self):
        html = self.client.get("/admin-dashboard/").content.decode()
        self.assertRegex(html, r"/static/css/style\.css\?v=\d+")

    def test_admin_can_add_and_archive_inventory_item(self):
        response = self.client.post("/admin-dashboard/items/save/", {
            "name": "Test Projector", "category": "av", "condition": "good",
            "total_qty": "3", "repair_qty": "0", "description": "Testing",
            "image_url": "",
        })
        self.assertEqual(response.status_code, 302)
        item = Item.objects.get(name="Test Projector")
        self.assertEqual(item.total_qty, 3)
        response = self.client.post(f"/admin-dashboard/items/{item.pk}/toggle/")
        self.assertEqual(response.status_code, 302)
        item.refresh_from_db()
        self.assertFalse(item.is_active)

    def test_staff_login_redirects_to_custom_dashboard(self):
        self.client.logout()
        login = lambda client: client.post(
            "/api/auth/login/",
            data=json.dumps({"email": "admin@reuse.com", "password": "Admin@1234"}),
            content_type="application/json",
        )
        # The superuser signs in with the password alone and lands on the custom dashboard.
        self.assertEqual(self.client.get("/admin-dashboard/").status_code, 302)
        self.assertEqual(login(self.client).json(), {"ok": True, "redirect": "/admin-dashboard/"})
        self.assertEqual(self.client.get("/admin-dashboard/").status_code, 200)

    def test_rejecting_with_the_longest_reason_and_item_name_is_saved_and_notified(self):
        item = Item.objects.create(name="P" * 150, category="av", total_qty=3)  # the longest name allowed
        borrower = Client()
        borrower.force_login(make_user())
        self.assertEqual(post(borrower, "/api/requests/", request_payload(item)).status_code, 201)
        req = BorrowRequest.objects.get()
        reason = "r" * 400  # the form stops at 300, a hand-made request does not
        self.client.post(f"/admin-dashboard/requests/{req.pk}/reject/", {"rejection_reason": reason})
        req.refresh_from_db()
        self.assertEqual((req.status, req.rejection_reason), ("rejected", reason[:300]))
        note = Notification.objects.get(request=req)
        self.assertTrue(note.message.endswith(f"Reason: {reason[:300]}."))

    def test_django_admin_cannot_type_over_reserved_or_borrowed_units(self):
        item = Item.objects.create(name="Projector", category="av", total_qty=3)
        page = self.client.get(f"/admin/core/item/{item.pk}/change/")
        self.assertEqual(page.status_code, 200)
        self.assertNotContains(page, 'name="reserved_qty"')
        self.assertNotContains(page, 'name="borrowed_qty"')


@unittest.skipUnless(connection.vendor == "postgresql", "needs row locks")
class ItemEditDuringApprovalTests(TransactionTestCase):
    """An item edit saved at the same moment as an approval must keep the approval's reservation."""

    def setUp(self):
        self.admin = User.objects.create_superuser("admin@reuse.com", "Admin@1234", first_name="R", last_name="A")
        self.item = Item.objects.create(name="Projector", category="av", total_qty=3)
        self.staff = Client()
        self.staff.force_login(self.admin)

    def edit_while_an_approval_holds_the_row(self, url, form):
        """Another transaction locks the row and reserves 1 unit; the edit arrives before it commits."""
        def edit():
            try:
                self.staff.post(url, form)
            finally:
                connection.close()

        worker = threading.Thread(target=edit)
        with transaction.atomic():
            Item.objects.select_for_update().get(pk=self.item.pk)
            Item.objects.filter(pk=self.item.pk).update(reserved_qty=1)
            worker.start()
            time.sleep(0.5)  # let the edit reach the row before the approval commits
        worker.join(10)
        self.item.refresh_from_db()
        self.assertEqual((self.item.name, self.item.reserved_qty), ("Projector HD", 1))

    def test_manage_items_page(self):
        self.edit_while_an_approval_holds_the_row("/admin-dashboard/items/save/", {
            "item_id": self.item.pk, "name": "Projector HD", "category": "av", "condition": "good",
            "total_qty": "3", "repair_qty": "0",
        })

    def test_django_admin(self):
        added = timezone.localtime(self.item.date_added)
        self.edit_while_an_approval_holds_the_row(f"/admin/core/item/{self.item.pk}/change/", {
            "name": "Projector HD", "description": "", "category": "av", "condition": "good", "image_url": "",
            "pickup_return_area": self.item.pickup_return_area, "total_qty": "3", "reserved_qty": "0",
            "borrowed_qty": "0", "repair_qty": "0", "date_added_0": added.strftime("%Y-%m-%d"),
            "date_added_1": added.strftime("%H:%M:%S"), "is_active": "on", "_save": "Save",
        })
