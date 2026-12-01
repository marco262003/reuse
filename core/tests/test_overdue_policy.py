"""Overdue policy: warning at 30 minutes late, block + late mark at 60, partial returns."""
from datetime import timedelta
from io import StringIO

from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from core.logic.borrowing import ServiceError, approve_request, confirm_return, create_request, free_units
from core.models import Borrowing, BorrowingStatus, Item, Notification, NotificationType, User
from core.tests.test_analytics import borrow, make_user
from core.tests.test_feedback import form, pending, at

MIN = timedelta(minutes=1)


def make_admin():
    return User.objects.create_user("boss@reuse.com", "Strong@123", first_name="B", last_name="S",
                                    is_staff=True, mobile="+639170000099")


def out(user, item, due, qty=1):
    """An active loan picked up in the past (3 hours before `due` at the latest), with its stock counted out."""
    loan = borrow(user, item, min(due - 180 * MIN, timezone.now() - 60 * MIN), due, qty=qty)
    Item.objects.filter(pk=item.pk).update(borrowed_qty=qty)
    return loan


class LateMarkTests(TestCase):
    def setUp(self):
        self.user = make_user(1)
        self.item = Item.objects.create(name="Racket", category="sports", total_qty=3)

    def test_active_marked_only_after_60_minutes(self):
        now = timezone.now()
        loan = borrow(self.user, self.item, now - 3 * 60 * MIN, now - 59 * MIN)
        self.assertFalse(loan.is_penalized)
        loan.due_at = now - 61 * MIN
        self.assertTrue(loan.is_penalized)

    def test_returned_judged_by_handback_not_confirmation(self):
        due = timezone.now() - 5 * 60 * MIN
        loan = borrow(self.user, self.item, due - 60 * MIN, due, returned=due + 45 * MIN)
        loan.confirmed_at = due + 90 * MIN
        self.assertFalse(loan.is_penalized)
        loan.returned_at = due + 61 * MIN
        self.assertTrue(loan.is_penalized)

    def test_legacy_return_has_no_mark(self):
        due = timezone.now() - 10 * 60 * MIN
        loan = borrow(self.user, self.item, due - 60 * MIN, due, returned=due + 5 * 60 * MIN)
        self.assertEqual((loan.status, loan.confirmed_at), (BorrowingStatus.RETURNED, None))
        self.assertFalse(loan.is_penalized)

    def test_units_out(self):
        now = timezone.now()
        loan = borrow(self.user, self.item, now - MIN, now + 60 * MIN, qty=3)
        loan.returned_qty = 2
        self.assertEqual(loan.units_out, 1)


class BlockAndReturnTests(TestCase):
    def setUp(self):
        self.admin, self.user = make_admin(), make_user(1)
        self.item = Item.objects.create(name="Racket", category="sports", total_qty=3)
        self.other = Item.objects.create(name="Ball", category="sports", total_qty=5)

    def test_blocked_only_from_60_minutes(self):
        loan = out(self.user, self.item, timezone.now() - 59 * MIN)
        waiting = create_request(self.user, form(self.other, 2, 3))
        loan.due_at = timezone.now() - 61 * MIN
        loan.save()
        with self.assertRaisesMessage(ServiceError, "You have an overdue item"):
            create_request(self.user, form(self.other, 3, 4))
        with self.assertRaisesMessage(ServiceError, "has an overdue item"):
            approve_request(waiting.pk, self.admin)

    def test_handback_at_45_confirmed_at_90_no_mark_and_unblocked(self):
        due = timezone.now() - 90 * MIN
        loan = confirm_return(out(self.user, self.item, due).pk, self.admin, returned_at=due + 45 * MIN)
        self.assertEqual(loan.status, BorrowingStatus.RETURNED)
        self.assertFalse(loan.is_penalized)
        self.assertGreater(loan.confirmed_at, loan.returned_at)
        create_request(self.user, form(self.other, 2, 3))

    def test_partial_return_keeps_block_until_last_unit(self):
        loan = out(self.user, self.item, timezone.now() - 120 * MIN, qty=3)
        loan = confirm_return(loan.pk, self.admin, quantity=2)
        self.item.refresh_from_db()
        self.assertEqual((loan.status, loan.returned_qty, self.item.borrowed_qty, loan.return_id),
                         (BorrowingStatus.ACTIVE, 2, 1, None))
        self.assertIn("1 still out", Notification.objects.filter(borrowing=loan).latest("id").message)
        with self.assertRaisesMessage(ServiceError, "You have an overdue item"):
            create_request(self.user, form(self.other, 2, 3))
        loan = confirm_return(loan.pk, self.admin)
        self.assertEqual(loan.status, BorrowingStatus.RETURNED)
        self.assertTrue(loan.return_id)
        create_request(self.user, form(self.other, 2, 3))

    def test_confirm_more_than_out_is_refused(self):
        loan = out(self.user, self.item, timezone.now() - 120 * MIN, qty=3)
        confirm_return(loan.pk, self.admin, quantity=2)
        with self.assertRaisesMessage(ServiceError, "Enter between 1 and 1 units."):
            confirm_return(loan.pk, self.admin, quantity=2)

    def test_handback_time_validated(self):
        loan = out(self.user, self.item, timezone.now() - 120 * MIN)
        with self.assertRaisesMessage(ServiceError, "can't be in the future"):
            confirm_return(loan.pk, self.admin, returned_at=timezone.now() + MIN)
        with self.assertRaisesMessage(ServiceError, "before the pickup"):
            confirm_return(loan.pk, self.admin, returned_at=loan.picked_up_at - MIN)

    def test_partial_return_frees_units_for_booking(self):
        due = at(2)
        loan = out(self.user, self.item, due, qty=3)
        confirm_return(loan.pk, self.admin, quantity=2, returned_at=timezone.now())
        self.item.refresh_from_db()
        self.assertEqual(free_units(self.item, due - 60 * MIN, due - 30 * MIN), 2)
        client = self.client
        client.force_login(make_user(2))
        bookings = client.get(f"/api/items/{self.item.pk}/bookings/").json()["bookings"]
        self.assertEqual([b["quantity"] for b in bookings], [1])


class JobTimingTests(TestCase):
    """The 30-minute warning and the 1-hour penalty, each on its own."""

    def setUp(self):
        self.user = make_user(1)
        self.item = Item.objects.create(name="Racket", category="sports", total_qty=3)
        self.other = Item.objects.create(name="Ball", category="sports", total_qty=5)

    def run_job(self, times=2):
        for _ in range(times):
            call_command("process_due_notifications", stdout=StringIO())

    def overdue_keys(self):
        return sorted(Notification.objects.filter(type=NotificationType.OVERDUE).values_list("dedupe_key", flat=True))

    def test_nothing_before_30_minutes(self):
        out(self.user, self.item, timezone.now() - 29 * MIN)
        self.run_job()
        self.assertEqual(self.overdue_keys(), [])

    def test_warning_only_at_30(self):
        loan = out(self.user, self.item, timezone.now() - 31 * MIN)
        self.run_job()
        self.assertEqual(self.overdue_keys(), [f"overdue:{loan.pk}"])
        self.assertIn("within 30 minutes", Notification.objects.get(dedupe_key=f"overdue:{loan.pk}").message)
        create_request(self.user, form(self.other, 2, 3))  # warning only: not blocked

    def test_penalty_at_60_independent_of_warning(self):
        loan = out(self.user, self.item, timezone.now() - 31 * MIN)
        self.run_job(1)  # the warning has gone out
        loan.due_at = timezone.now() - 61 * MIN
        loan.save()
        self.run_job()
        self.assertEqual(self.overdue_keys(), [f"overdue:{loan.pk}", f"penalty:{loan.pk}"])
        self.assertIn("1 hour overdue", Notification.objects.get(dedupe_key=f"penalty:{loan.pk}").message)
        with self.assertRaisesMessage(ServiceError, "You have an overdue item"):
            create_request(self.user, form(self.other, 2, 3))

    def test_first_run_late_sends_both_once(self):
        loan = out(self.user, self.item, timezone.now() - 180 * MIN)
        self.run_job()
        self.assertEqual(self.overdue_keys(), [f"overdue:{loan.pk}", f"penalty:{loan.pk}"])
        warning, penalty = (Notification.objects.get(dedupe_key=k) for k in self.overdue_keys())
        self.assertLess(warning.pk, penalty.pk)  # warning first


class StaffReturnPageTests(TestCase):
    def setUp(self):
        self.admin, self.user = make_admin(), make_user(1)
        self.item = Item.objects.create(name="Racket", category="sports", total_qty=3)
        self.client.force_login(self.admin)

    def test_partial_return_via_page(self):
        due = timezone.now() - 120 * MIN
        loan = out(self.user, self.item, due, qty=3)
        handed = timezone.localtime(due + 45 * MIN).replace(second=0, microsecond=0)
        self.client.post(reverse("staff_return_action", args=[loan.pk]),
                         {"condition": "good", "quantity": "2", "handed_back": handed.strftime("%Y-%m-%dT%H:%M")})
        loan.refresh_from_db()
        self.assertEqual((loan.returned_qty, loan.returned_at, loan.status), (2, handed, BorrowingStatus.ACTIVE))

    def test_late_badge_shows(self):
        out(self.user, self.item, timezone.now() - 120 * MIN)
        self.assertContains(self.client.get(reverse("staff_borrowings")), "Late (1 h+)")
        Borrowing.objects.update(due_at=timezone.now() - 10 * MIN)
        self.assertNotContains(self.client.get(reverse("staff_borrowings")), "Late (1 h+)")

    def test_borrower_api_shows_returned_qty(self):
        loan = out(self.user, self.item, timezone.now() + 60 * MIN, qty=3)
        confirm_return(loan.pk, self.admin, quantity=1)
        self.client.force_login(self.user)
        rows = self.client.get("/api/borrowings/").json()
        self.assertIn('"returned_qty": 1', str(rows).replace("'", '"'))


class DoubleConfirmTests(TestCase):
    def test_second_submit_of_the_same_form_is_refused(self):
        admin, user = make_admin(), make_user(1)
        item = Item.objects.create(name="Racket", category="sports", total_qty=3)
        loan = out(user, item, timezone.now() - 120 * MIN, qty=3)
        confirm_return(loan.pk, admin, quantity=1, expected_out=3)
        with self.assertRaisesMessage(ServiceError, "already updated"):
            confirm_return(loan.pk, admin, quantity=1, expected_out=3)  # a double click sends the same form again
        loan.refresh_from_db()
        item.refresh_from_db()
        self.assertEqual((loan.returned_qty, item.borrowed_qty), (1, 2))
