"""Staff dashboard behavior: numbers, lists, forms and the rules behind staff actions."""
from datetime import timedelta

from django.test import TestCase
from django.utils import timezone

from core.logic import alerts
from core.logic.borrowing import approve_request, confirm_pickup
from core.models import Borrowing, BorrowingStatus, BorrowRequest, Category, Item, User

STAFF_PAGES = ["/admin-dashboard/", "/admin-dashboard/analytics/", "/admin-dashboard/items/",
               "/admin-dashboard/requests/", "/admin-dashboard/borrowings/", "/admin-dashboard/returns/",
               "/admin-dashboard/users/", "/admin-dashboard/users/new/", "/admin-dashboard/notifications/"]


def make_request(user, item, *, status="pending", created_ago=None, by=None):
    now = timezone.now()
    req = BorrowRequest.objects.create(
        request_id=f"R{BorrowRequest.objects.count() + 1:05d}", user=user, item=item, quantity=1,
        borrow_at=now + timedelta(days=1), return_at=now + timedelta(days=2), reason="class_activity")
    if created_ago:
        BorrowRequest.objects.filter(pk=req.pk).update(created_at=now - created_ago)
    if status in ("approved", "picked_up"):
        approve_request(req.pk, by)
    if status == "picked_up":
        confirm_pickup(req.pk, by)
    req.refresh_from_db()
    return req


def make_borrowing(user, item, *, due_in, returned=False):
    """A borrowing without going through the stock rules; enough for list and alert tests."""
    req = make_request(user, item)
    BorrowRequest.objects.filter(pk=req.pk).update(status="fulfilled")
    now = timezone.now()
    n = Borrowing.objects.count() + 1
    return Borrowing.objects.create(
        borrowing_id=f"B{n:05d}", request=req, user=user, item=item, quantity=1,
        picked_up_at=now - timedelta(days=2), due_at=now + due_in,
        status=BorrowingStatus.RETURNED if returned else BorrowingStatus.ACTIVE,
        returned_at=now if returned else None, return_id=f"RT{n:05d}" if returned else None)


def messages_of(response):
    return [str(m) for m in response.context["messages"]]


class StaffCase(TestCase):
    def setUp(self):
        self.boss = User.objects.create_superuser("boss@g.batstate-u.edu.ph", "Boss@12345", first_name="Ana", last_name="Boss")
        self.juan = User.objects.create_user("juan@g.batstate-u.edu.ph", "Juan@12345", first_name="Juan", last_name="Cruz",
                                             mobile="+639172222222", user_type="student", is_email_verified=True)
        self.item = Item.objects.create(name="Projector", category=Category.AV, total_qty=3)
        self.client.force_login(self.boss)


class SidebarNumberTests(StaffCase):
    def test_sidebar_numbers_show_on_every_staff_page(self):
        make_request(self.juan, self.item)
        for url in STAFF_PAGES + [f"/admin-dashboard/users/{self.juan.pk}/"]:
            with self.subTest(url=url):
                self.assertContains(self.client.get(url), '<span class="txt">Borrow Requests</span><span class="navbadge">1</span>')

    def test_notifications_number_counts_new_requests_and_overdue_returns_and_clears_on_visit(self):
        now = timezone.now()
        self.boss.alerts_seen_at = now - timedelta(hours=1)
        self.boss.save()
        old_req = make_request(self.juan, self.item, created_ago=timedelta(hours=2))
        new_req = make_request(self.juan, self.item)
        new_late = make_borrowing(self.juan, self.item, due_in=-timedelta(minutes=30))
        old_late = make_borrowing(self.juan, self.item, due_in=-timedelta(hours=2))
        make_borrowing(self.juan, self.item, due_in=-timedelta(minutes=30), returned=True)
        now = timezone.now()
        self.assertEqual(alerts.count_new(self.boss, now), 2)
        self.assertEqual({(r["kind"], r["obj"].pk, r["new"]) for r in alerts.rows(self.boss, now)}, {
            ("request", new_req.pk, True), ("request", old_req.pk, False),
            ("overdue", new_late.pk, True), ("overdue", old_late.pk, False)})
        self.assertContains(self.client.get("/admin-dashboard/"), '<span class="txt">Notifications</span><span class="navbadge">2</span>')

        page = self.client.get("/admin-dashboard/notifications/")
        self.assertEqual(len(page.context["alerts"]), 4)
        self.assertNotContains(page, '<span class="txt">Notifications</span><span class="navbadge">')
        self.assertNotContains(self.client.get("/admin-dashboard/"), '<span class="txt">Notifications</span><span class="navbadge">')

    def test_an_admin_who_never_looked_sees_everything_open(self):
        make_request(self.juan, self.item, created_ago=timedelta(days=3))
        make_borrowing(self.juan, self.item, due_in=-timedelta(days=1))
        self.assertEqual(alerts.count_new(self.boss, timezone.now()), 2)

    def test_each_admin_has_their_own_notifications_number(self):
        ally = User.objects.create_superuser("ally@g.batstate-u.edu.ph", "Ally@12345", first_name="Al", last_name="Lee")
        make_request(self.juan, self.item)
        self.client.get("/admin-dashboard/notifications/")
        self.boss.refresh_from_db()
        self.assertEqual(alerts.count_new(self.boss, timezone.now()), 0)
        self.assertEqual(alerts.count_new(ally, timezone.now()), 1)

    def test_django_admin_links_are_gone_but_the_site_still_opens(self):
        page = self.client.get("/admin-dashboard/")
        self.assertNotContains(page, 'href="/admin/"')
        self.assertContains(page, 'href="/admin/password_change/"')
        self.assertEqual(self.client.get("/admin/").status_code, 200)
