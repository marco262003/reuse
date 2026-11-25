# Refuse Late Approvals and Pickups Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Staff can no longer approve a request or confirm a pickup once that request's return time has passed, so no borrowing is ever created already overdue. The scheduled job also closes such requests within 10 minutes, so their units go back into stock.

**Architecture:** Task 1 adds one guard, `req.return_at <= timezone.now()`, to `approve_request` and `confirm_pickup` in `core/services.py`. It goes right after each function's existing status check and before any stock is touched. Both staff screens (the custom dashboard's `request_action` and the `/admin/` bulk actions through `_run`) already catch `ServiceError` and show its message, so no screen changes are needed. Task 2 widens `expire_stale_requests` so it also closes requests whose return time has passed, not only those 24 h past their borrow time. An item's free count is a plain counter (`models.py:180`), so a dead reservation would otherwise block the unit until the next morning.

**Tech Stack:** Django 5, Python 3.14, Django `TestCase`.

**Spec:** No separate design doc. Must-fix #3 in `REUSE_Full_System_Check_2026-11-24.xlsx` and `REUSE_Fix_Plan_2026-11-24.xlsx`, plus the "Refuse" option the user chose in conversation on 2026-11-24, plus audit finding #1 on this plan:
- Today: approval checks only the *borrow* time (`_past_grace`, 24 h). Pickup checks no time at all. The job closes requests only 24 h after the borrow time.
- Bug: booking 9:00-12:00, pickup confirmed 13:00 → borrowing due 12:00 → overdue alert and late mark at once.
- Chosen: refuse, with a message telling staff what to do. The job closes the dead request.
- Rejected: handing the item over with a new due time (it changes the lending rules).
- Rejected: copying `_past_grace` into pickup (it misses the bug, because 13:00 is inside the 24-hour grace).

## Global Constraints

- HTTP status for both refusals: `409` (same as the neighbouring checks).
- Approval message, exact: `f"The return time for {req.request_id} has passed. Reject it, or ask the borrower for a new request."`
- Pickup message, exact: `f"The return time for {req.request_id} has passed. Cancel the reservation and ask the borrower for a new request."`
- Comparison is `<=` everywhere: a return time of exactly now counts as passed.
- In `approve_request`, the new check goes after the existing `_past_grace` check, so a request past both times keeps today's "borrow time" message.
- The job keeps its existing borrower messages ("wasn't reviewed before the borrow time" / "wasn't picked up in time"). Both stay true, because a return time that has passed means the borrow time has passed too.
- Coordinate before editing: #1 (reuse-c6) and reuse-2b have both discussed #3. Confirm that nobody else is doing it.
- `core/services.py` already has someone else's uncommitted changes (8 lines). Use Edit, not Write, and re-read the file just before editing.
- The Windows task "REUSE process_due_notifications" runs the code on disk every 10 minutes against the **live** database with real email and SMS. Make each edit to `core/services.py` complete in one Edit call, so the job never imports a half-written file.
- **Live effect of Task 2:** within 10 minutes of it landing, the job closes every request already past its return time. On 2026-11-24 that was 1 pending request. Its borrower gets the usual "request closed" notification. Tell the user before Task 2 lands.
- Run tests on SQLite, so this session doesn't drop the shared Postgres test database `test_reuse` while #1 is using it:
  - PowerShell, from `reuse/`: `$env:DB_ENGINE='sqlite'; .venv\Scripts\python.exe manage.py test <label>; Remove-Item Env:DB_ENGINE`. The last part matters: otherwise a later `runserver` in the same window starts on an empty SQLite database.
  - Git Bash, from `reuse/`: `DB_ENGINE=sqlite .venv/Scripts/python.exe manage.py test <label>`
- Commit only if the user asks. `core/services.py` and `README.md` already have other uncommitted changes, and a commit would include them.

## Review Focus

1. **A refused pickup must leave stock exactly as it was:** the request stays approved, reserved stays 1, borrowed stays 0 and no Borrowing row exists. Pinned in Task 1, Step 1, second test.
2. **A refused approval must not reserve anything:** the request stays pending and reserved stays 0. Pinned in Task 1, Step 1, first test.
3. **Existing tests that approve a request from 30 hours ago must keep passing.** The helper `make_request` gives every request a 1-day loan, so those return times are already over and the new check would refuse them. The helper's default loan becomes 2 days (Task 1, Step 1).
4. **The job must not touch a reservation whose return time is still ahead,** even when its borrow time has passed. Pinned in Task 2, Step 1 (`on_time`).
5. **A request past both its borrow time and its return time** still shows the borrow-time message on approval, and is still counted once by the job. That's covered by the existing `test_request_past_its_borrow_time_cannot_be_approved` and `test_stale_pending_and_unclaimed_reservations_are_closed_and_stock_returns`, which must still pass.

---

### Task 1: Refuse approve and pickup once the return time has passed

**Files:**
- Modify: `core/services.py`, `approve_request` (the new check goes after the `_past_grace` block, currently lines 249-253)
- Modify: `core/services.py`, `confirm_pickup` (the new check goes after the status check, currently lines 306-307, before `Item.objects.select_for_update()`)
- Modify: `core/tests_security.py`, `QuickWinRulesTests.make_request` (currently line 238)
- Test: `core/tests_security.py`, class `QuickWinRulesTests`

**Interfaces:**
- Consumes: `ServiceError(message, status=409)` from `core/services.py`.
- Produces: the test helper becomes `make_request(borrow_in=timedelta(hours=2), status="pending", user=None, loan=timedelta(days=2))`, which Task 2 uses. `approve_request(request_pk, actor)` and `confirm_pickup(request_pk, actor)` keep their signatures and gain one more `ServiceError` case each.

- [ ] **Step 1: Write down the baseline, change the helper, and write the two failing tests**

Run the full suite once, the PowerShell or Git Bash form from Global Constraints with label `core`. Note the test count. Step 5 of Task 2 compares against it, because #1 may be adding tests in parallel.

In `make_request`, add the parameter `loan=timedelta(days=2)` and set `return_at=now + borrow_in + loan`. The old value was a fixed `timedelta(days=1)`. Add a one-line comment saying why: requests approved 30 hours in the past must still have a return time ahead.

Add to `QuickWinRulesTests`, next to `test_request_past_its_borrow_time_cannot_be_approved`:

```python
def test_request_past_its_return_time_cannot_be_approved(self):
    from .services import ServiceError, approve_request
    req = self.make_request(borrow_in=-timedelta(hours=4), loan=timedelta(hours=3))  # due back an hour ago
    with self.assertRaisesMessage(ServiceError, f"The return time for {req.request_id} has passed"):
        approve_request(req.pk, self.boss)
    req.refresh_from_db()
    self.item.refresh_from_db()
    self.assertEqual((req.status, self.item.reserved_qty), ("pending", 0))

def test_reservation_past_its_return_time_cannot_be_picked_up(self):
    from .services import ServiceError, confirm_pickup
    req = self.make_request(borrow_in=-timedelta(hours=4), loan=timedelta(hours=5), status="approved")
    BorrowRequest.objects.filter(pk=req.pk).update(return_at=timezone.now() - timedelta(minutes=1))
    with self.assertRaisesMessage(ServiceError, f"The return time for {req.request_id} has passed"):
        confirm_pickup(req.pk, self.boss)
    req.refresh_from_db()
    self.item.refresh_from_db()
    self.assertEqual((req.status, self.item.reserved_qty, self.item.borrowed_qty), ("approved", 1, 0))
    self.assertFalse(Borrowing.objects.filter(request=req).exists())
```

- [ ] **Step 2: Run the class and confirm exactly the two new tests fail**

Run the PowerShell or Git Bash form from Global Constraints with label `core.tests_security.QuickWinRulesTests`.
Expected: 2 failures, both "ServiceError not raised", in `test_request_past_its_return_time_cannot_be_approved` and `test_reservation_past_its_return_time_cannot_be_picked_up`. Every other test in the class passes.

- [ ] **Step 3: Add the guard to `approve_request` and `confirm_pickup` in `core/services.py`**

In each function: `if req.return_at <= timezone.now(): raise ServiceError(<message from Global Constraints>, status=409)`. Place it where the Files list says. It must come before any `Item` row is locked or changed.

- [ ] **Step 4: Run the class again**

Same command as Step 2.
Expected: all tests in the class pass.

### Task 2: The job closes requests whose return time has passed

**Files:**
- Modify: `core/services.py`, imports (add `from django.db.models import Q` next to `from django.db import transaction`, line 9)
- Modify: `core/services.py`, `expire_stale_requests` (currently lines 376-410): both the `stale_pending` and `stale_approved` filters, plus the docstring's first sentence
- Modify: `core/management/commands/process_due_notifications.py`, module docstring lines 6-7
- Modify: `README.md:184`, the first sentence of "Borrowing housekeeping"
- Test: `core/tests_security.py`, class `QuickWinRulesTests`

**Interfaces:**
- Consumes: `make_request(..., loan=...)` from Task 1.
- Produces: `expire_stale_requests(now=None) -> (declined, released)`, same signature and return type. It also closes requests with `return_at <= now`.

- [ ] **Step 1: Write the failing test**

Add to `QuickWinRulesTests`, next to `test_stale_pending_and_unclaimed_reservations_are_closed_and_stock_returns`:

```python
def test_requests_past_their_return_time_are_closed_by_the_job(self):
    from .services import expire_stale_requests
    late_pending = self.make_request(borrow_in=-timedelta(hours=4), loan=timedelta(hours=3))
    late_reserved = self.make_request(borrow_in=-timedelta(hours=4), loan=timedelta(hours=5), status="approved")
    BorrowRequest.objects.filter(pk=late_reserved.pk).update(return_at=timezone.now() - timedelta(minutes=1))
    on_time = self.make_request(borrow_in=-timedelta(hours=4), loan=timedelta(hours=5), status="approved")
    self.assertEqual(expire_stale_requests(), (1, 1))
    for req in (late_pending, late_reserved, on_time):
        req.refresh_from_db()
    self.assertEqual((late_pending.status, late_reserved.status, on_time.status), ("rejected", "canceled", "approved"))
    self.item.refresh_from_db()
    self.assertEqual(self.item.reserved_qty, 1)
```

- [ ] **Step 2: Run the class and confirm only this test fails**

Same command as Task 1, Step 2.
Expected: 1 failure, `AssertionError: Tuples differ: (0, 0) != (1, 1)`, in `test_requests_past_their_return_time_are_closed_by_the_job`.

- [ ] **Step 3: Widen the filters and update the three descriptions**

In `expire_stale_requests`, build `Q(borrow_at__lt=cutoff) | Q(return_at__lte=now)` once and use it in both the `stale_pending` and `stale_approved` filters in place of `borrow_at__lt=cutoff`. Add to the docstring's first sentence, the command docstring and `README.md:184` that requests whose return time has passed are closed too.

- [ ] **Step 4: Run the class again**

Same command as Task 1, Step 2.
Expected: all tests in the class pass.

- [ ] **Step 5: Run the full suites**

Run the PowerShell or Git Bash form from Global Constraints with label `core`, then `node --test jstests`.
Expected: Django `OK` with exactly 3 more tests than the baseline from Task 1, Step 1. JS 13 pass, 0 fail.

- [ ] **Step 6: Report, and commit only if the user asks**

Tell the user and the other sessions (#1, reuse-2b, reuse-19) that #3 is done, with the test counts. Remind the user of the live effect from Global Constraints. If the user asks for a commit:

```bash
git add core/services.py core/tests_security.py core/management/commands/process_due_notifications.py README.md
git commit -m "Refuse approval and pickup once the return time has passed; release those requests in the job"
```
