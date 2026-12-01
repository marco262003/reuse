"""Professor's feedback: date-based stock checks, expiry, overdue block, borrowing limit, dashboard and analytics."""
import threading
from datetime import datetime, time, timedelta

from django.db import connection
from django.test import Client, TestCase, TransactionTestCase, override_settings
from django.utils import timezone

from core.logic import analytics
from core.logic.borrowing import (
    ServiceError, approve_request, committed_units, confirm_pickup, confirm_return, create_request,
    expire_stale_requests, validate_request_payload,
)
from core.models import BorrowRequest, Item, Notification, RequestStatus, User
from core.tests.test_analytics import borrow, make_user

DAY = timedelta(days=1)


def at(days, hour=9):
    """Local office-hours moment `days` from today."""
    return timezone.make_aware(datetime.combine(timezone.localdate() + timedelta(days=days), time(hour)))


def pending(user, item, start, end, qty=1, reason="class_activity"):
    n = BorrowRequest.objects.count() + 1
    return BorrowRequest.objects.create(request_id=f"R9{n:04d}", user=user, item=item, quantity=qty,
                                        borrow_at=start, return_at=end, reason=reason)


def form(item, start_days, end_days, qty=1):
    return {"item_id": item.pk, "quantity": qty, "reason": "class_activity",
            "borrow_date": at(start_days).date().isoformat(), "borrow_time": "09:00",
            "return_date": at(end_days).date().isoformat(), "return_time": "15:00"}


class StockByDateTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user("boss@reuse.com", "Strong@123", first_name="B", last_name="S",
                                              is_staff=True, mobile="+639170000099")
        self.a, self.b = make_user(1), make_user(2)
        self.item = Item.objects.create(name="Projector", category="av", total_qty=2)

    def test_request_within_stock_is_approved(self):
        approve_request(pending(self.a, self.item, at(2), at(3), qty=2).pk, self.admin)
        self.item.refresh_from_db()
        self.assertEqual(self.item.reserved_qty, 2)

    def test_request_over_stock_is_refused_with_a_reason(self):
        with self.assertRaisesMessage(ServiceError, "Only 2 free, 3 requested"):
            approve_request(pending(self.a, self.item, at(2), at(3), qty=3).pk, self.admin)

    def test_overlapping_reservations_cannot_exceed_stock(self):
        approve_request(pending(self.a, self.item, at(2), at(4)).pk, self.admin)
        approve_request(pending(self.b, self.item, at(3), at(5)).pk, self.admin)  # 2 out on day 3: still fits
        with self.assertRaisesMessage(ServiceError, "2 are already reserved or out on loan"):
            approve_request(pending(make_user(3), self.item, at(3, 10), at(3, 15)).pk, self.admin)

    def test_non_overlapping_reservations_each_get_the_full_stock(self):
        approve_request(pending(self.a, self.item, at(2), at(3), qty=2).pk, self.admin)
        approve_request(pending(self.b, self.item, at(3, 15), at(5), qty=2).pk, self.admin)  # starts when the first ends
        self.item.refresh_from_db()
        self.assertEqual(self.item.reserved_qty, 4)  # promised on different dates, never at the same time
        self.assertEqual(committed_units(self.item.pk, at(2), at(5)), 2)

    def test_units_under_repair_and_overdue_loans_are_not_lendable(self):
        Item.objects.filter(pk=self.item.pk).update(repair_qty=1)
        borrow(self.b, self.item, timezone.now() - 3 * DAY, timezone.now() - DAY)  # overdue: counts for any dates
        with self.assertRaisesMessage(ServiceError, "Only 0 free"):
            approve_request(pending(self.a, self.item, at(20), at(21)).pk, self.admin)

    def test_loan_due_before_the_request_does_not_block_it(self):
        borrow(self.b, self.item, timezone.now() - DAY, at(1), qty=2)
        approve_request(pending(self.a, self.item, at(2), at(3), qty=2).pk, self.admin)

    def test_pickup_waits_for_units_that_are_still_out(self):
        loan = borrow(self.b, self.item, timezone.now() - DAY, at(1), qty=2)
        Item.objects.filter(pk=self.item.pk).update(borrowed_qty=2)
        req = pending(self.a, self.item, at(2), at(3), qty=2)
        approve_request(req.pk, self.admin)
        with self.assertRaisesMessage(ServiceError, "Only 0 unit(s) of Projector are on the shelf"):
            confirm_pickup(req.pk, self.admin)
        confirm_return(loan.pk, self.admin)
        confirm_pickup(req.pk, self.admin)
        self.item.refresh_from_db()
        self.assertEqual((self.item.reserved_qty, self.item.borrowed_qty), (0, 2))  # moved, not counted twice

    def test_user_can_request_an_item_that_is_out_today_for_a_later_date(self):
        borrow(self.b, self.item, timezone.now() - DAY, at(1), qty=2)
        Item.objects.filter(pk=self.item.pk).update(borrowed_qty=2)
        create_request(self.a, form(self.item, 3, 4, qty=2))
        with self.assertRaises(ServiceError):
            create_request(self.a, form(self.item, 0, 1, qty=1) | {"borrow_date": at(1).date().isoformat(),
                                                                   "return_date": at(1).date().isoformat(),
                                                                   "borrow_time": "07:00", "return_time": "11:00"})


class ConcurrentApprovalTests(TransactionTestCase):
    def test_two_admins_approving_at_once_cannot_overbook(self):
        admins = [User.objects.create_user(f"boss{n}@reuse.com", "Strong@123", first_name="B", last_name="S",
                                           is_staff=True, mobile=f"+63917000009{n}") for n in (1, 2)]
        item = Item.objects.create(name="Projector", category="av", total_qty=2)
        reqs = [pending(make_user(n), item, at(2), at(3), qty=2) for n in (1, 2)]
        barrier, results = threading.Barrier(2), []

        def approve(req, admin):
            try:
                barrier.wait()
                approve_request(req.pk, admin)
                results.append("approved")
            except ServiceError:
                results.append("refused")
            finally:
                connection.close()

        threads = [threading.Thread(target=approve, args=pair) for pair in zip(reqs, admins)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(sorted(results), ["approved", "refused"])
        item.refresh_from_db()
        self.assertEqual(item.reserved_qty, 2)


class ExpiryTests(TestCase):
    def setUp(self):
        self.user = make_user(1)
        self.item = Item.objects.create(name="Cable", category="av", total_qty=1)

    def test_past_pending_expires_future_stays_and_borrower_is_told(self):
        now = timezone.now()
        old = pending(self.user, self.item, now - timedelta(minutes=10), now + DAY)
        future = pending(self.user, self.item, now + timedelta(minutes=10), now + DAY)
        self.assertEqual(expire_stale_requests(now), (1, 0))
        old.refresh_from_db(), future.refresh_from_db()
        self.assertEqual((old.status, future.status), (RequestStatus.REJECTED, RequestStatus.PENDING))
        note = Notification.objects.get(request=old)
        self.assertIn("wasn't reviewed before the borrow time", note.message)

    def test_expiry_uses_the_exact_moment_not_the_local_date(self):
        now = timezone.now()
        req = pending(self.user, self.item, now + timedelta(seconds=30), now + DAY)
        self.assertEqual(expire_stale_requests(now), (0, 0))
        self.assertEqual(expire_stale_requests(now + timedelta(minutes=1)), (1, 0))
        req.refresh_from_db()
        self.assertEqual(req.status, RequestStatus.REJECTED)


class OverdueBlockTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user("boss@reuse.com", "Strong@123", first_name="B", last_name="S",
                                              is_staff=True, mobile="+639170000099")
        self.user = make_user(1)
        self.item = Item.objects.create(name="Basketball", category="sports", total_qty=5)

    def test_overdue_borrower_is_blocked_until_the_return(self):
        create_request(self.user, form(self.item, 2, 3))  # nothing overdue: fine
        borrow(self.user, self.item, timezone.now() + timedelta(hours=1), timezone.now() + 3 * DAY)  # active, not overdue
        create_request(self.user, form(self.item, 3, 4))
        late = borrow(self.user, self.item, timezone.now() - 3 * DAY, timezone.now() - DAY)
        with self.assertRaisesMessage(ServiceError, f"You have an overdue item: Basketball ({late.borrowing_id}) was due"):
            create_request(self.user, form(self.item, 4, 5))
        waiting = BorrowRequest.objects.filter(user=self.user, status="pending").first()
        with self.assertRaisesMessage(ServiceError, "has an overdue item"):
            approve_request(waiting.pk, self.admin)
        Item.objects.filter(pk=self.item.pk).update(borrowed_qty=2)
        confirm_return(late.pk, self.admin)
        create_request(self.user, form(self.item, 4, 5))
        approve_request(waiting.pk, self.admin)


class BorrowingLimitTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user("boss@reuse.com", "Strong@123", first_name="B", last_name="S",
                                              is_staff=True, mobile="+639170000099")
        self.user = make_user(1)
        self.item = Item.objects.create(name="Net", category="sports", total_qty=3)

    def test_no_limit_until_one_is_set(self):
        validate_request_payload(form(self.item, 1, 30))

    @override_settings(MAX_BORROW_DAYS=3)
    def test_limit_applies_on_submit_and_on_approval(self):
        validate_request_payload(form(self.item, 1, 3))
        with self.assertRaisesMessage(ServiceError, "Please fix"):
            validate_request_payload(form(self.item, 1, 6))
        with self.assertRaisesMessage(ServiceError, "3-day borrowing limit"):  # e.g. a row written without the form
            approve_request(pending(self.user, self.item, at(1), at(6)).pk, self.admin)


class DashboardTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user("boss@reuse.com", "Strong@123", first_name="B", last_name="S",
                                              is_staff=True, mobile="+639170000099")
        self.client = Client()
        self.client.force_login(self.admin)

    def test_snapshot_adds_up_to_the_total_and_lists_out_of_stock_items(self):
        Item.objects.create(name="Chair", category="tools", total_qty=10, reserved_qty=2, borrowed_qty=1, repair_qty=1)
        Item.objects.create(name="Book", category="books", total_qty=6, reserved_qty=6)
        Item.objects.create(name="Projector", category="av", total_qty=2, reserved_qty=3, borrowed_qty=1)  # later-date bookings
        Item.objects.create(name="Old", category="av", total_qty=50, is_active=False)
        ctx = self.client.get("/admin-dashboard/").context
        self.assertEqual(ctx["total_units"], 18)
        self.assertEqual((ctx["available_units"], ctx["reserved_units"], ctx["borrowed_units"], ctx["repair_units"]), (6, 9, 2, 1))
        self.assertEqual([o["item"].name for o in ctx["out_of_stock"]], ["Book", "Projector"])

    def test_due_today_and_tomorrow(self):
        user, item = make_user(1), Item.objects.create(name="Ball", category="sports", total_qty=9)
        end_of_today = at(1, 0) - timedelta(minutes=1)
        if end_of_today > timezone.now():
            borrow(user, item, timezone.now() - DAY, end_of_today)
        borrow(user, item, timezone.now() - DAY, at(1, 12))
        borrow(user, item, timezone.now() - DAY, at(2, 0))  # midnight after tomorrow: not tomorrow
        borrow(user, item, timezone.now() - 2 * DAY, timezone.now() - DAY)  # overdue: not counted here
        ctx = self.client.get("/admin-dashboard/").context
        self.assertEqual((ctx["due_today"], ctx["due_tomorrow"]), (1 if end_of_today > timezone.now() else 0, 1))

    def test_most_borrowed_says_borrowings_and_units(self):
        user, item = make_user(1), Item.objects.create(name="Projector", category="av", total_qty=9)
        borrow(user, item, timezone.now() - DAY, timezone.now() + DAY, qty=3)
        borrow(user, item, timezone.now() - DAY, timezone.now() + DAY, qty=2)
        page = self.client.get("/admin-dashboard/")
        self.assertContains(page, "2<small> · 5</small>", count=3)    # most borrowed, purpose and category
        self.assertContains(page, "Borrowings · Units", count=3)      # said once above each list instead of in every row


class AnalyticsPeriodTests(TestCase):
    def test_preset_periods(self):
        now = timezone.make_aware(datetime(2026, 11, 26, 10))  # a Thursday
        get = lambda key: analytics.date_range({"range": key}, now)
        self.assertEqual((get("today")["first"].isoformat(), get("today")["last"].isoformat()), ("2026-11-26", "2026-11-26"))
        self.assertEqual(get("week")["first"].isoformat(), "2026-11-23")
        self.assertEqual(get("month")["first"].isoformat(), "2026-11-01")
        self.assertEqual(get("year")["first"].isoformat(), "2026-01-01")
        self.assertEqual(get("nonsense")["key"], "year")

    def test_custom_range_includes_both_days_in_local_time(self):
        p = analytics.date_range({"range": "custom", "start": "2026-11-10", "end": "2026-11-12"})
        self.assertEqual(timezone.localtime(p["start"]).isoformat(), "2026-11-10T00:00:00+08:00")
        self.assertEqual(timezone.localtime(p["end"]).isoformat(), "2026-11-13T00:00:00+08:00")  # exclusive
        swapped = analytics.date_range({"range": "custom", "start": "2026-11-12", "end": "2026-11-10"})
        self.assertEqual((swapped["first"], swapped["last"]), (p["first"], p["last"]))
        self.assertEqual(analytics.date_range({"range": "custom", "start": "bad"})["key"], "year")

    def test_purpose_and_category_counts_respect_the_period_without_double_counting(self):
        from core.models import Category, Reason
        user = make_user(1)
        book = Item.objects.create(name="Book", category="books", total_qty=9)
        ball = Item.objects.create(name="Ball", category="sports", total_qty=9)
        local = lambda d, h, m=0: timezone.make_aware(datetime(2026, 11, d, h, m))
        borrow(user, book, local(10, 0, 0), local(11, 9), qty=2)    # first minute of the first day: in
        borrow(user, ball, local(12, 23, 59), local(13, 9), qty=3)  # last minute of the last day: in
        b = borrow(user, ball, local(13, 0, 0), local(14, 9))        # next day: out
        BorrowRequest.objects.filter(pk=b.request_id).update(reason="org_event")
        p = analytics.date_range({"range": "custom", "start": "2026-11-10", "end": "2026-11-12"})
        purposes = {r["name"]: (r["times"], r["units"]) for r in analytics.borrowings_by("request__reason", Reason.choices, p["start"], p["end"])}
        cats = {r["name"]: (r["times"], r["units"]) for r in analytics.borrowings_by("item__category", Category.choices, p["start"], p["end"])}
        self.assertEqual(purposes["Class Activity"], (2, 5))
        self.assertEqual(purposes["Organization Event"], (0, 0))
        self.assertEqual((cats["Books and Learning Materials"], cats["Sports Equipment"]), ((1, 2), (1, 3)))


class UserSideAvailabilityTests(TestCase):
    """User testing bug: 3 rackets approved for Jan 1-4 made the item show 'Notify me' on every date."""

    def setUp(self):
        admin = User.objects.create_user("boss@reuse.com", "Strong@123", first_name="B", last_name="S",
                                         is_staff=True, mobile="+639170000099")
        self.a, self.b = make_user(1), make_user(2)
        self.item = Item.objects.create(name="Badminton Racket", category="sports", total_qty=3)
        local = lambda d, h: timezone.make_aware(datetime(2027, 1, d, h))
        approve_request(pending(self.a, self.item, local(1, 7), local(4, 7), qty=3).pk, admin)
        self.client = Client()
        self.client.force_login(self.b)

    def ask(self, start, end, qty=1):
        (bd, bt), (rd, rt) = (s.split("T") for s in (start, end))
        return create_request(self.b, {"item_id": self.item.pk, "quantity": qty, "reason": "class_activity",
                                       "borrow_date": bd, "borrow_time": bt, "return_date": rd, "return_time": rt})

    def test_future_reservation_keeps_item_requestable(self):
        item = self.client.get("/api/items/").json()["items"][0]
        self.assertEqual((item["is_available"], item["available_qty"], item["lendable_qty"]), (True, 3, 3))
        self.assertEqual(len(self.client.get("/api/items/?available=1").json()["items"]), 1)

    def test_bookings_list_times_and_quantity_only(self):
        data = self.client.get(f"/api/items/{self.item.pk}/bookings/").json()
        self.assertEqual(data["lendable"], 3)
        self.assertEqual([(b["start"][:16], b["end"][:16], b["quantity"]) for b in data["bookings"]],
                         [("2027-01-01T07:00", "2027-01-04T07:00", 3)])
        self.assertNotIn(self.a.email, str(data))

    def test_user_b_refused_inside_allowed_outside(self):
        with self.assertRaisesMessage(ServiceError, "No units of Badminton Racket are free"):
            self.ask("2027-01-02T09:00", "2027-01-02T15:00")
        self.ask("2026-12-31T09:00", "2026-12-31T15:00")
        self.ask("2027-01-04T07:00", "2027-01-04T15:00")  # the moment A's booking ends

    def test_all_in_repair_shows_notify(self):
        Item.objects.filter(pk=self.item.pk).update(repair_qty=3)
        self.assertFalse(self.client.get("/api/items/").json()["items"][0]["is_available"])
