# Admin Records Pages (Audit Logs, Sent Messages) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add two read-only pages, Audit Logs and Sent Messages, to the REUSE admin dashboard so admins never need Django's `/admin/` to see them.

**Architecture:** Two new staff views in `core/pages/staff.py` that follow the existing list pattern (`_ctx`, `_page`, `?q=` search, `admin/partials/pager.html`), two templates in `templates/admin/` modelled on `returns.html`, two URLs in `core/urls.py`, and a new RECORDS group in the admin sidebar. They read the existing `AuditLog`, `Notification` and `Delivery` tables; no model or migration changes.

**Tech Stack:** Django 5.2, PostgreSQL, Django templates, existing `static/css/style.css`.

**Spec:** `docs/superpowers/specs/2026-12-01-admin-records-pages-design.md`

## Global Constraints

- No change to any existing tab, page, rule or URL, including Profile / Password. Only additions.
- No change to `core/admin.py`, models or migrations.
- Both pages are read-only (no forms that post) and staff-only (`@staff_member_required(login_url="login")`).
- Sidebar labels exactly: heading `RECORDS`; links `Audit Logs` and `Sent Messages`.
- URLs exactly: `admin-dashboard/audit-logs/` named `staff_audit_logs`; `admin-dashboard/sent-messages/` named `staff_sent_messages`.
- Newest first, 25 rows per page (reuse `_page`).
- Run tests from Git Bash in `reuse/` with live keys blanked: `env TEXTBEE_API_KEY= EMAILJS_SERVICE_ID= AWS_ACCESS_KEY_ID= AWS_SECRET_ACCESS_KEY= EMAIL_HOST= .venv/Scripts/python.exe manage.py test <label>`.
- **Commits:** `core/pages/staff.py`, `core/urls.py`, `templates/admin/base_admin.html`, `core/tests/test_staff_pages.py` and `core/tests/test_structure.py` already hold the user's uncommitted work. Do not run the commit steps until the user has committed that work or says to; ask first.

## Review Focus

- An audit row whose actor was deleted (`actor` is NULL) must show "System", not crash. Test in Task 1.
- An audit row with empty `details` (`{}`) must render an empty cell. Test in Task 1.
- `?page=abc` or `?area=nonsense` must still return 200 and show a real page. Test in Task 1.
- A notification created before deliveries were tracked (no `Delivery` rows) must show "–" badges. Test in Task 2.
- A message containing HTML must be shown escaped, never rendered. Test in Task 2.

---

### Task 1: Audit Logs page and the RECORDS sidebar group

**Files:**
- Modify: `core/pages/staff.py` (add `AUDIT_AREAS` and `audit_logs` after `return_management`; add `AuditLog` to the `..models` import)
- Modify: `core/urls.py` (one `path` after `staff_returns`)
- Create: `templates/admin/audit_logs.html`
- Modify: `templates/admin/base_admin.html` (new `RECORDS` navgroup between MANAGEMENT and ACCOUNT)
- Test: `core/tests/test_staff_pages.py` (new class `AuditLogsPageTests`; add the URL to `STAFF_PAGES`)
- Test: `core/tests/test_structure.py` (add the URL to the list in `test_staff_dashboard_pages`)

**Interfaces:**
- Consumes: `_ctx(request, title, **extra)`, `_page(request, rows)`, `_name_matches(q, prefix)` from `core/pages/staff.py`.
- Produces: view `audit_logs(request) -> HttpResponse`; URL name `staff_audit_logs`; constant `AUDIT_AREAS = [("BorrowRequest", "Requests"), ("Borrowing", "Borrowings"), ("Item", "Items"), ("User", "Accounts")]`; template context `logs` (page), `page_obj`, `q`, `area`, `areas`. Each row in `logs` carries `label` (plain words). Task 2 adds its link into the RECORDS group created here.

- [ ] **Step 1: Write the failing tests**

Add `"/admin-dashboard/audit-logs/"` to `STAFF_PAGES`, and this class:

```python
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
```

In `test_structure.py`, add `"/admin-dashboard/audit-logs/"` to the `assertOpens` list of `test_staff_dashboard_pages`.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `... manage.py test core.tests.test_staff_pages.AuditLogsPageTests core.tests.test_staff_pages.SidebarNumberTests`
Expected: FAIL with 404 for `/admin-dashboard/audit-logs/`.

- [ ] **Step 3: Implement `audit_logs(request)` in `core/pages/staff.py`**

`@staff_member_required(login_url="login")`. Read `q` and `area` from `request.GET` like `requests_list` does. Base query `AuditLog.objects.select_related("actor")` (model ordering is already newest first). If `q`: filter `Q(target_id__icontains=q) | Q(actor__email__icontains=q) | _name_matches(q, "actor__")`. If `area` is one of the `AUDIT_AREAS` keys: filter `target_type=area`; any other value is ignored. Paginate with `_page`, then set `log.label = log.action.replace("_", " ").capitalize()` on each row of the page. Render `admin/audit_logs.html` with `_ctx(request, "Audit Logs", logs=page, page_obj=page, q=q, area=area, areas=AUDIT_AREAS)`.

Add to `core/urls.py`: `path("admin-dashboard/audit-logs/", staff_pages.audit_logs, name="staff_audit_logs"),`.

- [ ] **Step 4: Create `templates/admin/audit_logs.html`**

Copy the structure of `templates/admin/returns.html`: title, crumb and page title `Audit Logs`; subtitle "Who did what in REUSE, newest first."; a GET toolbar with the `q` search box (placeholder "Search record ID or person...") and an `area` select (`All areas` plus `areas`, keeping the selected one); a table with columns When, Who, Action, Record, Details; `{% include "admin/partials/pager.html" %}`. Cell contents:
- When: `{{ log.created_at|date:"M d, Y · g:i A" }}`
- Who: `<td>{% if log.actor %}{{ log.actor.full_name }}<small>{{ log.actor.email }}</small>{% else %}System{% endif %}</td>` (no spaces inside the `<td>`, the test matches `<td>System</td>`)
- Action: `{{ log.label }}`
- Record: `{{ log.target_type }}<small>{{ log.target_id }}</small>`
- Details: `{% for key, value in log.details.items %}{{ key }}: {{ value }}{% if not forloop.last %} · {% endif %}{% endfor %}`
- Empty row: `No audit log entries found.`

- [ ] **Step 5: Add the RECORDS group to `templates/admin/base_admin.html`**

Insert after the MANAGEMENT `navgroup` closing `</div>` and before the ACCOUNT group:

```html
<div class="navgroup">
  <div class="navlabel">RECORDS</div>
  <a class="navitem {% if url_name == 'staff_audit_logs' %}active{% endif %}" href="{% url 'staff_audit_logs' %}" title="Audit Logs"><span class="navicon">{% include "partials/icon.html" with name="history" %}</span><span class="txt">Audit Logs</span></a>
</div>
```

- [ ] **Step 6: Run the tests to verify they pass**

Run: `... manage.py test core.tests.test_staff_pages core.tests.test_structure`
Expected: all pass (OK).

- [ ] **Step 7: Commit (only after the user has committed their pending work; see Global Constraints)**

```bash
git add core/pages/staff.py core/urls.py templates/admin/audit_logs.html templates/admin/base_admin.html core/tests/test_staff_pages.py core/tests/test_structure.py
git commit -m "feat(admin): read-only Audit Logs page in the REUSE dashboard"
```

---

### Task 2: Sent Messages page

**Files:**
- Modify: `core/pages/staff.py` (add `sent_messages` after `audit_logs`; add `DeliveryStatus`, `Notification`, `NotificationType` to the `..models` import)
- Modify: `core/urls.py` (one `path` after `staff_audit_logs`)
- Create: `templates/admin/sent_messages.html`
- Modify: `templates/admin/base_admin.html` (second link in the RECORDS group)
- Test: `core/tests/test_staff_pages.py` (new class `SentMessagesPageTests`; add the URL to `STAFF_PAGES`; add `Delivery` to the `core.models` import)
- Test: `core/tests/test_structure.py` (add the URL to `test_staff_dashboard_pages`)

**Interfaces:**
- Consumes: the RECORDS group from Task 1; `_ctx`, `_page`, `_name_matches`.
- Produces: view `sent_messages(request) -> HttpResponse`; URL name `staff_sent_messages`; template context `notes` (page), `page_obj`, `q`, `type`, `types` (`NotificationType.choices`), `failed` (bool). Each row in `notes` carries `by_channel: dict[str, Delivery]` keyed `"web"`, `"email"`, `"sms"`.

- [ ] **Step 1: Write the failing tests**

Add `"/admin-dashboard/sent-messages/"` to `STAFF_PAGES`, and:

```python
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

    def test_message_without_delivery_rows_shows_dashes(self):
        Notification.objects.create(user=self.juan, type=NotificationType.DUE_SOON, message="Old reminder")
        page = self.client.get(self.URL)
        self.assertContains(page, "Old reminder")
        self.assertContains(page, "<td>–</td>", count=3)

    def test_staff_only_and_linked_in_the_sidebar(self):
        self.assertContains(self.client.get("/admin-dashboard/"), 'href="/admin-dashboard/sent-messages/"')
        self.client.force_login(self.juan)
        self.assertEqual(self.client.get(self.URL).status_code, 302)
```

In `test_structure.py`, add `"/admin-dashboard/sent-messages/"` to `test_staff_dashboard_pages`.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `... manage.py test core.tests.test_staff_pages.SentMessagesPageTests`
Expected: FAIL with 404 for `/admin-dashboard/sent-messages/`.

- [ ] **Step 3: Implement `sent_messages(request)` in `core/pages/staff.py`**

`@staff_member_required(login_url="login")`. Base query `Notification.objects.select_related("user").prefetch_related("deliveries")` (model ordering is newest first). If `q`: filter `Q(user__email__icontains=q) | _name_matches(q, "user__")`. If `type` is in `NotificationType.values`: filter `type=type`. If `request.GET.get("failed") == "1"`: filter `deliveries__status=DeliveryStatus.FAILED` then `.distinct()`. Paginate with `_page`, then set `note.by_channel = {d.channel: d for d in note.deliveries.all()}` on each row. Render `admin/sent_messages.html` with `_ctx(request, "Sent Messages", notes=page, page_obj=page, q=q, type=type, types=NotificationType.choices, failed=failed)`.

Add to `core/urls.py`: `path("admin-dashboard/sent-messages/", staff_pages.sent_messages, name="staff_sent_messages"),`.

- [ ] **Step 4: Create `templates/admin/sent_messages.html`**

Same structure as `audit_logs.html`: title, crumb and page title `Sent Messages`; subtitle "Notifications sent to borrowers, and whether each channel delivered."; a GET toolbar with `q` (placeholder "Search recipient..."), a `type` select (`All types` plus `types`), and a `failed` checkbox labelled "Failed only"; columns When, To, Type, Message, Web, Email, SMS; pager include; empty row `No messages found.` Message cell: `{{ note.message|truncatechars:140 }}`. Each channel cell, with its literal key (`web`, `email`, `sms`):

```html
<td>{% with d=note.by_channel.email %}{% if d %}<span class="status {% if d.status == 'failed' %}declined{% elif d.status == 'skipped' %}neutral{% elif d.status == 'pending' %}pending{% endif %}"{% if d.error %} title="{{ d.error }}"{% endif %}>{{ d.get_status_display }}</span>{% else %}–{% endif %}{% endwith %}</td>
```

No whitespace inside the `<td>`: the test matches `<td>–</td>` three times for a message with no delivery rows.

`sent` uses the plain green `.status` style.

- [ ] **Step 5: Add the second link to the RECORDS group in `templates/admin/base_admin.html`**

After the Audit Logs link:

```html
<a class="navitem {% if url_name == 'staff_sent_messages' %}active{% endif %}" href="{% url 'staff_sent_messages' %}" title="Sent Messages"><span class="navicon">{% include "partials/icon.html" with name="report" %}</span><span class="txt">Sent Messages</span></a>
```

- [ ] **Step 6: Run the tests to verify they pass, then the full suite**

Run: `... manage.py test core.tests.test_staff_pages core.tests.test_structure`
Expected: OK.
Run: `... manage.py test core`
Expected: OK with 336 + 9 new tests (345).

- [ ] **Step 7: Check both pages in a browser**

Open `/admin-dashboard/audit-logs/` and `/admin-dashboard/sent-messages/` as a staff user against a throwaway database (`DB_NAME=reuse_theme_check`, keys blanked). Confirm the sidebar shows RECORDS with both links, the active link highlights, and the tables, filters and pager match Returns & Records.

- [ ] **Step 8: Commit (only after the user has committed their pending work; see Global Constraints)**

```bash
git add core/pages/staff.py core/urls.py templates/admin/sent_messages.html templates/admin/base_admin.html core/tests/test_staff_pages.py core/tests/test_structure.py
git commit -m "feat(admin): read-only Sent Messages page in the REUSE dashboard"
```
