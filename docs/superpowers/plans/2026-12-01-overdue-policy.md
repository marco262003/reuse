# Overdue Policy Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A warning at 30 minutes late, a block and late mark at 60 minutes, partial returns, and separate hand-back and confirmation times.

**Architecture:**
- **Late mark:** a model property worked out from times, never stored.
- **Block:** a live check in `overdue_loan`.
- **Messages:** the existing `process_due_notifications` job sends both, deduped by `dedupe_key`.
- **Partial returns:** a `returned_qty` counter on `Borrowing`, plus a new `confirmed_at` timestamp.

**Tech Stack:** Django 5.2, PostgreSQL, plain JS.

**Spec:** `reuse/docs/superpowers/specs/2026-12-01-overdue-policy-design.md`

## Global Constraints
- `OVERDUE_WARNING_MINUTES = 30` and `OVERDUE_PENALTY_MINUTES = 60` go in `reuse_project/settings.py`, next to `PICKUP_GRACE_HOURS`.
- Warning text: `"{item} is overdue. Please return it within 30 minutes to avoid a borrowing block."`, with dedupe key `overdue:{pk}`.
- Penalty text: `"{item} is now 1 hour overdue. You can't request new items until it is returned and confirmed."`, with dedupe key `penalty:{pk}`.
- Both messages use `NotificationType.OVERDUE`. Don't change the choices.
- Time zone: Asia/Manila (already set). Form times are parsed as local time with `timezone.make_aware`.
- Run Python tests from Git Bash in `reuse/`:
  `env TEXTBEE_API_KEY= EMAILJS_SERVICE_ID= AWS_ACCESS_KEY_ID= AWS_SECRET_ACCESS_KEY= .venv/Scripts/python.exe manage.py test core`
- This isn't a git repo, so skip the commit steps.
- The user approved editing `core/logic/borrowing.py` in this session.

## Review Focus
1. **Two staff confirm the same partial return at once.** The stock must not go negative. Both paths lock with `select_for_update`. Pinned in Task 2: `test_confirm_more_than_out_is_refused`.
2. **A hand-back time typed in the future, or before pickup.** The confirmation is refused with a clear message. Pinned in Task 2.
3. **The job runs for the first time when a loan is already 61 or more minutes late.** Both messages go out, warning first, once each. Pinned in Task 3.
4. **A loan that was returned before this change.** No Late badge. Pinned in Task 1: `test_legacy_return_has_no_mark`.
5. **Availability while units are partly returned.** Only the units still out are counted. Pinned in Task 2: `test_partial_return_frees_units_for_booking`.

---

### Task 1: Model, settings, migration, late mark

**Files:**
- Modify: `core/models/borrowing.py` (`Borrowing`)
- Modify: `reuse_project/settings.py`
- Create: `core/migrations/0010_borrowing_partial_returns.py`
- Test: `core/tests/test_overdue_policy.py` (new). Import `make_user` and `borrow` from `core.tests.test_analytics`.

**Interfaces:**
- **Produces:**
  - `Borrowing.returned_qty`: `PositiveIntegerField(default=0)`.
  - `Borrowing.confirmed_at`: `DateTimeField(null=True, blank=True)`.
  - Property `Borrowing.units_out -> int`, equal to `quantity - returned_qty`.
  - Property `Borrowing.is_penalized -> bool`, with these rules:
    - A `RETURNED` row with `confirmed_at` empty (a return from before this change) gives False.
    - An `ACTIVE` row gives `now > due_at + OVERDUE_PENALTY_MINUTES`.
    - A `RETURNED` row gives `returned_at > due_at + OVERDUE_PENALTY_MINUTES`.

**Migration `0010`:**
- `AddField` for both fields.
- Then a `RunPython` step:
  - Set `returned_qty = quantity` on `RETURNED` rows.
  - For each `ACTIVE` row with `due_at < now - 60 min`, create a `Notification`. It has no `Delivery` rows, so it shows on the web only and never goes out by SMS or email. Its fields are: `user`, `borrowing`, `type="overdue"`, the penalty text, and `dedupe_key=f"penalty:{pk}"`. Use `get_or_create` on `(user, dedupe_key)`.
  - The reverse step does nothing.

- [ ] **Step 1: Write the failing tests** in the class `LateMarkTests`.
  - `test_active_marked_only_after_60_minutes`: due 59 minutes ago gives False; due 61 minutes ago gives True.
  - `test_returned_judged_by_handback_not_confirmation`: `returned_at = due + 45 min` and `confirmed_at = due + 90 min` give False; `returned_at = due + 61 min` gives True.
  - `test_legacy_return_has_no_mark`: `RETURNED`, `returned_at = due + 5 h`, `confirmed_at=None` gives False.
  - `test_units_out`: `quantity=3, returned_qty=2` gives `units_out == 1`.

- [ ] **Step 2: Run the tests and check they fail.**
  - Run: `... manage.py test core.tests.test_overdue_policy`
  - Expected: errors about unknown fields `returned_qty` and `confirmed_at`.

- [ ] **Step 3: Implement the fields, the two properties, the settings and the migration.**
  - Run `makemigrations core -n borrowing_partial_returns`, then add the `RunPython` step by hand.

- [ ] **Step 4: Run the full suite.**
  - Expected: all tests pass.

### Task 2: Borrowing rules: block, stock, partial confirm

**Files:**
- Modify: `core/logic/borrowing.py`
  - `overdue_loan`
  - `committed_units`
  - `confirm_return`
- Modify: `core/api/data.py` (`item_bookings`: use `units_out` instead of `quantity` for loans)
- Test: `core/tests/test_overdue_policy.py`, class `BlockAndReturnTests`

**Interfaces:**
- **Consumes:** from Task 1, `units_out`, `returned_qty` and `confirmed_at`.
- **Produces:**
  - `overdue_loan(user)` returns the oldest `ACTIVE` borrowing with `due_at < now - OVERDUE_PENALTY_MINUTES`, or `None`. The error messages in `create_request` and `approve_request` stay the same.
  - `confirm_return(borrowing_pk, actor, condition=None, repair_qty=0, quantity=None, returned_at=None) -> Borrowing`:
    - `quantity` defaults to `units_out`. A value below 1 or above `units_out` raises `ServiceError("Enter between 1 and {units_out} units.")`.
    - `returned_at` defaults to `timezone.now()`. A value after now raises `ServiceError("The hand-back time can't be in the future.")`. A value before `picked_up_at` raises `ServiceError("The hand-back time can't be before the pickup.")`.
    - Stock: `item.borrowed_qty -= quantity`, and `repair_qty` is capped at `quantity`.
    - Fields: `returned_qty += quantity`, `returned_at = max(stored, given)`, `confirmed_at = now`.
    - When `units_out == 0`: the status becomes `RETURNED` and a `return_id` is issued.
    - Audit details gain `quantity` and `handed_back`.
    - Notification text:
      - Last units: unchanged, `"Your return of {item} has been confirmed."`.
      - Partial: `"Your return of {quantity} × {item} has been confirmed. {units_out} still out."`
  - `committed_units` counts each active loan's `units_out`, not its `quantity`.

- [ ] **Step 1: Write the failing tests.**
  - `test_blocked_only_from_60_minutes`:
    - Loan due 59 minutes ago: `create_request` succeeds.
    - Due changed to 61 minutes ago: `create_request` raises "You have an overdue item".
    - `approve_request` on a pending request raises "has an overdue item".
  - `test_handback_at_45_confirmed_at_90_no_mark_and_unblocked`:
    - Loan due 90 minutes ago.
    - `confirm_return(..., returned_at=due + 45 min)`.
    - Expect `is_penalized` False, `create_request` succeeds, and `confirmed_at` after `returned_at`.
  - `test_partial_return_keeps_block_until_last_unit`:
    - 3 units, due 2 hours ago.
    - Confirm 2: status still `ACTIVE`, `returned_qty == 2`, `item.borrowed_qty == 1`, still blocked, the notification says "1 still out".
    - Confirm the rest: `RETURNED`, has a `return_id`, unblocked.
  - `test_confirm_more_than_out_is_refused`: after returning 2 of 3, confirming `quantity=2` raises "Enter between 1 and 1 units."
  - `test_handback_time_validated`: a time 1 minute in the future raises "can't be in the future"; a time before `picked_up_at` raises "before the pickup".
  - `test_partial_return_frees_units_for_booking`:
    - Item total 3, loan of 3 with a due time in the future, 2 returned.
    - `free_units(item, due - 1 h, due - 30 min) == 2`.
    - The bookings endpoint shows `quantity == 1`.

- [ ] **Step 2: Run the tests and check they fail.**
  - Run: `... manage.py test core.tests.test_overdue_policy.BlockAndReturnTests`
  - Expected: failures on the 59-minute block and the unexpected `quantity` keyword.

- [ ] **Step 3: Implement the interfaces above.**

- [ ] **Step 4: Run the full suite.**
  - Expected: all pass.
  - `OverdueBlockTests` in `test_feedback.py` uses loans a day overdue, so it still holds.

### Task 3: Job: 30-minute warning and 60-minute penalty notice

**Files:**
- Modify: `core/management/commands/process_due_notifications.py`
  - Change the docstring to say "Run every 5 minutes".
- Modify: `README.md`, near line 216:
  - Say "every 5 minutes".
  - Add the line `schtasks /Create /SC MINUTE /MO 5 /TN "REUSE due notifications" /TR "<path>\.venv\Scripts\python.exe <path>\manage.py process_due_notifications"`.
- Modify test: `core/tests/test_core.py:435`. Change "1 hour ago" to "45 minutes ago" so it still expects exactly 1 OVERDUE notice.
- Test: `core/tests/test_overdue_policy.py`, class `JobTimingTests`

**Interfaces:**
- **Consumes:** the settings from Task 1.
- **Produces:** for each active loan:
  - `due ≤ now - 30 min`: a warning with key `overdue:{pk}`.
  - `due ≤ now - 60 min`: also a penalty notice with key `penalty:{pk}`, created after the warning.
  - `now - 30 min < due ≤ now`: nothing.
  - The existing due-soon branch is unchanged.

- [ ] **Step 1: Write the failing tests.**
  - `test_nothing_before_30_minutes`: due 29 minutes ago, job run, 0 OVERDUE notices.
  - `test_warning_only_at_30`:
    - Due 31 minutes ago, job run twice.
    - Exactly 1 OVERDUE notice, with dedupe key `overdue:{pk}` and text containing "within 30 minutes".
    - `create_request` is still allowed.
  - `test_penalty_at_60_independent_of_warning`:
    - A warning already exists and the loan is due 61 minutes ago. Job run twice.
    - Exactly 1 notice with key `penalty:{pk}`, and `create_request` is blocked.
  - `test_first_run_late_sends_both_once`: due 3 hours ago, job run twice; the keys are `{"overdue:pk", "penalty:pk"}`, one of each.

- [ ] **Step 2: Run the tests and check they fail.**
  - Expected: `test_nothing_before_30_minutes` fails (1 notice today) and the penalty test fails (0 notices).

- [ ] **Step 3: Implement it, and update `test_core.py:435`.**

- [ ] **Step 4: Run the full suite.**
  - Expected: all pass.

### Task 4: Staff return form, badge and borrower view

**Files:**
- Modify: `core/pages/staff.py` (`return_action`)
  - Read `quantity` (int) and `handed_back` (`datetime-local`, `"%Y-%m-%dT%H:%M"`, made aware in local time). Blank means now.
  - Pass both to `confirm_return`. A `repair_qty` value of `quantity` when the condition is poor.
  - Bad input shows the `ServiceError` message, as errors already do.
  - The success message says `"Return {id} confirmed ({quantity} unit(s))."`.
- Modify: `templates/admin/borrowings.html:22`
  - Add `<input type="number" name="quantity" min="1" max="{{ b.units_out }}" value="{{ b.units_out }}" aria-label="Units returned">`.
  - Add `<input type="datetime-local" name="handed_back" aria-label="Handed back at">`.
  - Next to the status, show `Late (1 h+)` when `b.is_penalized`.
  - Show `{{ b.returned_qty }} of {{ b.quantity }} returned` when `returned_qty`.
- Modify: `templates/admin/returns.html` (a row badge, `Late (1 h+)` when `b.is_penalized`)
- Modify: `core/api/serializers.py` (`borrowing_dict` gains `"returned_qty"`)
- Modify: `static/js/user/borrowed.js:9`. The cell sub-text reads `Qty ${rec.quantity}${rec.returned_qty ? ` · ${rec.returned_qty} returned` : ""}`.
- Test: `core/tests/test_overdue_policy.py`, class `StaffReturnPageTests`

**Interfaces:**
- **Consumes:** from Task 2, `confirm_return(..., quantity=, returned_at=)`. From Task 1, `units_out` and `is_penalized`.

- [ ] **Step 1: Write the failing tests.**
  - `test_partial_return_via_page`:
    - An admin client posts `{"condition": "good", "quantity": "2", "handed_back": "<due + 45 min, local, %Y-%m-%dT%H:%M>"}` to `staff_return_action` for a 3-unit loan.
    - Expect `returned_qty == 2`, `returned_at` equal to that local time, and status `ACTIVE`.
  - `test_late_badge_shows`:
    - Active loan due 2 hours ago: the Active Borrowings page contains "Late (1 h+)".
    - Loan due 10 minutes ago: it doesn't.
  - `test_borrower_api_shows_returned_qty`: `/api/borrowings/` for the borrower includes `returned_qty`.

- [ ] **Step 2: Run the tests and check they fail.**

- [ ] **Step 3: Implement it.**

- [ ] **Step 4: Run the full suite and `node --test jstests/`.**
  - Expected: all pass.

- [ ] **Step 5: Check it in the browser.**
  - Use a throwaway DB and blanked keys, the same way as the availability fix. Use a session cookie for login.
  - Admin: confirm 2 of 3 with a hand-back time 45 minutes after the due time. The row shows "2 of 3 returned" and no Late badge.
  - Borrower: My Borrowings shows "2 returned".
  - Take a screenshot.
