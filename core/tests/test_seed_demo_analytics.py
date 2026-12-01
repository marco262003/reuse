"""seed_demo_analytics fills every panel of the admin Analytics tab with demo history.

Run with:  python manage.py test core.tests.test_seed_demo_analytics
"""
from datetime import timedelta

from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone

from core.logic import analytics
from core.models import (
    Borrowing, BorrowRequest, Delivery, Item, Notification, User, next_public_id,
)
from core.tests.test_analytics import borrow, make_user


def seed(*args):
    call_command("seed_demo_analytics", *args, verbosity=0)


class SeedDemoAnalyticsTests(TestCase):
    def test_forecast_panel_fills(self):
        seed()
        trend = analytics.demand_trend(timezone.now())
        self.assertTrue(trend["has_forecast"])
        self.assertEqual(trend["weeks"], 12)

    def test_projector_is_flagged_short(self):
        seed()
        rows = [o for o in analytics.stock_outlook(timezone.now()) if o["item"].name == "Projector"]
        self.assertEqual(rows[0]["level"], "short")

    def test_top_items_led_by_projector(self):
        seed()
        top = analytics.top_items(timezone.now() - timedelta(days=90), timezone.now())
        self.assertGreaterEqual(len(top), 5)
        self.assertEqual(top[0]["name"], "Projector")

    def test_every_return_bucket_has_data(self):
        seed()
        hist = analytics.return_histogram(timezone.now() - timedelta(days=180), timezone.now())
        self.assertTrue(all(b["count"] > 0 for b in hist["buckets"]))
        self.assertGreaterEqual(hist["still_overdue"], 2)

    def test_risk_panel_has_a_high_risk_borrower(self):
        seed()
        levels = [r["level"] for r in analytics.overdue_risk(now=timezone.now())]
        self.assertIn("high", levels)

    def test_active_loans_raise_borrowed_qty(self):
        seed()
        for item in Item.objects.all():
            active = sum(b.quantity for b in Borrowing.objects.filter(item=item, status="active"))
            self.assertEqual(item.borrowed_qty, active, item.name)

    def test_second_run_adds_nothing(self):
        seed()
        counts = (BorrowRequest.objects.count(), Borrowing.objects.count(), User.objects.count())
        seed()
        self.assertEqual(counts, (BorrowRequest.objects.count(), Borrowing.objects.count(), User.objects.count()))

    def test_reset_keeps_real_rows(self):
        seed()
        demo_requests = BorrowRequest.objects.count()
        now = timezone.now()
        real = borrow(make_user(99), Item.objects.get(name="Projector"), now - timedelta(days=3), now + timedelta(days=1))
        seed("--reset")
        self.assertTrue(Borrowing.objects.filter(pk=real.pk).exists())
        self.assertEqual(BorrowRequest.objects.count(), demo_requests + 1)

    def test_creates_no_notifications(self):
        seed()
        self.assertEqual(Notification.objects.count(), 0)
        self.assertEqual(Delivery.objects.count(), 0)
