# Analytics Demo Data Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** One command fills a database with 12 weeks of believable borrowing history so every panel on the admin Analytics tab (`/admin-dashboard/analytics/`) has something to show, then walk the tab live.

**Architecture:** A new management command `seed_demo_analytics` writes `BorrowRequest` + `Borrowing` rows straight to the tables (the same way `core/tests/test_analytics.py::borrow` does), with a fixed random seed so every run looks the same. Demo rows are tagged `details="demo-history"` so the command can skip, or remove, only its own rows. `seed_demo` stays untouched and is called first for items.

**Tech Stack:** Django management command, Django `TestCase`, existing `core.logic.analytics`.

**Spec:** None written. The request was "demo for the analytics tab in the admin" (conversation 2026-11-29). Reads: `core/logic/analytics.py`, `core/pages/staff.py:77`. Panel thresholds below come from `analytics.py`.

## Global Constraints

- No new dependencies. No changes to `analytics.py`, views or templates.
- Run tests and the server from Git Bash with live keys blanked: `env TEXTBEE_API_KEY= EMAILJS_SERVICE_ID= AWS_ACCESS_KEY_ID= AWS_SECRET_ACCESS_KEY= .venv/Scripts/python.exe manage.py ...` (run from `reuse/`). PowerShell cannot do this.
- Click-through uses a throwaway PostgreSQL database, never the real `reuse` database.
- The command must not create `Notification` or `Delivery` rows, so it can never trigger SMS or email.
- Existing Python tests keep passing.

## Review Focus

1. Run twice: the second run adds no rows.
2. Real (non-demo) borrowings already in the database: `--reset` deletes only `details="demo-history"` rows and their borrowings.
3. Empty database (no items yet): the command seeds items itself via `call_command("seed_demo")`.
4. Active loans must raise `Item.borrowed_qty`, or the dashboard's "available units" is wrong while the demo is shown.
5. Run on a Monday morning (current week empty): history still ends at the last complete week, so panels still fill.

## File Structure

- Create: `reuse/core/management/commands/seed_demo_analytics.py` (the command and its data rules)
- Create: `reuse/core/tests/test_seed_demo_analytics.py`

### Task 1: `seed_demo_analytics` command

**Files:**
- Create: `core/management/commands/seed_demo_analytics.py`
- Test: `core/tests/test_seed_demo_analytics.py`

**Interfaces:**
- Consumes: `analytics.demand_trend(now)`, `stock_outlook(now)`, `top_items(now=now)`, `return_histogram(now=now)`, `overdue_risk(now=now)`; `next_public_id("R"|"B")`; `call_command("seed_demo")` (creates items incl. "Projector" total 4 and "Extension Cord" total 8).
- Produces: `python manage.py seed_demo_analytics [--reset]`. `--reset` removes demo rows, then re-seeds. A second run without `--reset` prints "already seeded" and changes nothing.

Data rules (what each panel needs):

| Panel | Rule in `analytics.py` | What the seed must produce |
|---|---|---|
| Demand forecast | ≥4 complete weeks and ≥5 pickups | 12 complete weeks, pickups rising from about 3 to 9 a week |
| Stock-out warning | item with ≥3 loans and load ≥0.8 (units per week × loan weeks ÷ usable) | Projector: 2–3 units per loan, 5–7 day loans, rising, so `level == "short"` |
| Top items | last 90 days | spread over at least 5 items, Projector first |
| Return times | returned in last 180 days | every one of the five buckets non-empty |
| Overdue risk | active, not yet due, borrower with a late record | one habitual-late borrower (returned 4 of 5 late) holding an active loan due in 2–3 days |
| Still overdue | active and past due | 2 active loans past due |

Borrowers: five users `demoN@g.batstate-u.edu.ph` (N = 1..5), mobile `+63917555{N:04d}`, password `Demo@1234`, `is_email_verified=True`, created with `get_or_create`. Use `random.Random(42)`; pick-up times fall on weekdays between 08:00 and 17:00 local.

- [ ] **Step 1: Write the failing tests** in `test_seed_demo_analytics.py` (class `SeedDemoAnalyticsTests(TestCase)`, each test starts from an empty DB and calls `call_command("seed_demo_analytics")`):
  - `test_forecast_panel_fills`: `analytics.demand_trend(now)["has_forecast"]` is True and `weeks == 12`.
  - `test_projector_is_flagged_short`: `[o for o in analytics.stock_outlook(now) if o["item"].name == "Projector"][0]["level"] == "short"`.
  - `test_top_items_led_by_projector`: `len(top) >= 5` and `top[0]["name"] == "Projector"`.
  - `test_every_return_bucket_has_data`: all five `return_histogram(now=now)["buckets"][i]["count"] > 0` and `still_overdue >= 2`.
  - `test_risk_panel_has_a_high_risk_borrower`: some entry in `overdue_risk(now=now)` has `level == "high"`.
  - `test_active_loans_raise_borrowed_qty`: for every item, `item.borrowed_qty` equals the sum of its active `Borrowing.quantity`.
  - `test_second_run_adds_nothing`: row counts of `BorrowRequest` and `Borrowing` are equal after run 1 and run 2.
  - `test_reset_keeps_real_rows`: create one non-demo `Borrowing` first (use the `borrow` helper pattern from `test_analytics.py`), run with `--reset`, assert it still exists and demo counts match run 1.
  - `test_creates_no_notifications`: `Notification.objects.count() == 0` and `Delivery.objects.count() == 0`.
  - Use `now = timezone.now()` read after the command runs.

- [ ] **Step 2: Run to verify they fail**

  Run: `env TEXTBEE_API_KEY= EMAILJS_SERVICE_ID= AWS_ACCESS_KEY_ID= AWS_SECRET_ACCESS_KEY= .venv/Scripts/python.exe manage.py test core.tests.test_seed_demo_analytics -v 2`
  Expected: errors with "Unknown command: 'seed_demo_analytics'".

- [ ] **Step 3: Implement `class Command(BaseCommand)` in `seed_demo_analytics.py`** with `add_arguments` (`--reset`) and `handle`. Flow: `call_command("seed_demo")`; if `--reset`, delete demo `Borrowing` rows first, then demo `BorrowRequest` rows (PROTECT FK), and zero `borrowed_qty` contributions by recomputing; if demo rows exist, print "already seeded" and return; build the history per the table above inside `transaction.atomic()`; finally set each touched item's `borrowed_qty` to its active loan total with `Item.objects.filter(pk=...).update(...)` (raise `total_qty` for an item if active loans would exceed it). Write rows directly, as the test helper does: request `status=FULFILLED`, borrowing `RETURNED` or `ACTIVE`.

- [ ] **Step 4: Run to verify they pass** (same command as Step 2). Expected: all pass. If a threshold test fails, change the seed volumes, not the tests.

- [ ] **Step 5: Run the existing analytics tests**

  Run: `env TEXTBEE_API_KEY= EMAILJS_SERVICE_ID= AWS_ACCESS_KEY_ID= AWS_SECRET_ACCESS_KEY= .venv/Scripts/python.exe manage.py test core.tests.test_analytics core.tests.test_seed_demo_analytics`
  Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add core/management/commands/seed_demo_analytics.py core/tests/test_seed_demo_analytics.py
git commit -m "feat: seed_demo_analytics command for the Analytics tab demo"
```

(The project folder is not currently a git repository, so skip the commit if `git status` fails and say so.)

### Task 2: Live walkthrough

**Files:** none changed (add a `.claude/launch.json` entry only if none exists).

**Interfaces:**
- Consumes: Task 1's command.
- Produces: screenshots of each Analytics panel, plus the demo login line.

- [ ] **Step 1: Make a throwaway database** (`CREATE DATABASE reuse_demo`), point `DATABASE_URL`-style settings at it for this run only, then `manage.py migrate`.
- [ ] **Step 2: Create staff and demo data**: `REUSE_ADMIN_PASSWORD=<strong password> manage.py create_reuse_admin`, then `manage.py seed_demo_analytics`. Do not print the admin password in chat.
- [ ] **Step 3: Start the server** with `preview_start` (live keys blanked), sign in as the admin, open `/admin-dashboard/analytics/`.
- [ ] **Step 4: Check each panel** with `read_page`: forecast summary text starts with "Expect about"; Stock outlook lists Projector as short; Top items shows 5+ rows; Return times shows 5 non-empty buckets; Overdue risk shows at least one High row. Take one screenshot per panel.
- [ ] **Step 5: Tear down**: stop the server, drop `reuse_demo`.

## Self-Review

- Coverage: each of the five analytics panels maps to a row in the data table and a test. The dashboard's `trend` card reuses `demand_trend`, so it fills too.
- Types: only names defined in `analytics.py` and `models` are used.
- Left to the builder: exact volumes per week (Task 1 Step 4 says tune volumes, not tests).
- Not checked: how the page looks on a phone; Chart rendering is judged only through the screenshots in Task 2.
