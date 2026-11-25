# Admin Dashboard Fixes Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the custom staff dashboard (`/admin-dashboard/`) stop "bugging": correct sidebar numbers everywhere, an attention-based Notifications page, forms and lists that keep what staff typed and filtered, confirmations on hard-to-undo actions, and correct data when items are archived, returned or users' emails change.

**Architecture:** Server-rendered Django pages in `core/pages/staff.py` over rules in `core/logic/`. One new rules module (`core/logic/alerts.py`), one new column (`User.alerts_seen_at`), two small view helpers (`_back`, `_page`), one pager partial, one new template (`admin/returns.html`). Everything else edits existing views, templates and rules.

**Tech Stack:** Python 3.14, Django 5.2.19 (has the built-in `{% querystring %}` tag), PostgreSQL (tests create `test_reuse`), plain JS `confirm()` inline as already used on the user page.

**Spec:** `docs/superpowers/specs/2026-11-26-admin-dashboard-fixes-design.md`

## Global Constraints

- Work on branch `admin-dashboard-fixes` (already created from `restructure-folders`; the spec is its first commit).
- Rules live in `core/logic/`, staff views in `core/pages/staff.py`, templates in `templates/admin/`. No new dependencies.
- Exactly one migration: `core/migrations/0008_user_alerts_seen_at.py`.
- `.env` holds live EmailJS, TextBee and S3 keys. Run every test from Git Bash with them blanked. In this plan **`$T`** means:
  `env TEXTBEE_API_KEY= EMAILJS_SERVICE_ID= AWS_ACCESS_KEY_ID= AWS_SECRET_ACCESS_KEY= ID_BUCKET= .venv/Scripts/python.exe manage.py test --noinput`
- All 228 existing Python tests and 13 JS tests (`node --test jstests/`) keep passing.
- New tests go in `core/tests/test_staff_pages.py` (created in Task 1).
- Confirmation texts use `|escapejs` on every name inserted into them.
- Every commit message ends with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

- Two admins: each has their own Notifications number; one opening the page must not clear the other's. (Task 1, `test_each_admin_has_their_own_notifications_number`)
- A page number past the end, negative or not a number (common right after acting on the last row of a page) shows a page, never an error. (Task 2, `test_page_numbers_past_the_end_or_not_numbers_still_show_a_page`)
- Names with apostrophes or quotes ("Teacher's "Big" Projector") must not break the confirmation dialog. (Task 5, `test_archive_confirmation_survives_quotes_in_the_item_name`)
- A search on Active Borrowings that matches a returned record's borrower must not bring the returned record back. Today's search ORs three querysets and two of them skip the status filter. (Task 4, `test_search_on_active_borrowings_never_shows_returned_records`)
- Changing a user's email to one another account already uses is refused with the existing message, keeps what was typed, sends nothing, and leaves the account verified. (Task 8, `test_changing_email_to_one_already_registered_changes_nothing`)

---

### Task 1: Sidebar numbers on every page, attention-based Notifications, Django Admin links hidden

**Files:**
- Modify: `core/models/accounts.py` (User: add field)
- Create: `core/migrations/0008_user_alerts_seen_at.py` (generated)
- Create: `core/logic/alerts.py`
- Modify: `core/pages/staff.py:24-73` (`_ctx`, `_badge_counts`, `dashboard`, `analytics_page`) and `:343-345` (`notifications`)
- Modify: `templates/admin/base_admin.html:38,54` (delete the two "Django Admin" links)
- Rewrite: `templates/admin/notifications.html`
- Create: `core/tests/test_staff_pages.py`

**Interfaces:**
- Produces: `User.alerts_seen_at: DateTimeField(null=True, blank=True)`.
- Produces in `core/logic/alerts.py`:
  - `count_new(user, now) -> int`: pending requests with `created_at > user.alerts_seen_at`, plus active borrowings with `user.alerts_seen_at < due_at < now`. If `alerts_seen_at` is None, every pending request and every overdue active borrowing counts.
  - `rows(user, now, limit=100) -> list[dict]`: every pending request and every overdue active borrowing, each as `{"kind": "request" | "overdue", "obj": BorrowRequest | Borrowing, "when": created_at | due_at, "new": bool}`, newest `when` first, at most `limit`. `new` uses the same rule as `count_new`.
  - `mark_seen(user, now) -> None`: sets `alerts_seen_at = now` and saves only that field.
- Produces in `core/pages/staff.py`: `_ctx(request, title, **extra)` now always includes `pending_requests`, `overdue_returns` and `unread_notifications` (now `alerts.count_new(request.user, now)`; the template name is kept so `base_admin.html` needs no edit for it). `_badge_counts(user, now) -> dict` takes the user.
- Produces test helpers in `core/tests/test_staff_pages.py`, used by every later task (code below).

- [ ] **Step 1: Write the test file with shared helpers and the failing tests**

```python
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
        self.assertEqual(alerts.count_new(self.boss, timezone.now()), 0)
        self.assertEqual(alerts.count_new(ally, timezone.now()), 1)

    def test_django_admin_links_are_gone_but_the_site_still_opens(self):
        page = self.client.get("/admin-dashboard/")
        self.assertNotContains(page, 'href="/admin/"')
        self.assertContains(page, 'href="/admin/password_change/"')
        self.assertEqual(self.client.get("/admin/").status_code, 200)
```

- [ ] **Step 2: Run them and see them fail**

Run: `$T core.tests.test_staff_pages -v 2`
Expected: ImportError for `core.logic.alerts` (the whole module fails to load).

- [ ] **Step 3: Add `alerts_seen_at` to `User` and generate the migration**

Run: `env TEXTBEE_API_KEY= EMAILJS_SERVICE_ID= AWS_ACCESS_KEY_ID= AWS_SECRET_ACCESS_KEY= .venv/Scripts/python.exe manage.py makemigrations core -n user_alerts_seen_at`
Expected: `core/migrations/0008_user_alerts_seen_at.py` with one `AddField`.

- [ ] **Step 4: Create `core/logic/alerts.py` with `count_new`, `rows` and `mark_seen` as specified in Interfaces**

Overdue means `status=BorrowingStatus.ACTIVE, due_at__lt=now`. For `rows`, take at most `limit` of each kind, merge, sort by `when` descending and cut to `limit`.

- [ ] **Step 5: Wire `_ctx`, the Notifications view and the templates**

- `_ctx` returns `{"admin_title": title, "admin_user": request.user, **_badge_counts(request.user, timezone.now()), **extra}`. Remove `**_badge_counts(now)` from `dashboard` and `analytics_page`.
- `notifications`: `now = timezone.now()`, `items = alerts.rows(request.user, now)`, then `alerts.mark_seen(request.user, now)`, **then** render `admin/notifications.html` with `_ctx(request, "Notifications", alerts=items)`. Marking first, then building the context, is what makes this page's own number 0.
- `notifications.html`: subtitle `Things that need your attention. Items new since your last visit are marked.` Table columns: (blank) | What | Details | When | (action). A new row shows `<span class="status pending">New</span>`. A request row: `New request`, `{{ request_id }} · {{ item.name }} ×{{ quantity }} · {{ user.full_name }}`, created time, link `Review` to `{% url 'staff_requests' %}?q={{ request_id }}`. An overdue row: `Overdue`, `{{ borrowing_id }} · {{ item.name }} ×{{ quantity }} · {{ user.full_name }}`, `due {{ due_at|date:"M d, Y · g:i A" }}`, link `View` to `{% url 'staff_borrowings' %}?q={{ borrowing_id }}`. Empty row: `Nothing needs your attention.`
- `base_admin.html`: delete the sidebar `<a class="navitem" href="/admin/" ...>Django Admin</a>` (line 38) and the top-bar `<a class="switchrole" href="/admin/">Django Admin</a>` (line 54). Keep "Profile / Password".

- [ ] **Step 6: Run the new tests, then the whole suite**

Run: `$T core.tests.test_staff_pages -v 2`, then `$T core`
Expected: all pass (228 existing + 5 new).

- [ ] **Step 7: Commit**

```bash
git add core/models/accounts.py core/migrations/0008_user_alerts_seen_at.py core/logic/alerts.py core/pages/staff.py templates/admin/base_admin.html templates/admin/notifications.html core/tests/test_staff_pages.py
git commit -m "feat(admin): sidebar numbers on every page; Notifications shows what needs attention"
```

---

### Task 2: Lists keep their search, filter and page; pages of 25

**Files:**
- Modify: `core/pages/staff.py` (`items`, `item_toggle`, `requests_list`, `request_action`, `borrowings`, `return_management`, `return_action`, `users`, `user_toggle`)
- Create: `templates/admin/partials/pager.html`
- Modify: `templates/admin/items.html`, `requests.html`, `borrowings.html`, `users.html` (pager include, query string on action forms)
- Modify: `static/css/style.css` (one `.pager` rule next to `.toolbar`, line ~271)
- Test: `core/tests/test_staff_pages.py`

**Interfaces:**
- Produces in `core/pages/staff.py`:
  - `_back(request, name, *args) -> HttpResponseRedirect`: `reverse(name, args=args)` plus `"?" + request.GET.urlencode()` when `request.GET` is not empty.
  - `_page(request, rows) -> django.core.paginator.Page`: `Paginator(rows, 25).get_page(request.GET.get("page"))`. `get_page` already turns bad or out-of-range numbers into a valid page.
- List views pass the Page under the **existing** context name (`items`, `requests`, `borrowings`, `users`), so templates and existing tests keep iterating it, plus `page_obj` (the same Page) for the pager.
- Action forms post to `"<their action url>?{{ request.GET.urlencode }}"`; action views end with `_back(request, "<their list url name>")`. `return_action` keeps its `return_to` choice between `staff_returns` and `staff_borrowings` until Task 4 removes it.
- `pager.html` renders nothing for one page. Otherwise: Previous link `{% querystring page=page_obj.previous_page_number %}`, `Page N of M`, Next link `{% querystring page=page_obj.next_page_number %}`, inside `<nav class="pager" aria-label="Pages">`.

- [ ] **Step 1: Write the failing tests**

```python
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
```

- [ ] **Step 2: Run them and see them fail**

Run: `$T core.tests.test_staff_pages.ListTests -v 2`
Expected: FAIL. Redirects drop the query string, the list has 30 rows, and there's no `page=2` link.

- [ ] **Step 3: Add `_back` and `_page`; switch the four action views to `_back` and the five list views to `_page`**

- [ ] **Step 4: Add `pager.html`; include it after the table in `items.html`, `requests.html`, `borrowings.html` and `users.html`; add `?{{ request.GET.urlencode }}` to every action form's `action` in those templates; add the `.pager` rule (`display:flex; gap:10px; align-items:center; justify-content:flex-end; margin-top:12px; font-size:11px;`)**

- [ ] **Step 5: Run the new tests, then the whole suite**

Run: `$T core.tests.test_staff_pages -v 2`, then `$T core`
Expected: all pass.

- [ ] **Step 6: Commit**

```bash
git add core/pages/staff.py templates/admin static/css/style.css core/tests/test_staff_pages.py
git commit -m "feat(admin): lists keep search, filter and page after actions; 25 rows per page"
```

---

### Task 3: Request actions say what happened; Cancel reservation asks first

**Files:**
- Modify: `core/pages/staff.py` (`request_action`)
- Modify: `templates/admin/requests.html` (the Cancel button)
- Test: `core/tests/test_staff_pages.py`

**Interfaces:**
- Consumes: `approve_request(pk, actor) -> BorrowRequest`, `confirm_pickup(pk, actor) -> Borrowing` (existing, `core/logic/borrowing.py`).
- Success messages (exact copy):
  - approve: `f"{req.request_id} approved. {req.quantity} × {req.item.name} is reserved for {req.user.full_name}."`
  - reject: `f"{req.request_id} rejected."`
  - pickup: `f"{req.request_id} picked up. Borrowing {borrowing.borrowing_id} started."`
  - cancel: `f"{req.request_id} reservation canceled."`
- Cancel button gets `onclick="return confirm('Cancel the reservation {{ r.request_id }} for {{ r.user.full_name|escapejs }}? The units go back into stock.')"`.

- [ ] **Step 1: Write the failing tests**

```python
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
```

- [ ] **Step 2: Run them and see them fail**

Run: `$T core.tests.test_staff_pages.RequestActionTests -v 2`
Expected: FAIL. Every message is `"... action completed."`, and there's no confirm.

- [ ] **Step 3: Give each branch of `request_action` its message; add the confirm to the Cancel button**

- [ ] **Step 4: Run the new tests, then the whole suite**

Run: `$T core.tests.test_staff_pages -v 2`, then `$T core`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add core/pages/staff.py templates/admin/requests.html core/tests/test_staff_pages.py
git commit -m "feat(admin): request actions say what happened; cancel reservation asks first"
```

---

### Task 4: Active Borrowings vs Returns & Records; returns don't rewrite item condition

**Files:**
- Modify: `core/pages/staff.py` (`borrowings`, `return_management`, `return_action`)
- Modify: `core/logic/borrowing.py:324-351` (`confirm_return`)
- Modify: `templates/admin/borrowings.html` (active only)
- Create: `templates/admin/returns.html`
- Test: `core/tests/test_staff_pages.py`

**Interfaces:**
- `borrowings` (Active Borrowings): base `Borrowing.objects.select_related("user", "item", "request").filter(status=ACTIVE)`. Search is **one** `.filter(Q(item__name__icontains=q) | _name_matches(q, "user__") | Q(borrowing_id__icontains=q))`, which replaces today's OR of three querysets. `status` is `due_soon` or `overdue` as today; anything else means all active. The template title is always "Active Borrowings", with subtitle `Items currently out, with due dates and overdue returns.` Filter options: `all` "All active", `due_soon` "Due Soon", `overdue` "Overdue".
- `return_management` (Returns & Records): base `filter(status=RETURNED).order_by("-returned_at", "-id")`, the same one-`Q` search, `_page`, rendered with `admin/returns.html`. Title "Returns & Records", subtitle `Finished returns, newest first.` A search toolbar only. Columns: Reference, Resource, Borrower, Picked Up, Due Date, Returned, Return ID. No actions. Includes the pager.
- `return_action` ends with `_back(request, "staff_borrowings")`. Remove the `return_to` hidden field and its handling.
- The return form's select offers only `good` "Good" and `poor` "Needs repair". The button gets `onclick="return confirm('Confirm the return of {{ b.quantity }} × {{ b.item.name|escapejs }} from {{ b.user.full_name|escapejs }}?')"`.
- `confirm_return(borrowing_pk, actor, condition=None, repair_qty=0)`: same signature and validation. It **no longer** sets `item.condition` ("condition" leaves `update_fields`) and records `"condition": condition` in the audit details.

- [ ] **Step 1: Write the failing tests**

```python
class BorrowingPagesTests(StaffCase):
    def test_each_borrowing_page_has_one_job(self):
        out = make_borrowing(self.juan, self.item, due_in=timedelta(days=1))
        back = make_borrowing(self.juan, self.item, due_in=-timedelta(days=1), returned=True)
        active = self.client.get("/admin-dashboard/borrowings/").content.decode()
        records = self.client.get("/admin-dashboard/returns/").content.decode()
        self.assertIn(out.borrowing_id, active); self.assertNotIn(back.borrowing_id, active)
        self.assertIn(back.borrowing_id, records); self.assertNotIn(out.borrowing_id, records)

    def test_search_on_active_borrowings_never_shows_returned_records(self):
        back = make_borrowing(self.juan, self.item, due_in=-timedelta(days=1), returned=True)
        for q in ("Juan", "Projector", back.borrowing_id):
            with self.subTest(q=q):
                self.assertNotContains(self.client.get(f"/admin-dashboard/borrowings/?q={q}"), back.borrowing_id)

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
```
(Add `AuditLog` to the test file's `core.models` import.)

- [ ] **Step 2: Run them and see them fail**

Run: `$T core.tests.test_staff_pages.BorrowingPagesTests -v 2`
Expected: FAIL. Both pages list both records, a "good" return rewrites the condition, and there's no confirm.

- [ ] **Step 3: Change the two views, `return_action` and `confirm_return`; trim `borrowings.html`; create `returns.html`**

- [ ] **Step 4: Run the new tests, then the whole suite**

Run: `$T core.tests.test_staff_pages -v 2`, then `$T core`
Expected: all pass. `test_security.QuickWinRulesTests.test_return_condition_must_be_a_real_condition` still passes: "junk" is refused and "fair" is still accepted.

- [ ] **Step 5: Commit**

```bash
git add core/pages/staff.py core/logic/borrowing.py templates/admin/borrowings.html templates/admin/returns.html core/tests/test_staff_pages.py
git commit -m "feat(admin): split active borrowings from return records; returns no longer rewrite item condition"
```

---

### Task 5: Archiving an item closes its open requests (after asking)

**Files:**
- Modify: `core/logic/borrowing.py` (new `archive_item`, guard in `item_stock_changed` at line 51)
- Modify: `core/pages/staff.py` (`item_toggle`, `items` annotation)
- Modify: `templates/admin/items.html:42` (Archive button)
- Test: `core/tests/test_staff_pages.py`

**Interfaces:**
- Produces: `NO_LONGER_OFFERED = "This item is no longer offered"` and `archive_item(item_pk, actor) -> tuple[int, int]` returning `(declined, canceled)`. In one transaction: lock the item, set `is_active=False` (save `update_fields=["is_active"]` **before** closing requests), then:
  - each pending request: status `REJECTED`, `rejection_reason = NO_LONGER_OFFERED`, audit `"request_declined_item_archived"`, and a `REQUEST_REJECTED` notification `f"Your request for {item.name} has been declined. Reason: {NO_LONGER_OFFERED}."`
  - each approved request: `_release_reservation(req, actor, message=f"Your reservation for {item.name} has been canceled because the item is no longer offered.", action="reservation_canceled_item_archived")`
  - finally `audit(actor, "item_archived", item)`.
  - The `_refuse_own` rule is **not** applied, so the archiving admin's own requests close too. Borrowings already out are untouched.
- `item_stock_changed(item, was_available_qty)`: subscribers are notified only when `item.is_active` (an archived item is never "available").
- `item_toggle`: archiving calls `archive_item`. Message: `f"{item.name} archived."`, plus `f" {declined} pending request(s) declined and {canceled} reservation(s) canceled. The borrowers were notified."` when either count is above 0. Activating is unchanged.
- `items` annotates `open_requests=Count("requests", filter=Q(requests__status__in=[RequestStatus.PENDING, RequestStatus.APPROVED]))`. When `i.is_active and i.open_requests`, the Archive button gets `onclick="return confirm('Archiving {{ i.name|escapejs }} will cancel {{ i.open_requests }} open request{{ i.open_requests|pluralize }} and notify the borrowers. Continue?')"`.

- [ ] **Step 1: Write the failing tests**

```python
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
```
(Add `confirm_return` to the `core.logic.borrowing` import, and `ItemSubscription, Notification, NotificationType` to the `core.models` import.)

- [ ] **Step 2: Run them and see them fail**

Run: `$T core.tests.test_staff_pages.ArchiveTests -v 2`
Expected: FAIL. Requests stay pending, there's no confirm, and the subscriber gets an "available" notification.

- [ ] **Step 3: Add `archive_item` and the `item_stock_changed` guard; change `item_toggle` and `items`; add the confirm to the Archive button**

- [ ] **Step 4: Run the new tests, then the whole suite**

Run: `$T core.tests.test_staff_pages -v 2`, then `$T core`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add core/logic/borrowing.py core/pages/staff.py templates/admin/items.html core/tests/test_staff_pages.py
git commit -m "feat(admin): archiving an item closes its open requests after asking, and tells the borrowers"
```

---

### Task 6: Manage Resources keeps what was typed and speaks plain English

**Files:**
- Modify: `core/pages/staff.py` (`items`, `item_save`; add `log = logging.getLogger(__name__)`)
- Modify: `templates/admin/items.html:8-24` (form reads from `form`, posts with the query string)
- Test: `core/tests/test_staff_pages.py`

**Interfaces:**
- Produces: `_items_page(request, form=None, form_open=False) -> HttpResponse`, the body of today's `items` view. `items(request)` returns `_items_page(request)`. `edit_item` comes from `request.GET["edit"]` as today. If `form` is None, it is built from `edit_item` (`name, category, total_qty, repair_qty, condition, image_url, description`), or from the defaults `{"total_qty": 1, "repair_qty": 0, "condition": "good"}`. The `<details>` is open when `edit_item or form_open`.
- Produces: `_whole(value, label) -> int`, which raises `ValueError(f"{label} must be a whole number.")` for blank or non-integer text. Labels: `"Total quantity"`, `"Units under repair"`.
- The form's action becomes `{% url 'staff_item_save' %}?{{ request.GET.urlencode }}`. Inputs read `form.<field>`.
- `item_save` errors:
  - `ValueError`/`TypeError` → `str(exc)`.
  - `django.core.exceptions.ValidationError` → `" ".join(exc.messages)`.
  - Anything else → `log.exception("Could not save item")` and `"Could not save the item. Please try again."`
  - On any of these, `messages.error` then `return _items_page(request, form=request.POST, form_open=True)`. Http404 still propagates.
- `item_save` success: redirect to `staff_items` with `request.GET` minus `edit`.

- [ ] **Step 1: Write the failing tests**

```python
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
```

- [ ] **Step 2: Run them and see them fail**

Run: `$T core.tests.test_staff_pages.ItemFormTests -v 2`
Expected: FAIL. Errors redirect (302), and messages show `invalid literal for int()` and the dict.

- [ ] **Step 3: Add `_items_page` and `_whole`; rework `item_save`'s parsing, error handling and redirect; switch the form template to `form` and the query-string action**

- [ ] **Step 4: Run the new tests, then the whole suite**

Run: `$T core.tests.test_staff_pages -v 2`, then `$T core`
Expected: all pass, including `ItemEditDuringApprovalTests` and `test_admin_can_add_and_archive_inventory_item`.

- [ ] **Step 5: Commit**

```bash
git add core/pages/staff.py templates/admin/items.html core/tests/test_staff_pages.py
git commit -m "fix(admin): item form keeps what was typed and shows plain-English errors"
```

---

### Task 7: Manage Users: search by email, deactivate from the user page, form keeps input

**Files:**
- Modify: `core/pages/staff.py` (`users`, `user_detail`, `user_toggle`)
- Modify: `templates/admin/users.html` (placeholder, Deactivate confirm), `templates/admin/user_detail.html` (form values, new Activate/Deactivate panel)
- Test: `core/tests/test_staff_pages.py`

**Interfaces:**
- `users`: `qs.filter(_name_matches(q) | Q(email__icontains=q))`. Placeholder and aria-label: `Search name or email...`.
- `user_detail`: GET renders with `values = {f: getattr(user, f) for f in USER_FIELDS}`, where `USER_FIELDS = ("first_name", "middle_name", "last_name", "suffix", "email", "mobile", "user_type")`. A POST with errors renders the page (200) with `values=request.POST` instead of redirecting. The template passes `values.<field>` into `admin/partials/user_fields.html`. (A successful POST still redirects; Task 8 changes its message.)
- `user_detail.html` gets an "Account status" panel: a form posting to `staff_user_toggle` with hidden `return_to=detail`, disabled when `subject.pk == admin_user.pk`, labelled Activate/Deactivate.
- Deactivate buttons on both pages, only while `is_active`, get `onclick="return confirm('Deactivate {{ name|escapejs }}? Their pending requests will be canceled and reservations released.')"`, where the name is `subject.full_name` on the user page and `u.full_name` on the list.
- `user_toggle` ends with `redirect("staff_user_detail", user.pk)` when `request.POST.get("return_to") == "detail"`, otherwise `_back(request, "staff_users")`.

- [ ] **Step 1: Write the failing tests**

```python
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
```

- [ ] **Step 2: Run them and see them fail**

Run: `$T core.tests.test_staff_pages.UserPageTests -v 2`
Expected: FAIL. The email search finds 0, a failed save redirects, and there's no confirm or Deactivate on the user page.

- [ ] **Step 3: Change `users`, `user_detail` and `user_toggle`; update both templates**

- [ ] **Step 4: Run the new tests, then the whole suite**

Run: `$T core.tests.test_staff_pages -v 2`, then `$T core`
Expected: all pass, including `test_face_login.AdminPagesTests` and `test_security.QuickWinRulesTests`.

- [ ] **Step 5: Commit**

```bash
git add core/pages/staff.py templates/admin/users.html templates/admin/user_detail.html core/tests/test_staff_pages.py
git commit -m "feat(admin): search users by email, deactivate from the user page, keep typed values"
```

---

### Task 8: Changing a user's email needs confirming

**Files:**
- Modify: `core/logic/accounts.py:32-58` (`make_verify_token`, `read_verify_token`, `send_verification_email`), `:221-225` (`update_account`)
- Modify: `core/pages/staff.py` (`user_detail` success messages)
- Test: `core/tests/test_staff_pages.py`

**Interfaces:**
- `make_verify_token(user) -> str` signs `{"uid": user.pk, "email": user.email}`.
- `read_verify_token(token) -> User | None`: as today, but returns None when the payload has `"email"` and it differs from `user.email`. Tokens without `"email"` (issued before this change) still work.
- `send_verification_email(user, changed=False) -> None`: unchanged when `changed=False`. When `changed=True`, the subject is `Confirm your new REUSE email` and the body is:
  `f"Hi {user.full_name},\n\nAn administrator changed the email on your REUSE account to this address. Please confirm it by opening this link:\n{link}\n\nThe link works for 3 days."`
- `update_account(user, values, by) -> bool`. When `values["email"]` differs from the stored email: set `is_email_verified=False` (added to `update_fields`), audit with `{"old_email": old}`, then send **separately** (one failing doesn't stop the other):
  - `send_verification_email(user, changed=True)`
  - `send_mail("Your REUSE email was changed", f"Hi {user.full_name},\n\nAn administrator changed the email on your REUSE account to {user.email}. You can't sign in until that address is confirmed.\n\nIf this is wrong, contact the REUSE office.", settings.DEFAULT_FROM_EMAIL, [old_email])`
  - Log each failure. Return False if either failed, True otherwise (also True when the email didn't change).
- `user_detail` success messages, deciding "changed" by comparing `values["email"]` with `user.email` **before** calling `update_account`:
  - unchanged: `f"{user.full_name} saved."`
  - changed and sent: `f"{user.full_name} saved. They must confirm {email} before they can sign in. A link was sent there, and their old address was told."` (`messages.success`)
  - changed and an email failed: `f"{user.full_name} saved, but an email failed. Ask them to use Resend verification on the login page."` (`messages.warning`)

- [ ] **Step 1: Write the failing tests**

```python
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
        link = re.search(r"/verify-email/[^/\s]+/", to_new.body).group(0)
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
        self.assertIn("Juan Cruz saved, but an email failed. Ask them to use Resend verification on the login page.", messages_of(res))

    def test_changing_email_to_one_already_registered_changes_nothing(self):
        User.objects.create_user("taken@g.batstate-u.edu.ph", "Taken@12345", first_name="T", last_name="K", mobile="+639173333333")
        res = self.client.post(f"/admin-dashboard/users/{self.juan.pk}/", {
            "first_name": "Juan", "last_name": "Cruz", "email": "taken@g.batstate-u.edu.ph", "mobile": self.juan.mobile, "user_type": "student"})
        self.assertIn("This email is already registered.", messages_of(res))
        self.assertContains(res, 'value="taken@g.batstate-u.edu.ph"')
        juan = User.objects.get(pk=self.juan.pk)
        self.assertEqual((juan.email, juan.is_email_verified, len(mail.outbox)), ("juan@g.batstate-u.edu.ph", True, 0))
```
(Add to the imports: `import re`, `from unittest.mock import patch`, `from django.core import mail, signing`, `from core.logic.accounts import VERIFY_SALT, make_verify_token, read_verify_token`.)

- [ ] **Step 2: Run them and see them fail**

Run: `$T core.tests.test_staff_pages.EmailChangeTests -v 2`
Expected: FAIL. The account stays verified, no emails are sent, and the old token still verifies.

- [ ] **Step 3: Change the three token/email functions and `update_account`; give `user_detail` the three messages**

- [ ] **Step 4: Run the new tests, then the whole suite**

Run: `$T core.tests.test_staff_pages -v 2`, then `$T core`
Expected: all pass, including the registration and resend-verification tests that follow emailed links.

- [ ] **Step 5: Commit**

```bash
git add core/logic/accounts.py core/pages/staff.py core/tests/test_staff_pages.py
git commit -m "feat(admin): changing a user's email needs confirming and tells the old address"
```

---

### Task 9: Whole-branch check

**Files:** none, unless a check fails.

- [ ] **Step 1: Everything passes**

Run: `$T core`, then `node --test jstests/`, then (with the same key blanking) `.venv/Scripts/python.exe manage.py makemigrations --check --dry-run` and `.venv/Scripts/python.exe manage.py check`
Expected: all Python tests OK (228 + 31 new), 13 JS tests pass, "No changes detected", "System check identified no issues".

- [ ] **Step 2: Click through the real pages**

Use the project's `verify` skill (throwaway SQLite, live keys blanked) to load every staff page as a superuser. Approve one request from a filtered list, archive an item with an open request (accept the dialog), confirm a return, and open Notifications. Expected: no server errors, the sidebar numbers stay on every page, and Notifications clears after the visit. Delete the throwaway `db.sqlite3` afterwards.

- [ ] **Step 3: Commit any fixes the checks needed** (skip if none)
