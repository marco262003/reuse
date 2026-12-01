# Admin-Side Improvements Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Give administrators one working screen for the day (what to approve, hand over, collect and chase), the context to decide an approval, the records and exports a school office needs, and analytics that answer real questions, instead of eight near-identical tables and a forecast nobody can act on.

**Architecture:** Keep the existing layers: pure logic in `core/logic/analytics.py` and `core/logic/borrowing.py`, thin views in `core/pages/staff.py`, server-rendered templates in `templates/admin/`, one stylesheet. The Dashboard and Analytics pages become one page with two zones ("Needs action" and "Trends"). Tables stay (they are right for admin work) and gain date filters, exports and context. One small migration records the condition of returned items.

**Tech Stack:** Django 5.2 / Python 3.14 (existing `.venv`), PostgreSQL, server-rendered templates, vanilla JS, Playwright (browser tool) for click-through.

**Spec:** None written. Source is the conversation of 2026-11-30 (admin review: what an admin must see, merge Dashboard and Analytics, tables, keep or cut each analytics panel). The user side has its own plan: `docs/superpowers/plans/2026-11-30-user-side-improvements.md`. Reads: `core/pages/staff.py`, `core/logic/analytics.py`, `core/logic/alerts.py`, `templates/admin/*`.

## Decisions

**Treated as agreed (you asked for the plan after my recommendations; tell me if not)**
- Merge Dashboard and Analytics into one page; remove the separate Analytics and Notifications menu items.
- Keep tables for Requests, Borrowings, Returns, Items and Users, and add what they lack.
- Cut: "Recommended Actions", the all-time "Request Outcomes" donut, the "Needs Attention" total, the admin Notifications page (folded into the dashboard), the per-person "Overdue Risk" score.

**My calls (change any you disagree with)**
- **C1.** "Stock watch" lists active items with 0 units available or any units under repair, fewest available first.
- **C2.** "Repeat late returners" means 2 or more late returns in the last 180 days.
- **C3.** "Send reminder" works at most once per day per borrowing.
- **C4.** CSV files are UTF-8 with a byte-order mark (so Excel shows accents) and neutralise cells starting with `= + - @` (spreadsheet formula injection).
- **C5.** Every CSV export is written to the audit log.
- **C6.** Queue rows link to the existing tables (`Review`) instead of repeating approve and reject forms on the dashboard.
- **C7.** The 4-week demand forecast stays hidden until 12 complete weeks of history exist.

**Open (answer before the part that needs it)**
- **Q-A1 (Task 2, Task 14):** how many administrators will there be, and do they work at a desk PC or on a phone or tablet at the pickup counter? The tables become stacked cards on phones either way (user-plan Task 5).
- **Q-A2 (Task 11):** is hiding the forecast until 12 weeks right?
- **Q-A3 (Task 10):** may every staff account see the audit log, or only superusers? Default: every staff account.
- **Q-A4:** a single administrator can never approve, hand over or take back their own request (README rule, `_refuse_own`). If you will have only one administrator, tell me and we add a fallback.

## Global Constraints

- Run every command from `reuse/` in Git Bash with live keys blanked. Define `RUN` as: `env TEXTBEE_API_KEY= EMAILJS_SERVICE_ID= AWS_ACCESS_KEY_ID= AWS_SECRET_ACCESS_KEY= .venv/Scripts/python.exe`. **Do the user plan's Task 1 first** (it makes test runs unable to send real texts); until then do not run the full suite un-blanked.
- Do the user plan's Task 5 (stacked table cards) before Task 14 here; it gives every admin table a phone layout through the shared `.tablewrap table` rules.
- Baseline at the start of this plan: the full suite is green. Every task ends with `RUN manage.py test` green.
- No new dependencies. Analytics stay plain Python over the existing tables.
- Click-through checks use a throwaway database, never `reuse` (see "Verification recipe" in the user plan; use the database name `reuse_adminside_check` and port 8765).
- The branch `admin-dashboard-fixes` has uncommitted work including `templates/admin/analytics.html`, `templates/admin/base_admin.html`, `static/js/admin/charts.js`, `static/css/style.css`, `static/js/shared/shell.js` and the untracked `seed_demo_analytics` command and its test. Commit or stash it before Task 1; Tasks 2, 5, 11, 12 and 13 build on those files.
- Keep the rule that an administrator never decides on their own transactions.
- Dates in tables and exports use local time (`Asia/Manila`), format `%Y-%m-%d %H:%M` in exports.

## Review Focus

1. Old bookmarks `/admin-dashboard/analytics/` and `/admin-dashboard/notifications/` still work (redirect to the new page). (Task 2)
2. A brand-new install with no data: the dashboard renders with empty states and no errors. (Tasks 2, 12)
3. A CSV cell that starts with `=`, `+`, `-` or `@` (for example a user named `=HYPERLINK("http://x")`) cannot run as a formula; accents survive in Excel. (Task 9)
4. A non-staff user cannot download an export, and every export leaves an audit entry. (Task 9)
5. Returned borrowings from before the migration (blank condition) do not break Records, the repair rate or exports. (Tasks 4, 7, 12)
6. Date filters include the whole of the "To" day and ignore an invalid date instead of crashing. (Task 8)

## File Structure

- Modify: `core/logic/analytics.py` (queue, stock watch, request context, repeat late returners, new measures; remove `overdue_risk` and its helpers)
- Modify: `core/logic/alerts.py` (remove `rows`; keep `count_new` and `mark_seen`)
- Modify: `core/logic/borrowing.py` (`confirm_return` stores condition; `remind_borrower`)
- Modify: `core/models/borrowing.py`; Create: `core/migrations/0009_borrowing_return_condition.py`
- Modify: `core/pages/staff.py` (dashboard, filters, return form, export, audit, reminder)
- Create: `core/logic/exports.py`
- Modify: `core/urls.py`
- Modify: `templates/admin/{base_admin,dashboard,requests,borrowings,returns,items,users}.html`; Create: `templates/admin/audit.html`; Delete: `templates/admin/analytics.html`, `templates/admin/notifications.html`
- Modify: `static/js/admin/charts.js` (remove the donut), `static/js/shared/shell.js` (repair-units toggle)
- Modify: `core/management/commands/seed_demo_analytics.py`, `README.md`, `docs/`
- Modify tests: `core/tests/{test_analytics,test_staff_pages,test_core,test_seed_demo_analytics}.py`

---

## Part 1: One working dashboard

### Task 1: The "today" queue and stock watch (logic)

**Files:**
- Modify: `core/logic/analytics.py` (add after `overdue_risk`, before "User-facing hints"); add `ItemSubscription` to the `..models` import
- Test: `core/tests/test_analytics.py` (import `make_request` and `make_borrowing` from `core.tests.test_staff_pages`; `test_seed_demo_analytics` already imports across test modules)

**Interfaces:**
- Produces `today_queue(now=None, limit=10) -> dict` with exactly these keys:
  - `"pending"`: `list[{"request": BorrowRequest, "waiting_hours": int}]`, oldest first, `select_related("user", "item")`.
  - `"pickups"`: `list[BorrowRequest]`, status `APPROVED`, soonest `borrow_at` first.
  - `"due_today"`: `list[Borrowing]`, status `ACTIVE`, `due_at >= now` and the same local date as `now`, soonest first.
  - `"overdue"`: `list[Borrowing]`, status `ACTIVE`, `due_at < now`, oldest due first.
  - `"counts"`: `{"pending": int, "oldest_pending_hours": int | None, "pickups": int, "pickups_today": int, "due_today": int, "overdue": int}`. `pickups` is every approved request; `pickups_today` those whose local borrow date is today. Counts are not limited by `limit`; the lists are.
- Produces `stock_watch(limit=8) -> list[dict]`: items per C1, each `{"item": Item, "available": int, "repair": int, "waiting": int}` where `waiting` is the number of `ItemSubscription` rows with `notified_at` null. Sorted by `available` ascending, then name.

- [ ] **Step 1: Write the failing tests** (`class TodayQueueTests(TestCase)`):
  - `test_queue_counts_and_order`: two pending requests (one created 30 hours ago), one approved with a borrow time today and one tomorrow, one active borrowing due later today, one overdue, one returned. Assert `counts == {"pending": 2, "oldest_pending_hours": 30, "pickups": 2, "pickups_today": 1, "due_today": 1, "overdue": 1}`, that `pending[0]["request"]` is the 30-hour-old one, and that the returned borrowing appears nowhere.
  - `test_queue_on_a_new_install_is_empty`: counts all `0` except `oldest_pending_hours is None`; all four lists empty.
  - `test_stock_watch_lists_zero_available_and_repair_items_with_waiting_counts`: item A fully borrowed with 2 subscribers (one already notified), item B with 1 of 3 under repair, item C untouched, item D archived with zero stock. Result names are `[A, B]`, `A["waiting"] == 1`, `B["repair"] == 1`.
- [ ] **Step 2: Run** `RUN manage.py test core.tests.test_analytics.TodayQueueTests`. Expected: FAIL (`today_queue` missing).
- [ ] **Step 3: Implement both functions.** Use `timezone.localtime(now)` for the day boundaries; one query per list and one `aggregate`/`count` per number.
- [ ] **Step 4: Run** the new tests, then the full suite. Expected: OK.
- [ ] **Step 5: Commit**
  ```bash
  git add core/logic/analytics.py core/tests/test_analytics.py
  git commit -m "feat(admin): today queue and stock watch"
  ```

### Task 2: Merge Dashboard and Analytics

**Files:**
- Modify: `core/pages/staff.py` (`dashboard` at line 52; delete `analytics_page` and `notifications`; remove the `alerts.rows` use)
- Modify: `core/urls.py` (lines 25 to 26 and 62 to 65)
- Rewrite: `templates/admin/dashboard.html`; Delete: `templates/admin/analytics.html`, `templates/admin/notifications.html`
- Modify: `templates/admin/base_admin.html` (remove the Analytics and Notifications nav items at lines 24 to 25; point the bell at line 50 to `{% url 'staff_dashboard' %}#needs-action`)
- Modify: `static/js/admin/charts.js` (delete the donut block, lines 87 to 106, and fix the header comment)
- Modify: `core/logic/alerts.py` (remove `rows`, now unused; keep `count_new` and `mark_seen`)
- Test: `core/tests/test_analytics.py` (`AnalyticsPageTests` becomes `DashboardTests`), `core/tests/test_staff_pages.py`, `core/tests/test_core.py`

**Interfaces:**
- Consumes: `analytics.today_queue`, `analytics.stock_watch` (Task 1); existing `demand_trend`, `top_items`, `return_histogram`, `stock_outlook`.
- Produces: the dashboard context keeps `total_items`, `active_borrowings`, `available_units`, `borrowed_units`, `repair_units`, `trend` and adds `queue`, `watch`, `top`, `returns`, `outlook`. `request_summary`, `recent_requests` and `overdue` are removed. The view calls `alerts.mark_seen(request.user, now)` before building the context, so visiting the dashboard clears the bell's "new" number.
- URLs: `staff_analytics` and `staff_notifications` stay as names but become `RedirectView`s to `/admin-dashboard/#trends` and `/admin-dashboard/#needs-action` (302, so bookmarks work).

Page structure (exact ids and headings, because tests assert them):
1. Header: title "System Overview"; action `+ Add Resource` (unchanged).
2. `<section id="needs-action">` heading "Needs action": four stat cards linking to their tables: "Pending requests" (caption `Oldest waiting {n} h`, or `Nothing waiting`), "Pickups waiting" (caption `{n} today`), "Returns due today" (caption `Not late yet`), "Overdue returns" (caption `Requires attention` or `All returns on time`). Under them four short lists, each row = avatar, name, `ID · item ×qty · time`, and a `Review` link to the matching table with `?q=<id>`: "Waiting for approval", "Ready to hand over", "Due back today", "Overdue". Empty text per list, e.g. `Nothing waiting.`
3. `<section id="stock-watch">` heading "Stock watch": the `watch` rows (item, `{available} left`, `{repair} under repair`, `{waiting} waiting for it`) beside a small "Inventory snapshot" (available, borrowed, under repair units).
4. `<section id="trends">` heading "Trends": the weekly pickups chart (`admin/partials/trend_chart.html`), "Most Borrowed Items", "Return Times", and "Stock Outlook" (shown only when `outlook` is not empty). Tasks 11 and 12 add their panels here.

- [ ] **Step 1: Update and write tests first.**
  - In `test_staff_pages.py` remove `"/admin-dashboard/analytics/"` and `"/admin-dashboard/notifications/"` from `STAFF_PAGES` (line 17). In `test_core.py` remove `"/admin-dashboard/notifications/"` from the page list at line 594.
  - Rewrite the notification-number tests (`test_notifications_number_counts_new_requests_and_overdue_returns_and_clears_on_visit`, `test_an_admin_who_never_looked_sees_everything_open`, `test_each_admin_has_their_own_notifications_number`): "visit" now means `GET /admin-dashboard/`; keep every assertion about `alerts.count_new`; drop the assertions about `alerts.rows`.
  - New tests: `test_old_analytics_and_notifications_urls_redirect_to_the_dashboard` (both 302 to `/admin-dashboard/#trends` and `/admin-dashboard/#needs-action`); `test_dashboard_shows_the_work_queue` (a pending request, an approved one, an overdue borrowing: the page contains "Waiting for approval", "Ready to hand over", "Overdue", and each row's id); `test_dashboard_on_a_new_install_renders` (200 and contains "Nothing waiting"); `test_dashboard_keeps_the_stock_numbers` (the old assertions `borrowed_units == 0`, `available_units == 3`); `test_non_staff_is_sent_away` (302).
  - `DashboardTests` also asserts the page contains "Needs action", "Stock watch", "Trends", "Most Borrowed Items", "Return Times" and no longer contains "Recommended Actions", "Request Outcomes", "Open analytics".
- [ ] **Step 2: Run** `RUN manage.py test core.tests.test_analytics core.tests.test_staff_pages core.tests.test_core`. Expected: FAIL.
- [ ] **Step 3: Implement** the view (replace `request_summary`, `recent_requests` and `overdue` with the new context; remove `analytics_page` and `notifications`), the URLs, the template (reuse existing classes `stats`, `stat`, `panel`, `suggestion`, `status`, `btn`; no new CSS), the nav and bell edits, the `charts.js` donut removal, and the `alerts.rows` removal.
- [ ] **Step 4: Run** the full suite. Expected: OK.
- [ ] **Step 5: Verify in the browser** (admin, 1280 px and 390 px): the page loads with no console errors; the stat cards open the right tables; `#needs-action`, `#stock-watch` and `#trends` anchors scroll; the bell lands on `#needs-action`; no Analytics or Notifications item in the menu.
- [ ] **Step 6: Commit**
  ```bash
  git add -A core templates static
  git commit -m "feat(admin): one dashboard with the work queue and trends"
  ```

### Task 3: "Send reminder" for overdue borrowings

**Files:**
- Modify: `core/logic/borrowing.py` (add `remind_borrower`)
- Modify: `core/pages/staff.py` (add `remind_action`), `core/urls.py`, `templates/admin/dashboard.html` (overdue rows), `templates/admin/borrowings.html` (overdue rows)
- Test: `core/tests/test_staff_pages.py`

**Interfaces:**
- Produces: `remind_borrower(borrowing_pk: int, actor: User) -> Notification`. For an ACTIVE borrowing it creates a notification of type `OVERDUE` (when overdue) or `DUE_SOON`, with message `"{item} is overdue. Please return it as soon as possible."` or `"Reminder from the office: please return {item} by {due as '%B %d, %Y at %I:%M %p' local}."`, `dedupe_key=f"reminder:{borrowing.pk}:{timezone.localdate()}"`, and an audit entry `reminder_sent`. Raises `ServiceError(f"{borrowing_id} was already returned.", status=409)` for a returned borrowing and `ServiceError(f"A reminder for {borrowing_id} was already sent today.", status=409)` when `create_notification` returns `None`.
- Produces: `POST /admin-dashboard/borrowings/<int:borrowing_id>/remind/` named `staff_remind`; on success `messages.success(request, f"Reminder sent to {user.full_name}.")`, on `ServiceError` `messages.error(request, exc.message)`; then `_back(request, "staff_borrowings")`.

- [ ] **Step 1: Write the failing tests** (in `BorrowingPagesTests`): `test_reminder_is_sent_once_a_day` (first POST succeeds and the borrower gets one new notification of type `overdue`; the second POST shows the "already sent today" message and creates nothing); `test_returned_borrowing_cannot_be_reminded`; `test_reminder_needs_staff` (a non-staff POST gives 302).
- [ ] **Step 2: Run** them. Expected: FAIL (404).
- [ ] **Step 3: Implement** the service function, view and route, and a `Send reminder` POST button (with CSRF token) on overdue rows in both templates.
- [ ] **Step 4: Run** the full suite. Expected: OK.
- [ ] **Step 5: Commit**
  ```bash
  git add core/logic/borrowing.py core/pages/staff.py core/urls.py templates/admin core/tests/test_staff_pages.py
  git commit -m "feat(admin): send a reminder for an overdue borrowing"
  ```

---

## Part 2: Decide with context, return with detail

### Task 4: Remember how an item came back

**Files:**
- Modify: `core/models/borrowing.py` (the `Borrowing` class, lines 83 to 102; `from .inventory import Condition, Item`)
- Create: `core/migrations/0009_borrowing_return_condition.py` (generate it)
- Modify: `core/logic/borrowing.py` (`confirm_return`, lines 363 to 390)
- Test: `core/tests/test_core.py` or `test_staff_pages.py`

**Interfaces:**
- Produces fields on `Borrowing`: `return_condition = models.CharField(max_length=8, choices=Condition.choices, blank=True)` and `repair_qty = models.PositiveIntegerField(default=0)` (units sent to repair on return). Older returned rows keep `""` and `0` (unknown).
- Produces: `confirm_return(...)` sets `borrowing.return_condition = condition or ""` and `borrowing.repair_qty = repair_qty` (after the existing clamp to `0..quantity`).

- [ ] **Step 1: Write the failing tests:** `test_return_remembers_the_condition_and_repair_units` (`confirm_return(pk, admin, condition="poor", repair_qty=1)` on a quantity-2 borrowing gives `return_condition == "poor"`, `repair_qty == 1`, and the item's `repair_qty` rose by 1); `test_return_without_a_condition_stores_blank` (`condition=None` gives `""` and `0`).
- [ ] **Step 2: Run** them. Expected: FAIL (no such field).
- [ ] **Step 3: Implement** the fields, generate the migration with `RUN manage.py makemigrations core -n borrowing_return_condition`, and store the values in `confirm_return`.
- [ ] **Step 4: Run** `RUN manage.py makemigrations core --check` (expected: no changes), `RUN manage.py migrate -v 0` on a throwaway database only, and the full suite. Expected: OK.
- [ ] **Step 5: Commit**
  ```bash
  git add core/models/borrowing.py core/migrations/0009_borrowing_return_condition.py core/logic/borrowing.py core/tests
  git commit -m "feat(returns): remember the condition and repair units of a return"
  ```

### Task 5: Return a borrowing with only some units damaged

**Files:**
- Modify: `core/pages/staff.py` (`return_action`, lines 277 to 288)
- Modify: `templates/admin/borrowings.html` (the confirm-return form, line 22), `static/js/shared/shell.js`
- Test: `core/tests/test_staff_pages.py` (in `BorrowingPagesTests`)

**Interfaces:**
- Consumes: `confirm_return(borrowing_pk, actor, condition, repair_qty)` (Task 4).
- Produces: the form posts `condition` (`good` or `poor`) and `repair_qty`. For `poor`, `repair_qty` defaults to the borrowing's quantity when omitted and must be an integer from 1 to the quantity, otherwise the page shows `f"Units to repair must be between 1 and {quantity}."` and nothing changes. For `good`, `repair_qty` is ignored and is 0.

- [ ] **Step 1: Write the failing tests:** `test_return_with_some_units_to_repair` (quantity-3 borrowing, POST `condition=poor`, `repair_qty=1`: item `repair_qty` +1, `borrowed_qty` -3, `Borrowing.repair_qty == 1`); `test_poor_return_without_units_sends_all_to_repair`; `test_repair_units_out_of_range_are_refused` (`0` and `4` for quantity 3: the message above and the borrowing stays `ACTIVE`); `test_good_return_ignores_repair_units`. Keep `test_return_does_not_change_the_item_condition` passing.
- [ ] **Step 2: Run** them. Expected: FAIL.
- [ ] **Step 3: Implement** the view logic; in the template put `<input type="number" name="repair_qty" min="1" max="{{ b.quantity }}" value="{{ b.quantity }}" data-repair-units hidden aria-label="Units to repair">` next to the condition select, and mark the select with `data-repair-toggle`. In `shell.js` add one delegated `change` listener: when a `[data-repair-toggle]` select changes, show or hide the `[data-repair-units]` input in the same form (`hidden = select.value !== "poor"`).
- [ ] **Step 4: Run** the full suite. Expected: OK. Verify in the browser that choosing "Needs repair" reveals the number box.
- [ ] **Step 5: Commit**
  ```bash
  git add core/pages/staff.py templates/admin/borrowings.html static/js/shared/shell.js core/tests/test_staff_pages.py
  git commit -m "feat(returns): return a borrowing with only some units to repair"
  ```

### Task 6: Context beside every pending request

**Files:**
- Modify: `core/logic/analytics.py` (add `request_context`), `core/pages/staff.py` (`requests_list`, line 212), `templates/admin/requests.html` (lines 17 to 18)
- Test: `core/tests/test_analytics.py`, `core/tests/test_staff_pages.py`

**Interfaces:**
- Produces `request_context(requests: list[BorrowRequest]) -> dict[int, dict]`, keyed by request pk, each value `{"available": int, "competing": int, "returned": int, "late": int}`: units available of the item now (`item.available_qty`), the number of other `PENDING` requests for the same item, and the requester's returned and late counts (use `user_return_records`). The view evaluates the page once (iterating a `Page` caches its objects) and sets `r.ctx = context[r.pk]` on each request before rendering.
- Template (only for rows with `status == 'pending'`): under the resource name `{{ r.ctx.available }} left` and, when `competing`, ` · {{ r.ctx.competing }} other waiting`; under the requester `Late {{ r.ctx.late }} of {{ r.ctx.returned }} returns` when `returned`, else `No returns yet`.

- [ ] **Step 1: Write the failing tests:** `test_request_context_counts_competing_requests_and_late_history` (two pending requests for one item give `competing == 1` each; a requester with 3 returns of which 1 late gives `returned == 3`, `late == 1`; units left as expected); `test_pending_rows_show_the_context` (the requests page contains `2 left · 1 other waiting` and `Late 1 of 3 returns`); `test_non_pending_rows_show_no_context`.
- [ ] **Step 2: Run** them. Expected: FAIL.
- [ ] **Step 3: Implement** the function (one query for pending counts per item, one call to `user_return_records`), the view change and the template lines.
- [ ] **Step 4: Run** the full suite. Expected: OK.
- [ ] **Step 5: Commit**
  ```bash
  git add core/logic/analytics.py core/pages/staff.py templates/admin/requests.html core/tests
  git commit -m "feat(admin): show stock and return history beside pending requests"
  ```

### Task 7: Returns & Records show lateness and condition

**Files:**
- Modify: `core/pages/staff.py` (`return_management`, line 270), `templates/admin/returns.html`
- Test: `core/tests/test_staff_pages.py`

**Interfaces:**
- The view sets `b.late_days = analytics.days_late(b.returned_at, b.due_at)` on each row. New columns after "Returned": "Late by" (`On time` when 0, else `{n} day` or `{n} days`) and "Condition" (`{repair_qty} to repair` when `repair_qty`, `Good` when `return_condition` is set, `—` for older rows with a blank condition).

- [ ] **Step 1: Write the failing test** `test_records_show_lateness_and_condition`: a borrowing returned 2 days late with 1 unit to repair shows `2 days` and `1 to repair`; one returned on time shows `On time` and `Good`; a pre-migration row (blank condition) shows `—`.
- [ ] **Step 2: Run** it. Expected: FAIL.
- [ ] **Step 3: Implement** the view loop and the two columns; update the empty-row `colspan` to 9.
- [ ] **Step 4: Run** the full suite. Expected: OK.
- [ ] **Step 5: Commit**
  ```bash
  git add core/pages/staff.py templates/admin/returns.html core/tests/test_staff_pages.py
  git commit -m "feat(admin): records show how late and in what condition"
  ```

---

## Part 3: Filters, exports, audit trail

### Task 8: Date filters on Requests, Borrowings and Returns

**Files:**
- Modify: `core/pages/staff.py` (add `_dated`; use it in `requests_list`, `borrowings`, `return_management`), `templates/admin/{requests,borrowings,returns}.html` (toolbar)
- Test: `core/tests/test_staff_pages.py` (in `ListTests`)

**Interfaces:**
- Produces `_dated(request, qs, field: str) -> QuerySet`: reads GET `from` and `to` as ISO dates; an invalid or empty value is ignored; `from` keeps rows with `field >= start of that local day`, `to` keeps rows with `field < start of the day after`. Fields: requests `created_at`, active borrowings `picked_up_at`, returns `returned_at`. `_back` already carries the query string, so actions keep the filter.
- Toolbar adds two `<input type="date" name="from">` / `name="to"` with visible labels "From" and "To".

- [ ] **Step 1: Write the failing tests:** `test_date_filter_is_inclusive_of_the_to_day` (a request created on the `to` day at 17:00 is listed; one the next day is not); `test_invalid_dates_are_ignored` (`from=banana` still returns 200 and all rows); `test_date_filter_combines_with_status`; same for returns by `returned_at`.
- [ ] **Step 2: Run** them. Expected: FAIL.
- [ ] **Step 3: Implement** `_dated` and apply it; add the inputs and keep their values after a search.
- [ ] **Step 4: Run** the full suite. Expected: OK.
- [ ] **Step 5: Commit**
  ```bash
  git add core/pages/staff.py templates/admin core/tests/test_staff_pages.py
  git commit -m "feat(admin): date filters on requests, borrowings and returns"
  ```

### Task 9: CSV export

**Files:**
- Create: `core/logic/exports.py`
- Modify: `core/pages/staff.py` (extract `_requests_qs(request)`, `_borrowings_qs(request, status)`, `_items_qs(request)` out of the list views so a page and its export use the same filters; add `export_csv`), `core/urls.py`, `templates/admin/{requests,borrowings,returns,items,audit}.html` (an "Export CSV" link in each toolbar: `{% url 'staff_export' 'requests' %}?{{ request.GET.urlencode }}`)
- Test: `core/tests/test_staff_pages.py` (new class `ExportTests`)

**Interfaces:**
- Produces in `exports.py`:
  - `safe_cell(value) -> str`: `str(value)`; a value starting with `=`, `+`, `-` or `@` is prefixed with `'`; `None` becomes `""`.
  - `csv_response(filename: str, header: list[str], rows: Iterable[list]) -> HttpResponse`: `text/csv; charset=utf-8`, body starting with `﻿`, header `Content-Disposition: attachment; filename="{filename}"`.
  - `requests_table(qs)`, `borrowings_table(qs)`, `returns_table(qs)`, `items_table(qs)`, `audit_table(qs)`, each returning `(header, rows)`. Columns exactly: requests `["Request ID","Approval ID","Item","Quantity","Requester","Email","Borrow at","Return at","Reason","Status","Rejection reason","Requested at"]`; borrowings `["Borrowing ID","Item","Quantity","Borrower","Email","Picked up","Due","Status"]` (Status `Overdue` or `Active`); returns `["Borrowing ID","Return ID","Item","Quantity","Borrower","Email","Picked up","Due","Returned","Days late","Condition","Units to repair"]`; items `["Item","Category","Total","Available","Reserved","Borrowed","Under repair","Condition","Status","Times borrowed"]`; audit `["When","Who","Action","Target type","Target ID","Details"]`.
- Produces `GET /admin-dashboard/export/<str:kind>/` named `staff_export`, `kind` one of `requests`, `borrowings`, `returns`, `items`, `audit` (else 404). Staff only (`staff_member_required(login_url="login")`). Uses the same GET filters as the matching page. It writes `AuditLog.objects.create(actor=request.user, action="export_csv", target_type="Export", target_id=kind, details={"rows": n, "filters": request.GET.urlencode()})`.
- Filenames: `reuse-{kind}-{YYYYMMDD}.csv`.
- `# shortcut: whole result in memory, fine for a school; stream it if exports pass tens of thousands of rows.`

- [ ] **Step 1: Write the failing tests** (`ExportTests(StaffCase)`):
  - `test_requests_export_has_the_header_and_rows`.
  - `test_export_respects_the_page_filters` (`?status=pending` exports only pending).
  - `test_formula_cells_are_neutralised`: a requester whose first name is `=HYPERLINK("http://x")` appears as `'=HYPERLINK(...)` in the file.
  - `test_file_starts_with_a_byte_order_mark_and_keeps_accents`: a user named `José` round-trips.
  - `test_every_export_is_audit_logged`: an `AuditLog` row with `action == "export_csv"`, `target_id == "requests"`, `details["rows"]` equal to the number of data rows.
  - `test_export_needs_staff` (non-staff gets 302) and `test_unknown_kind_is_404`.
- [ ] **Step 2: Run** them. Expected: FAIL.
- [ ] **Step 3: Implement** the helpers, the query extraction (pages must behave exactly as before; the existing list tests prove it), the view and route.
- [ ] **Step 4: Run** the full suite. Expected: OK.
- [ ] **Step 5: Commit**
  ```bash
  git add core/logic/exports.py core/pages/staff.py core/urls.py templates/admin core/tests/test_staff_pages.py
  git commit -m "feat(admin): CSV export of requests, borrowings, returns, items and audit"
  ```

### Task 10: Audit log page

**Files:**
- Modify: `core/pages/staff.py` (add `_audit_qs(request)` and `audit_log`), `core/urls.py`, `templates/admin/base_admin.html` (nav item "Audit Log" under MANAGEMENT, icon name `history`)
- Create: `templates/admin/audit.html`
- Test: `core/tests/test_staff_pages.py`

**Interfaces:**
- Produces `GET /admin-dashboard/audit/` named `staff_audit`, 25 rows per page via the existing `_page` and `admin/partials/pager.html`. Filters: `q` (matches `target_id` or the actor's email, case-insensitive), `action` (exact, chosen from the distinct actions present), `from` / `to` through `_dated(request, qs, "created_at")` (Task 8). Newest first. Columns: When, Who (`actor.email` or `System`), Action (underscores shown as spaces), Target (`{target_type} {target_id}`), Details (`key: value` pairs joined by `, `, cut at 80 characters). `_audit_qs(request)` is also what Task 9's `audit` export uses. Visible to every staff account (Q-A3 default).

- [ ] **Step 1: Write the failing tests:** `test_audit_page_lists_actions_newest_first` (approve then reject two requests; the later action is listed first and the actor's email is shown); `test_audit_filters` (by `action`, by `q` matching an actor email, by `from`/`to`); `test_audit_shows_system_for_actions_without_an_actor` (an expired request); `test_audit_needs_staff`.
- [ ] **Step 2: Run** them. Expected: FAIL.
- [ ] **Step 3: Implement** the view, template and nav item; add the page to `STAFF_PAGES` in `test_staff_pages.py` so the sidebar-number test covers it.
- [ ] **Step 4: Run** the full suite. Expected: OK.
- [ ] **Step 5: Commit**
  ```bash
  git add core/pages/staff.py core/urls.py templates/admin core/tests/test_staff_pages.py
  git commit -m "feat(admin): audit log page"
  ```

---

## Part 4: Analytics that answer questions

### Task 11: Repeat late returners replace the risk score; the forecast waits for data

**Files:**
- Modify: `core/logic/analytics.py` (delete `PRIOR_LATE`, `PRIOR_WEIGHT`, `risk_score`, `risk_level`, `overdue_risk`; add `repeat_late_returners`; set `MIN_WEEKS_FOR_FORECAST = 12`; trim the module docstring's "Overdue risk" paragraph), `templates/admin/dashboard.html` (Trends zone)
- Test: `core/tests/test_analytics.py` (replace the three risk tests at about lines 147 to 177; adjust the forecast and outlook tests at about lines 76 to 125 whose history is shorter than 12 weeks)

**Interfaces:**
- Produces `repeat_late_returners(days=180, min_late=2, limit=8, now=None) -> list[dict]`, each `{"user": User, "returned": int, "late": int, "active": int}` (`active` = their borrowings out now). A return is late when `returned_at > due_at`; only returns with `returned_at` in the window count. Sorted by `late` descending, then `user.last_name`.
- `user_return_records` and `user_record` stay (the user dashboard uses them).
- Dashboard Trends panel "Repeat late returners": per row avatar, name linking to `staff_user_detail`, `Late {late} of {returned} returns`, `{active} out now`; empty text `No one has returned late more than once.`

- [ ] **Step 1: Write the failing tests:** `test_repeat_late_returners_lists_people_with_two_or_more_late_returns` (3 late of 4: listed with `late == 3`, `returned == 4`); `test_one_late_return_is_not_listed`; `test_late_returns_outside_the_window_are_ignored`; `test_forecast_waits_for_twelve_weeks` (with at least 5 pickups, 11 complete weeks of history gives `has_forecast is False` and 12 weeks gives `True`); remove the three risk tests.
- [ ] **Step 2: Run** `RUN manage.py test core.tests.test_analytics`. Expected: FAIL.
- [ ] **Step 3: Implement** the changes. Update the other forecast and outlook tests by lengthening their history to 12 weeks where they expect a forecast.
- [ ] **Step 4: Run** the full suite. Expected: OK. `grep -rn "overdue_risk\|risk_score\|risk_level" core templates` prints nothing.
- [ ] **Step 5: Commit**
  ```bash
  git add core/logic/analytics.py templates/admin/dashboard.html core/tests/test_analytics.py
  git commit -m "feat(analytics): repeat late returners replace the risk score; forecast waits for 12 weeks"
  ```

### Task 12: Unmet demand, waiting times, no-shows, idle items, reasons, repairs

**Files:**
- Modify: `core/logic/analytics.py` (add the six functions; import `ItemSubscription` and `Reason` from `..models`), `core/pages/staff.py` (`dashboard` context), `templates/admin/dashboard.html` (Trends zone)
- Test: `core/tests/test_analytics.py`

**Interfaces (all take `now=None`):**
- `unmet_demand(limit=8, now=None) -> list[{"item": Item, "waiting": int}]`: active items with at least one un-notified subscription, most waiting first.
- `approval_wait(days=30, now=None) -> {"pending": int, "oldest_hours": int | None, "average_hours": float | None, "approved": int}`: average of `approved_at - created_at` for requests approved in the window (approvals only; rejections have no timestamp), rounded to 1 decimal.
- `no_show_rate(days=90, now=None) -> {"reserved": int, "picked_up": int, "not_picked_up": int, "rate": int | None}`: among requests with an `approval_id` and `approved_at` in the window, `picked_up` are `FULFILLED`, `not_picked_up` are `CANCELED` (the user, an admin or the expiry job), `reserved` is their total including still-open ones, and `rate = round(not_picked_up / (picked_up + not_picked_up) * 100)` or `None` when that denominator is 0.
- `idle_items(days=90, limit=8, now=None) -> list[Item]`: active items added before the window with no pickup in it, by name.
- `reason_mix(days=90, now=None) -> list[{"label": str, "count": int, "pct": int}]`: requests created in the window grouped by `Reason` (labels from `Reason.choices`), most first, `pct` of the total.
- `repair_rate(days=180, now=None) -> {"returns": int, "with_repairs": int, "units": int, "rate": int | None}`: returned borrowings in the window whose `return_condition != ""`; `with_repairs` those with `repair_qty > 0`; `units` the sum of `repair_qty`; blank-condition rows are excluded everywhere.
- Dashboard context gains `demand`, `wait`, `noshow`, `idle`, `reasons`, `repairs`. Trends panels (exact titles): "Service levels" (three plain-English lines: `Requests wait {average_hours} h on average to be approved (oldest waiting: {oldest_hours} h)`, `{rate}% of reservations are not picked up`, `{rate}% of returns need repairs`; each shows `Not enough data yet` when its number is `None`), "Unmet demand" (`{item}: {waiting} waiting`), "Idle items" (`{item} · {total_qty} units`), "Why people borrow" (horizontal bars using the existing `hbars` markup), each with a plain empty state.

- [ ] **Step 1: Write the failing tests** (one per function, plus an empty-database test):
  - `test_unmet_demand_counts_only_unnotified_subscribers`.
  - `test_approval_wait_averages_approvals_and_finds_the_oldest_pending` (approved after 2 h and 4 h gives `average_hours == 3.0`; a pending request 30 h old gives `oldest_hours == 30`).
  - `test_no_show_rate` (3 picked up, 1 canceled after approval, 1 still approved gives `rate == 25`, `reserved == 5`).
  - `test_idle_items_ignores_new_and_recently_borrowed_items`.
  - `test_reason_mix_percentages` (3 class activity, 1 other gives 75 and 25).
  - `test_repair_rate_ignores_blank_conditions` (needs Task 4).
  - `test_every_measure_works_on_an_empty_database` (all return empty values and `None` rates, no exception).
- [ ] **Step 2: Run** them. Expected: FAIL.
- [ ] **Step 3: Implement** the functions with aggregate queries (no per-row query loops), then the context and panels.
- [ ] **Step 4: Run** the full suite. Expected: OK. Verify in the browser that the dashboard loads empty (new install) without errors.
- [ ] **Step 5: Commit**
  ```bash
  git add core/logic/analytics.py core/pages/staff.py templates/admin/dashboard.html core/tests/test_analytics.py
  git commit -m "feat(analytics): unmet demand, waiting times, no-shows, idle items, reasons, repairs"
  ```

### Task 13: The demo seed fills the new panels

**Files:**
- Modify: `core/management/commands/seed_demo_analytics.py` (currently untracked work in progress: read it first and commit it before editing), `core/tests/test_seed_demo_analytics.py`

**Interfaces:** the command's existing options and its rule that it creates no `Notification` or `Delivery` rows stay unchanged.

- [ ] **Step 1: Read the command and its test**, then write the failing test `test_seed_fills_the_new_panels`: after one run, `analytics.unmet_demand()` is not empty, `analytics.no_show_rate()["not_picked_up"] > 0`, `analytics.repair_rate()["returns"] > 0`, `analytics.approval_wait()["pending"] >= 1`, and `analytics.reason_mix()` is not empty.
- [ ] **Step 2: Run** it. Expected: FAIL.
- [ ] **Step 3: Extend the command** so the demo history also contains: at least 3 un-notified subscriptions across 2 items (by demo borrowers); 4 reservations approved then canceled before pickup (`approval_id` set, status canceled); 2 pending requests aged 5 and 30 hours; `return_condition` and `repair_qty` on about 15% of returned demo borrowings. `--reset` must still remove only what the command created (requests tagged `details="demo-history"` and the subscriptions of the demo borrowers).
- [ ] **Step 4: Run** the full suite twice in a row. Expected: OK, and the second command run adds no rows.
- [ ] **Step 5: Commit**
  ```bash
  git add core/management/commands/seed_demo_analytics.py core/tests/test_seed_demo_analytics.py
  git commit -m "feat(demo): demo history fills the new analytics panels"
  ```

---

## Part 5: Docs and final check

### Task 14: Docs and a full admin walk-through

**Files:**
- Modify: `README.md` ("Admin interface" section: one dashboard, audit log, exports, date filters; the test count), `docs/` (note the new `0009` migration where the database is described)

- [ ] **Step 1: Update the docs** to match what now exists (no Analytics menu, the audit log, CSV export, date filters, partial-damage returns, the 12-week forecast rule).
- [ ] **Step 2: Final checks:** `RUN manage.py check`, `RUN manage.py makemigrations core --check` (expected: no changes), `RUN manage.py test` (expected: OK), `node --test jstests/` (expected: OK).
- [ ] **Step 3: Click through every admin page** on the throwaway database (`reuse_adminside_check`, `seed_demo` plus `seed_demo_analytics`) at 1280 px and 390 px: dashboard, requests (approve with context, reject, pickup, cancel), borrowings (reminder, partial-damage return), returns, items, users, audit log, one CSV download. The browser console shows no errors and no failed `/static/` request. At 390 px each table page returns `{ sideways: false, hiddenActions: 0 }` from the check in the user plan's Task 5.
- [ ] **Step 4: Read the server log:** `grep -nE "Traceback| 500 | 404 " <log>` prints nothing.
- [ ] **Step 5: Clean up:** stop the server, drop the throwaway database, delete any `.playwright-mcp/` folder left in the project, and confirm `git status` shows only intended files.
- [ ] **Step 6: Commit**
  ```bash
  git add README.md docs
  git commit -m "docs: admin dashboard, audit log, exports"
  ```

---

## Not planned (on purpose)

- Approve and reject buttons inside the dashboard queue (the tables already do it; see C6).
- Sortable columns and bulk actions: no demand shown yet; revisit when lists grow.
- A predicted "risk" score per person: replaced by facts (Task 11).
- Splitting "no-show" into user-canceled versus expired: the data would need a reason on cancellation; Task 12 reports them together and says so.
- Admin roles beyond staff and superuser, scheduled email reports, PDF export.
- A fallback for a single administrator handling their own request (Q-A4): decide first.
