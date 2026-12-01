# Unified Admin Dashboard Implementation Plan

**Goal:** Merge the admin Dashboard and Analytics pages into one compact Dashboard, with a period dropdown (Today, Weekly, Monthly, Yearly, Custom range), user and resource analytics, recent activity, pending actions, and a weekly report (CSV and A4 landscape print page).

**Architecture:** Keep the existing layers. Queries go in `core/logic/analytics.py`, the view stays thin in `core/pages/staff.py`, the page is a server-rendered template, and one new script draws the charts from data the server puts in the page. No new libraries and no database changes.

**Visual reference:** `docs/superpowers/mockups/dashboard-sketch.html` (open it in a browser). It is the layout, chart types, labels and hover text the user approved. Its numbers are samples.

**This plan replaces Task 2 of** `2026-11-30-admin-side-improvements.md` (its merge step). That plan's other tasks are untouched.

---

## Decisions (agreed with the user)

- Admin sidebar: remove "Analytics". Keep Dashboard and all other items, including Notifications. `/admin-dashboard/analytics/` redirects to the Dashboard.
- Six KPI cards: Total Users, Available Resources, Pending Requests, Ready for Pick-up, Active Borrowings, Overdue Returns. They always show the current state and ignore the dropdown.
- Dropdown sets the time unit of every chart below it:

| Option | Shows | Range |
|---|---|---|
| Today (default) | by hour | midnight to the current hour |
| Weekly | by day | last 7 days |
| Monthly | by week | last 30 days |
| Yearly | by month | from the first recorded month, at most 12 months |
| Custom range | detected from the days picked | see below |

- Custom range detection: 1 day = by hour; 2 to 31 = by day; 32 to 120 = by week; 121 to 366 = by month; over 366 = warning "Choose a range of one year or less" and the page shows Today instead. End before start, or a start in the future, shows a warning too. An end date after today is cut back to today.
- Charts show only data that exists. No "not enough data" notes.
- Hovering any chart shows what is under the cursor.
- Weekly report is Monday to Sunday, defaults to the last complete week, and never follows the dropdown. No monthly report.

## My calls (change any of these before we start)

- "Weekly" in the dropdown is the last 7 days, not the current Monday-to-Sunday week.
- Total Users counts non-admin accounts (`is_staff=False`), active or not.
- Available Resources counts units, with the number of items shown under it.
- Rejections are dated by the request's `updated_at` (a rejected request is never edited again), so no schema change is needed.
- Print PDF opens an A4-landscape print page and the browser's "Save as PDF" makes the file. No PDF library.
- "Most Borrowed Items" and "Return Times" are replaced by "Most requested resources" and "Return punctuality", which follow the dropdown. Their old functions (`top_items`, `return_histogram`) stay in `analytics.py` unchanged and tested, but the Dashboard no longer shows them.
- Forecast, Stock Outlook and Overdue Risk stay as they are, in a row at the bottom, on their own fixed windows.

## Page layout (top to bottom)

1. Header with Add Resource, and the period dropdown (date fields appear for Custom range). Notice line for the detected unit or a warning.
2. Six KPI cards.
3. Requests over time (line) | Request status (donut).
4. Returned items over time (stacked columns) | Return punctuality (ring and days-late rows).
5. User growth (area) with users by type strip | Resources by category strip with most requested resources.
6. Busiest weekdays (heat strip, last 30 days) | Most active users.
7. Pending requests (oldest first, 5) | Overdue returns (5).
8. Recent activity (latest 8) | Weekly report (Download CSV, Print PDF).
9. Demand forecast | Stock outlook. Then Overdue risk.

Every chart has a title, a vertical label, a horizontal label and a hover tip, as in the sketch.

## Files

- Modify: `core/logic/analytics.py`, `core/pages/staff.py`, `core/urls.py`, `templates/admin/dashboard.html` (rewrite), `templates/admin/base_admin.html`, `static/css/style.css`, `static/js/admin/charts.js` (delete the unused donut block).
- Create: `static/js/admin/dashboard.js`, `templates/admin/report.html`.
- Delete: `templates/admin/analytics.html`.
- Tests: `core/tests/test_analytics.py`, `core/tests/test_staff_pages.py`, `core/tests/test_structure.py`.
- Docs: `docs/DESIGN_INTEGRATION.md`.
- No migrations.

---

## Task 1: Period logic

**Files:** `core/logic/analytics.py`, `core/tests/test_analytics.py`

- [ ] Write failing tests for `resolve_period(key, start, end, now)`:
  - each preset gives the right unit and bucket count (today by hour, weekly 7 days, monthly 5 weeks, yearly months);
  - custom ranges of 1, 2, 31, 32, 120, 121, 366 days pick hour, day, day, week, week, month, month;
  - 367 days, end before start and a future start give a warning and fall back to Today;
  - an end date after today is cut to today;
  - yearly starts at the first recorded month and never goes past 12 months.
- [ ] Implement `resolve_period`. It returns the unit, the start and end, the list of buckets (start, end, label), the title text (for example "last 7 days, by day"), the x-axis label and the notice.
- [ ] Add a small `_counts(values, period)` that puts datetimes into buckets.
- [ ] Run the analytics tests.

## Task 2: Dashboard numbers

**Files:** `core/logic/analytics.py`, `core/tests/test_analytics.py`

- [ ] Write failing tests that only count rows inside the period, exclude admin accounts, and return zeros (not errors) on an empty database.
- [ ] Add, each taking the resolved period:
  - `period_series`: requested (`created_at`), approved (`approved_at`), rejected (rejected status, `updated_at`), returned on time and late (`returned_at` against `due_at`), and total users over time.
  - `status_counts`: requests created in the period, by status.
  - `punctuality`: on time, and late by 1 day, 2 to 3 days, 4 or more (reuse `days_late`).
  - `top_requested` (5 items) and `active_users` (5 borrowers, by pickups).
- [ ] Add the fixed blocks: `kpis(now)`, `user_types()`, `category_units()`, `weekday_pickups(now)` (last 30 days), `recent_activity(limit=8)` (new users, new items, requests, approvals, rejections, returns, newest first).
- [ ] Reuse the existing `demand_trend`, `stock_outlook`, `overdue_risk`, and the overdue and pending queries already in the view.
- [ ] Run the analytics tests.

## Task 3: Weekly report

**Files:** `core/logic/analytics.py`, `core/pages/staff.py`, `core/urls.py`, `templates/admin/report.html`, `core/tests/test_analytics.py`, `core/tests/test_staff_pages.py`

- [ ] Write failing tests: staff only; default is the last complete Monday to Sunday week; `?week=YYYY-MM-DD` uses that date's Monday; CSV starts with a byte-order mark, neutralises cells starting with `=`, `+`, `-` or `@`, and writes an `export_csv` audit log row.
- [ ] Add `weekly_report(week_start)`: totals (requested, approved, rejected, picked up, returned on time and late, new users, new resources) with last week's totals beside them, a day-by-day table, top requested items, most active borrowers with late returns, and items overdue now.
- [ ] Add views and URLs: `/admin-dashboard/report/` (print page) and `/admin-dashboard/report/csv/`.
- [ ] `report.html` is a standalone page with `@page { size: A4 landscape; margin: 10mm }`, a Print button that is hidden when printing, and compact tables.
- [ ] Run the tests.

## Task 4: Merge the pages

**Files:** `core/pages/staff.py`, `core/urls.py`, `templates/admin/base_admin.html`, `templates/admin/analytics.html` (delete)

- [ ] The `dashboard` view reads `period`, `from` and `to` from the query string, calls Task 1 and 2, and passes the chart data to the template as JSON.
- [ ] Delete `analytics_page`. Make `staff_analytics` a `RedirectView` to `staff_dashboard` (temporary, keeps the query string).
- [ ] Remove the Analytics item from the sidebar. Check no other link or test mentions the old page.

## Task 5: Page, styles and charts

**Files:** `templates/admin/dashboard.html`, `static/css/style.css`, `static/js/admin/dashboard.js`, `static/js/admin/charts.js`

- [ ] Rewrite `dashboard.html` to the layout above. Keep the existing forecast, stock outlook and overdue risk markup (moved from `analytics.html`).
- [ ] The period form sends a GET. The dropdown submits on change; choosing Custom range shows two date fields and submits when both are set. A visible Apply button is the fallback without JavaScript.
- [ ] Port the chart code from the sketch into `dashboard.js` (line, area, stacked columns, donut, ring, labels, hover tips), using the REUSE maroon palette. Strips and bar lists are plain HTML rendered by the server.
- [ ] Add compact styles to `style.css` (six-card KPI row, two-column rows, small gaps). Below 950 px the KPI row becomes 3 columns, and below 650 px rows stack and KPIs become 2 columns.
- [ ] Delete the unused donut block from `charts.js`. Keep its line chart (the forecast uses it).

## Task 6: Existing tests and docs

- [ ] `test_analytics.py`: replace `AnalyticsPageTests` with `DashboardTests` (staff sees the page, others are redirected, the old URL redirects, key panels and the six cards appear, "Analytics" is not in the sidebar).
- [ ] `test_staff_pages.py` and `test_structure.py`: remove `/admin-dashboard/analytics/` from the page lists.
- [ ] Update `docs/DESIGN_INTEGRATION.md` to describe the one Dashboard.
- [ ] Run the full suite from Git Bash with the live keys blanked (see the project note), until it passes.

## Task 7: Check it in the browser

On a throwaway database with demo data (`seed_demo_analytics`), as an admin, at 1280 px and 390 px:

- [ ] No Analytics item in the sidebar. The old URL lands on the Dashboard.
- [ ] Six cards match the lists they link to.
- [ ] Each dropdown option changes the unit and the numbers. Custom range detects hour, day, week and month, and warns over a year, with an end before the start, and with a future start.
- [ ] Hover tips show on every chart. Axis labels are present.
- [ ] Recent activity and pending lists match the real records.
- [ ] Weekly CSV downloads and opens in Excel with accents intact. The print page previews as A4 landscape.
- [ ] No console errors. Every other admin page still opens.

## Not in this plan

Monthly reports, a PDF library, KPI change arrows, the Notifications page, and anything on the user side.
