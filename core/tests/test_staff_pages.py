"""Staff dashboard behavior: numbers, lists, forms and the rules behind staff actions."""
import re
from datetime import timedelta
from unittest.mock import patch

from django.core import mail, signing
from django.test import TestCase
from django.utils import timezone

from core.logic import alerts
from core.logic.accounts import VERIFY_SALT, make_verify_token, read_verify_token
from core.logic.borrowing import approve_request, confirm_pickup, confirm_return
from core.models import (
    AuditLog, Borrowing, BorrowingStatus, BorrowRequest, Category, Delivery, Item, ItemSubscription, Notification, NotificationType, User,
)

STAFF_PAGES = ["/admin-dashboard/", "/admin-dashboard/items/",
               "/admin-dashboard/requests/", "/admin-dashboard/borrowings/", "/admin-dashboard/returns/",
               "/admin-dashboard/users/", "/admin-dashboard/users/new/", "/admin-dashboard/notifications/",
               "/admin-dashboard/audit-logs/", "/admin-dashboard/sent-messages/"]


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


class ListTests(StaffCase):
    def test_actions_return_to_the_same_search_filter_and_page(self):
        req = make_request(self.juan, self.item)
        page = self.client.get("/admin-dashboard/requests/?q=Projector")
        self.assertContains(page, f'action="/admin-dashboard/requests/{req.pk}/approve/?q=Projector"')
        res = self.client.post(f"/admin-dashboard/requests/{req.pk}/approve/?q=Projector&status=pending&page=1")
        self.assertRedirects(res, "/admin-dashboard/requests/?q=Projector&status=pending&page=1", fetch_redirect_response=False)
        b = make_borrowing(self.juan, self.item, due_in=timedelta(days=1))
        res = self.client.post(f"/admin-dashboard/borrowings/{b.pk}/return/?q=Juan", {"condition": "good"})
        self.assertRedirects(res, "/admin-dashboard/borrowings/?q=Juan", fetch_redirect_response=False)
        res = self.client.post(f"/admin-dashboard/users/{self.juan.pk}/toggle/?q=cruz&type=student")
        self.assertRedirects(res, "/admin-dashboard/users/?q=cruz&type=student", fetch_redirect_response=False)
        res = self.client.post(f"/admin-dashboard/items/{self.item.pk}/toggle/?q=Proj&status=active")
        self.assertRedirects(res, "/admin-dashboard/items/?q=Proj&status=active", fetch_redirect_response=False)

    def test_long_lists_come_in_pages_of_25_that_keep_the_filter(self):
        Item.objects.bulk_create([Item(name=f"Chair {n:02d}", category=Category.TOOLS, total_qty=1) for n in range(30)])
        first = self.client.get("/admin-dashboard/items/?q=Chair")
        self.assertEqual(len(first.context["items"]), 25)
        self.assertRegex(first.content.decode(), r'href="\?q=Chair&(amp;)?page=2"')
        self.assertEqual(len(self.client.get("/admin-dashboard/items/?q=Chair&page=2").context["items"]), 5)

    def test_page_numbers_past_the_end_or_not_numbers_still_show_a_page(self):
        make_request(self.juan, self.item)
        for page in ("99", "abc", "-1"):
            with self.subTest(page=page):
                self.assertEqual(self.client.get(f"/admin-dashboard/requests/?status=pending&page={page}").status_code, 200)


class RequestActionTests(StaffCase):
    def test_request_actions_say_what_happened(self):
        first, second = make_request(self.juan, self.item), make_request(self.juan, self.item)
        held = make_request(self.juan, self.item, status="approved", by=self.boss)
        res = self.client.post(f"/admin-dashboard/requests/{first.pk}/approve/", follow=True)
        self.assertIn(f"{first.request_id} approved. 1 × Projector is reserved for Juan Cruz.", messages_of(res))
        res = self.client.post(f"/admin-dashboard/requests/{first.pk}/pickup/", follow=True)
        started = Borrowing.objects.get(request=first).borrowing_id
        self.assertIn(f"{first.request_id} picked up. Borrowing {started} started.", messages_of(res))
        res = self.client.post(f"/admin-dashboard/requests/{second.pk}/reject/", {"rejection_reason": "Broken"}, follow=True)
        self.assertIn(f"{second.request_id} rejected.", messages_of(res))
        res = self.client.post(f"/admin-dashboard/requests/{held.pk}/cancel/", follow=True)
        self.assertIn(f"{held.request_id} reservation canceled.", messages_of(res))

    def test_cancel_reservation_asks_first(self):
        held = make_request(self.juan, self.item, status="approved", by=self.boss)
        self.assertContains(self.client.get("/admin-dashboard/requests/"),
                            f"return confirm('Cancel the reservation {held.request_id} for Juan Cruz? The units go back into stock.')")


class BorrowingPagesTests(StaffCase):
    def test_each_borrowing_page_has_one_job(self):
        out = make_borrowing(self.juan, self.item, due_in=timedelta(days=1))
        back = make_borrowing(self.juan, self.item, due_in=-timedelta(days=1), returned=True)
        active = self.client.get("/admin-dashboard/borrowings/").content.decode()
        records = self.client.get("/admin-dashboard/returns/").content.decode()
        self.assertIn(out.borrowing_id, active)
        self.assertNotIn(back.borrowing_id, active)
        self.assertIn(back.borrowing_id, records)
        self.assertNotIn(out.borrowing_id, records)

    def test_search_on_active_borrowings_never_shows_returned_records(self):
        back = make_borrowing(self.juan, self.item, due_in=-timedelta(days=1), returned=True)
        for q in ("Juan", "Projector", back.borrowing_id):
            with self.subTest(q=q):
                self.assertEqual(list(self.client.get(f"/admin-dashboard/borrowings/?q={q}").context["borrowings"]), [])

    def test_return_does_not_change_the_item_condition(self):
        Item.objects.filter(pk=self.item.pk).update(condition="fair")
        for choice, to_repair in (("poor", 1), ("good", 0)):
            b = make_request(self.juan, self.item, status="picked_up", by=self.boss).borrowing
            before = Item.objects.get(pk=self.item.pk).repair_qty
            self.client.post(f"/admin-dashboard/borrowings/{b.pk}/return/", {"condition": choice})
            item = Item.objects.get(pk=self.item.pk)
            self.assertEqual((item.condition, item.repair_qty - before), ("fair", to_repair))
            self.assertEqual(AuditLog.objects.filter(action="return_confirmed").first().details["condition"], choice)

    def test_confirm_return_asks_first(self):
        make_borrowing(self.juan, self.item, due_in=timedelta(days=1))
        self.assertContains(self.client.get("/admin-dashboard/borrowings/"),
                            "return confirm('Confirm the return of 1 × Projector from Juan Cruz?')")


class ArchiveTests(StaffCase):
    def test_archiving_closes_open_requests_and_tells_each_borrower(self):
        pending = make_request(self.juan, self.item)
        own = make_request(self.boss, self.item)
        held = make_request(self.juan, self.item, status="approved", by=self.boss)
        out = make_request(self.juan, self.item, status="picked_up", by=self.boss).borrowing
        res = self.client.post(f"/admin-dashboard/items/{self.item.pk}/toggle/", follow=True)
        self.assertIn("Projector archived. 2 pending request(s) declined and 1 reservation(s) canceled. "
                      "The borrowers were notified.", messages_of(res))
        for req in (pending, own, held):
            req.refresh_from_db()
        self.assertEqual((pending.status, pending.rejection_reason, own.status, held.status),
                         ("rejected", "This item is no longer offered", "rejected", "canceled"))
        self.assertEqual(Notification.objects.get(request=pending).message,
                         "Your request for Projector has been declined. Reason: This item is no longer offered.")
        self.assertEqual(Notification.objects.get(request=held, type=NotificationType.RESERVATION_CANCELED).message,
                         "Your reservation for Projector has been canceled because the item is no longer offered.")
        item = Item.objects.get(pk=self.item.pk)
        self.assertEqual((item.is_active, item.reserved_qty, item.borrowed_qty), (False, 0, 1))
        self.assertEqual(confirm_return(out.pk, self.boss).status, "returned")  # units on loan still come back

    def test_archiving_does_not_tell_subscribers_the_item_is_available(self):
        Item.objects.filter(pk=self.item.pk).update(total_qty=1)
        make_request(self.juan, self.item, status="approved", by=self.boss)
        ItemSubscription.objects.create(user=self.boss, item=self.item)
        self.client.post(f"/admin-dashboard/items/{self.item.pk}/toggle/")
        self.assertFalse(Notification.objects.filter(type=NotificationType.ITEM_AVAILABLE).exists())

    def test_archive_asks_first_only_when_requests_are_open(self):
        Item.objects.create(name="Speaker", category=Category.AV, total_qty=1)
        make_request(self.juan, self.item)
        html = self.client.get("/admin-dashboard/items/").content.decode()
        self.assertIn("return confirm('Archiving Projector will cancel 1 open request and notify the borrowers. Continue?')", html)
        self.assertEqual(html.count("will cancel"), 1)

    def test_archive_confirmation_survives_quotes_in_the_item_name(self):
        Item.objects.filter(pk=self.item.pk).update(name='Teacher\'s "Big" Projector')
        make_request(self.juan, self.item)
        self.assertContains(self.client.get("/admin-dashboard/items/"),
                            "Archiving Teacher\\u0027s \\u0022Big\\u0022 Projector will cancel 1 open request")


class ItemFormTests(StaffCase):
    def form(self, **changes):
        return {"item_id": self.item.pk, "name": "Projector", "category": "av", "condition": "good",
                "total_qty": "3", "repair_qty": "0", "image_url": "", "description": "", **changes}

    def test_failed_item_save_keeps_what_was_typed_and_stays_in_edit_mode(self):
        res = self.client.post(f"/admin-dashboard/items/save/?edit={self.item.pk}&q=Proj&status=active",
                               self.form(name="Projector HD", total_qty="0"))
        self.assertEqual(res.status_code, 200)
        self.assertIn("Total quantity must be at least 1.", messages_of(res))
        self.assertContains(res, 'value="Projector HD"')
        self.assertContains(res, "Editing Projector")
        self.assertEqual(Item.objects.get(pk=self.item.pk).name, "Projector")

    def test_item_errors_are_plain_english(self):
        cases = {"total_qty": ("", "Total quantity must be a whole number."),
                 "repair_qty": ("abc", "Units under repair must be a whole number."),
                 "image_url": ("not a url", "Enter a valid URL.")}
        for field, (value, expected) in cases.items():
            with self.subTest(field=field):
                shown = messages_of(self.client.post("/admin-dashboard/items/save/", self.form(**{field: value})))
                self.assertEqual(shown, [expected])

    def test_successful_edit_returns_to_the_filtered_list(self):
        res = self.client.post(f"/admin-dashboard/items/save/?edit={self.item.pk}&q=Proj&status=active", self.form(name="Projector HD"))
        self.assertRedirects(res, "/admin-dashboard/items/?q=Proj&status=active", fetch_redirect_response=False)


class UserPageTests(StaffCase):
    def test_user_search_matches_email(self):
        self.assertEqual(len(self.client.get("/admin-dashboard/users/?q=juan@g.batstate").context["users"]), 1)

    def test_failed_user_save_keeps_what_was_typed(self):
        res = self.client.post(f"/admin-dashboard/users/{self.juan.pk}/", {
            "first_name": "J4n", "last_name": "Cruz", "email": self.juan.email, "mobile": self.juan.mobile, "user_type": "student"})
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, 'value="J4n"')
        self.assertEqual(User.objects.get(pk=self.juan.pk).first_name, "Juan")

    def test_user_page_can_deactivate_and_comes_back_to_it(self):
        page = self.client.get(f"/admin-dashboard/users/{self.juan.pk}/")
        self.assertContains(page, "return confirm('Deactivate Juan Cruz? Their pending requests will be canceled and reservations released.')")
        res = self.client.post(f"/admin-dashboard/users/{self.juan.pk}/toggle/", {"return_to": "detail"})
        self.assertRedirects(res, f"/admin-dashboard/users/{self.juan.pk}/", fetch_redirect_response=False)
        self.assertFalse(User.objects.get(pk=self.juan.pk).is_active)

    def test_deactivate_on_the_list_asks_first(self):
        self.assertContains(self.client.get("/admin-dashboard/users/"), "return confirm('Deactivate Juan Cruz?")


class EmailChangeTests(StaffCase):
    def save(self, email):
        return self.client.post(f"/admin-dashboard/users/{self.juan.pk}/", {
            "first_name": "Juan", "last_name": "Cruz", "email": email, "mobile": self.juan.mobile, "user_type": "student"}, follow=True)

    def test_changing_a_users_email_needs_confirming_and_tells_the_old_address(self):
        res = self.save("juan.cruz@g.batstate-u.edu.ph")
        juan = User.objects.get(pk=self.juan.pk)
        self.assertEqual((juan.email, juan.is_email_verified), ("juan.cruz@g.batstate-u.edu.ph", False))
        self.assertTrue(any("A link was sent there" in m for m in messages_of(res)))
        to_new, to_old = mail.outbox
        self.assertEqual((to_new.to, to_new.subject), (["juan.cruz@g.batstate-u.edu.ph"], "Confirm your new REUSE email"))
        self.assertEqual(to_old.to, ["juan@g.batstate-u.edu.ph"])
        self.assertIn("juan.cruz@g.batstate-u.edu.ph", to_old.body)
        link = re.search(r"/verify-email/[^/]+/", to_new.body).group(0)
        self.client.get(link)
        self.assertTrue(User.objects.get(pk=self.juan.pk).is_email_verified)

    def test_an_older_link_cannot_verify_a_newer_email(self):
        old_link = make_verify_token(self.juan)
        self.save("juan.cruz@g.batstate-u.edu.ph")
        self.assertIsNone(read_verify_token(old_link))

    def test_links_issued_before_this_change_still_work(self):
        legacy = signing.dumps({"uid": self.juan.pk}, salt=VERIFY_SALT)
        self.assertEqual(read_verify_token(legacy), self.juan)

    def test_saving_without_changing_the_email_sends_nothing(self):
        self.save(self.juan.email)
        self.assertEqual((len(mail.outbox), User.objects.get(pk=self.juan.pk).is_email_verified), (0, True))

    def test_email_failure_still_saves_and_warns(self):
        with patch("core.logic.accounts.send_mail", side_effect=OSError("down")):
            res = self.save("juan.cruz@g.batstate-u.edu.ph")
        self.assertEqual(User.objects.get(pk=self.juan.pk).email, "juan.cruz@g.batstate-u.edu.ph")
        self.assertIn("Juan Cruz saved, but an email failed. Ask them to try signing in and choose Resend verification link.", messages_of(res))

    def test_changing_email_to_one_already_registered_changes_nothing(self):
        User.objects.create_user("taken@g.batstate-u.edu.ph", "Taken@12345", first_name="T", last_name="K", mobile="+639173333333")
        res = self.client.post(f"/admin-dashboard/users/{self.juan.pk}/", {
            "first_name": "Juan", "last_name": "Cruz", "email": "taken@g.batstate-u.edu.ph", "mobile": self.juan.mobile, "user_type": "student"})
        self.assertIn("This email is already registered.", messages_of(res))
        self.assertContains(res, 'value="taken@g.batstate-u.edu.ph"')
        juan = User.objects.get(pk=self.juan.pk)
        self.assertEqual((juan.email, juan.is_email_verified, len(mail.outbox)), ("juan@g.batstate-u.edu.ph", True, 0))


class ReviewFixTests(StaffCase):
    def test_links_on_a_failed_save_page_keep_the_filter(self):
        # A failed save re-renders at /items/save/, so its relative links and the filter form arrive here as GETs.
        res = self.client.get(f"/admin-dashboard/items/save/?edit={self.item.pk}&q=Proj")
        self.assertRedirects(res, f"/admin-dashboard/items/?edit={self.item.pk}&q=Proj", fetch_redirect_response=False)

    def test_an_email_that_differs_only_in_capitals_is_not_a_change(self):
        User.objects.filter(pk=self.juan.pk).update(email="Juan@g.batstate-u.edu.ph")
        self.client.post(f"/admin-dashboard/users/{self.juan.pk}/", {
            "first_name": "Juan", "last_name": "Cruz", "email": "juan@g.batstate-u.edu.ph", "mobile": "+639179999999", "user_type": "student"})
        juan = User.objects.get(pk=self.juan.pk)
        self.assertEqual((juan.mobile, juan.is_email_verified, len(mail.outbox)), ("+639179999999", True, 0))

    def test_reactivating_tells_subscribers_the_item_is_back(self):
        Item.objects.filter(pk=self.item.pk).update(total_qty=1)
        make_request(self.juan, self.item, status="approved", by=self.boss)
        ItemSubscription.objects.create(user=self.boss, item=self.item)
        self.client.post(f"/admin-dashboard/items/{self.item.pk}/toggle/")  # archive: releases the unit quietly
        self.client.post(f"/admin-dashboard/items/{self.item.pk}/toggle/")  # activate: now it is available
        self.assertEqual(Notification.objects.filter(user=self.boss, type=NotificationType.ITEM_AVAILABLE).count(), 1)

    def test_archiving_twice_changes_nothing_the_second_time(self):
        from core.logic.borrowing import archive_item
        make_request(self.juan, self.item)
        self.assertEqual(archive_item(self.item.pk, self.boss), (1, 0))
        self.assertEqual(archive_item(self.item.pk, self.boss), (0, 0))
        self.assertEqual(AuditLog.objects.filter(action="item_archived").count(), 1)


class AuditLogsPageTests(StaffCase):
    URL = "/admin-dashboard/audit-logs/"

    def test_lists_actions_newest_first_in_plain_words(self):
        AuditLog.objects.create(actor=self.boss, action="request_approved", target_type="BorrowRequest",
                                target_id="R00001", details={"approval_id": "A00001"})
        AuditLog.objects.create(actor=None, action="request_expired", target_type="BorrowRequest", target_id="R00002")
        page = self.client.get(self.URL)
        self.assertContains(page, "Request approved")
        self.assertContains(page, "approval_id: A00001")
        self.assertContains(page, "<td>System</td>")  # the sidebar already says "System Administrator"
        html = page.content.decode()
        self.assertLess(html.index("R00002"), html.index("R00001"))

    def test_search_and_area_filter(self):
        AuditLog.objects.create(actor=self.boss, action="item_created", target_type="Item", target_id="7")
        AuditLog.objects.create(actor=self.juan, action="request_created", target_type="BorrowRequest", target_id="R00009")
        self.assertNotContains(self.client.get(self.URL + "?q=R00009"), "Item created")
        self.assertContains(self.client.get(self.URL + "?q=juan"), "R00009")
        self.assertContains(self.client.get(self.URL + "?q=Cruz"), "R00009")
        page = self.client.get(self.URL + "?area=Item")
        self.assertContains(page, "Item created")
        self.assertNotContains(page, "R00009")

    def test_odd_input_still_shows_a_page(self):
        AuditLog.objects.create(actor=None, action="item_archived", target_type="Item", target_id="3", details={})
        self.assertEqual(self.client.get(self.URL + "?page=abc").status_code, 200)
        self.assertContains(self.client.get(self.URL + "?area=nonsense"), "Item archived")

    def test_empty_list_says_so(self):
        self.assertContains(self.client.get(self.URL), "No audit log entries found.")

    def test_staff_only_and_linked_in_the_sidebar(self):
        page = self.client.get("/admin-dashboard/")
        self.assertContains(page, "RECORDS")
        self.assertContains(page, 'href="/admin-dashboard/audit-logs/"')
        self.client.force_login(self.juan)
        self.assertEqual(self.client.get(self.URL).status_code, 302)


class SentMessagesPageTests(StaffCase):
    URL = "/admin-dashboard/sent-messages/"

    def note(self, email_status, error=""):
        n = Notification.objects.create(user=self.juan, type=NotificationType.REQUEST_APPROVED,
                                        message="Your request <b>x</b> was approved.")
        Delivery.objects.create(notification=n, channel="web", status="sent")
        Delivery.objects.create(notification=n, channel="email", status=email_status, error=error)
        return n

    def test_shows_each_channel_and_escapes_the_message(self):
        self.note("failed", "SMTP down")
        page = self.client.get(self.URL)
        self.assertContains(page, "juan@g.batstate-u.edu.ph")
        self.assertContains(page, 'title="SMTP down"')
        self.assertContains(page, ">Failed</span>")  # the "Failed only" filter label also says Failed
        self.assertContains(page, "&lt;b&gt;x&lt;/b&gt;")
        self.assertNotContains(page, "<b>x</b>")

    def test_failed_only_type_filter_and_search(self):
        self.note("sent")
        self.note("failed")
        Notification.objects.create(user=self.boss, type=NotificationType.OVERDUE, message="Overdue thing")
        self.assertEqual(self.client.get(self.URL + "?failed=1").context["notes"].paginator.count, 1)
        page = self.client.get(self.URL + "?type=overdue")
        self.assertEqual(page.context["notes"].paginator.count, 1)
        self.assertContains(page, "Overdue thing")
        page = self.client.get(self.URL + "?q=boss")
        self.assertContains(page, "Overdue thing")
        self.assertNotContains(page, "juan@g.batstate-u.edu.ph")

    def test_long_message_and_failure_reason_are_readable_without_hovering(self):
        reason = "Needed for the department intramurals; " * 8  # rejection reasons run up to 300 characters
        n = self.note("failed", "SMTP down")
        Notification.objects.filter(pk=n.pk).update(message=f"Your request was declined. Reason: {reason}")
        page = self.client.get(self.URL)
        self.assertContains(page, reason.strip())
        self.assertContains(page, "<small>SMTP down</small>")

    def test_message_without_delivery_rows_shows_dashes(self):
        Notification.objects.create(user=self.juan, type=NotificationType.DUE_SOON, message="Old reminder")
        page = self.client.get(self.URL)
        self.assertContains(page, "Old reminder")
        self.assertContains(page, "<td>–</td>", count=3)

    def test_staff_only_and_linked_in_the_sidebar(self):
        self.assertContains(self.client.get("/admin-dashboard/"), 'href="/admin-dashboard/sent-messages/"')
        self.client.force_login(self.juan)
        self.assertEqual(self.client.get(self.URL).status_code, 302)
