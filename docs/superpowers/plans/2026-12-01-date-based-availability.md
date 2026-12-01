# Date-based Availability (User Side) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A future approved reservation stops blocking other dates on the Browse page and in the request form, and the form grays out booked time slots.

**Architecture:** The server already enforces date-based stock (`committed_units` / `free_units` in `core/logic/borrowing.py`). This plan does four things:
- Exposes the item's bookings to the form.
- Makes `slots.js` mirror the server's peak-overlap count.
- Stops the Browse page and `item_dict` from reading the global `available_qty`.
- Leaves the admin-side counters untouched.

**Tech Stack:** Django, plain JS (no build step), `node --test jstests/`.

**Spec:** `reuse/docs/superpowers/specs/2026-12-01-date-based-availability-design.md`

## Global Constraints
- Intervals are half-open. A booking ending at 7:00 AM frees 7:00 AM.
- Overdue loans are open-ended. This is the existing server rule.
- The bookings payload carries no user names or IDs.
- Keep the existing form markup and classes. Grayed slots use `<option disabled>`, as the slots for passed times already do.
- This is not a git repo, so skip the commit steps.
- Run Python tests from Git Bash with live keys blanked:
  `env TEXTBEE_API_KEY= EMAILJS_SERVICE_ID= AWS_ACCESS_KEY_ID= AWS_SECRET_ACCESS_KEY= .venv/Scripts/python.exe manage.py test core`, from `reuse/`.
- Session [REUSE professor feedback implementation] also edits `borrowing.py`. Do not change that file.

## Review Focus
1. **Editing a pending request:** the user's own pending request must not gray their own slots. Pending requests aren't in the bookings, so nothing extra is needed. The Task 3 manual check covers it.
2. **Quantity 2 of 3 with 2 units committed:** the slots stay open for 1 unit and gray for 2. Pinned in Task 2.
3. **Booking ends exactly at a slot:** a 7:00 AM slot is open when a booking ends at 7:00 AM. Pinned in Task 2.
4. **Overdue loan:** every slot is grayed for a quantity above what's left. Pinned in Task 2, where `end: null` means open-ended.
5. **Item fully in repair:** Notify Me shows. Pinned in Task 1.

---

### Task 1: Server: bookings endpoint and bookable flags

**Files:**
- Modify: `reuse/core/api/data.py`
  - Add `item_bookings`.
  - In `items_list`, change the `available=1` filter to `total_qty__gt=F("repair_qty")`.
- Modify: `reuse/core/api/serializers.py` (`item_dict`)
- Modify: `reuse/core/models/inventory.py` (`ItemQuerySet.available`)
- Modify: `reuse/core/urls.py`: add `path("api/items/<int:item_id>/bookings/", api_data.item_bookings)`
- Test: `reuse/core/tests/test_feedback.py`, new class `UserSideAvailabilityTests`

**Interfaces:**
- **Consumes:** `free_units(item, start, end)` from `core.logic.borrowing`.
- **Produces:** `GET /api/items/<id>/bookings/` returns:
  ```
  {"lendable": int,
   "bookings": [{"start": iso, "end": iso|null, "quantity": int}]}
  ```
  - Each approved reservation with `return_at > now` gives one entry, from its borrow time to its return time.
  - Each active loan gives one entry, starting now. Its `end` is the due time, or null when the loan is overdue.
  - The list is sorted by start.
- **Produces:** `item_dict` gains new fields:
  - `lendable_qty = total_qty - repair_qty`.
  - `available_qty` now means units free right now: `free_units(item, now, now)`.
  - `is_available` now means `lendable_qty > 0`, so Request shows whenever any unit isn't in repair.
  - `unavailable_reason` stays the model's value.
- **Produces:** `Item.objects.available()` changes to `is_active=True, total_qty__gt=F("repair_qty")`.

- [ ] **Step 1: Write the failing tests.** Fixture:
  - 3 rackets.
  - User A has an approved request for 3, from 2027-01-01 07:00 to 2027-01-04 07:00 local time. Create it with `pending(...)` and approve it with `approve_request`.
  - User B is logged in with `Client.force_login`.

  ```python
  def test_future_reservation_keeps_item_requestable(self):
      item = self.client.get("/api/items/").json()["items"][0]
      self.assertEqual((item["is_available"], item["available_qty"], item["lendable_qty"]), (True, 3, 3))

  def test_bookings_list_times_and_quantity_only(self):
      data = self.client.get(f"/api/items/{self.item.pk}/bookings/").json()
      self.assertEqual(data["lendable"], 3)
      self.assertEqual([(b["start"][:16], b["end"][:16], b["quantity"]) for b in data["bookings"]],
                       [("2027-01-01T07:00", "2027-01-04T07:00", 3)])
      self.assertNotIn("user", str(data))

  def test_user_b_refused_inside_allowed_outside(self):
      # Jan 2 09:00 to Jan 2 15:00: refused, "No units". Dec 31 09:00 to 15:00: OK.
      # Jan 4 07:00 to Jan 4 15:00: OK (boundary).
      ...

  def test_all_in_repair_shows_notify(self):
      Item.objects.filter(pk=self.item.pk).update(repair_qty=3)
      self.assertFalse(self.client.get("/api/items/").json()["items"][0]["is_available"])
  ```
  For the refused-or-allowed test, use `create_request(self.b, {...})` with explicit dates and times.

- [ ] **Step 2: Run the new tests and check they fail.**
  - `... manage.py test core.tests.test_feedback.UserSideAvailabilityTests`
  - Expected: they FAIL with `KeyError: 'lendable_qty'`, and 404 for the bookings endpoint. The refused-or-allowed test may already pass, because the server already checks dates.

- [ ] **Step 3: Implement the interfaces above.**
  - `item_bookings` returns 404 for an inactive or missing item, like `item_detail` does.
  - It uses `@api_view(["GET"])`.

- [ ] **Step 4: Run the full suite.**
  - Expected: all pass. The admin dashboard tests still read the untouched model `available_qty`.

### Task 2: `slots.js`: free-units check

**Files:**
- Modify: `reuse/static/js/shared/slots.js`. Add `peak(bookings, start, end)` and export it.
- Test: `reuse/jstests/slots.test.js`

**Interfaces:**
- **Produces:** `peak(bookings, start: Date, end: Date) -> int`.
  - `bookings` is the endpoint's list. A null `end` means open-ended.
  - It returns the most units in use at any moment in `[start, end)`.
  - Use the same sweep as `committed_units`: an entry counts if `s < end && (e === null || e > start)`. It adds at `max(s, start)` and removes at `e`. At the same moment, a removal is counted before an addition.
  - For a single instant, pass `start === end`. That counts the entries with `s <= t < e`.

- [ ] **Step 1: Write the failing tests.**
  ```js
  const B = [{ start: "2027-01-01T07:00", end: "2027-01-04T07:00", quantity: 3 }];
  test("booked span counts, its end moment is free", () => {
    assert.equal(peak(B, at("2027-01-02T09:00"), at("2027-01-02T09:00")), 3);
    assert.equal(peak(B, at("2027-01-04T07:00"), at("2027-01-04T15:00")), 0);
    assert.equal(peak(B, at("2026-12-31T09:00"), at("2027-01-01T07:00")), 0);
    assert.equal(peak(B, at("2026-12-31T09:00"), at("2027-01-01T07:30")), 3);
  });
  test("different quantities on different dates take the peak", () => {
    const b = [{ start: "2027-01-01T07:00", end: "2027-01-02T07:00", quantity: 2 },
               { start: "2027-01-02T07:00", end: "2027-01-03T07:00", quantity: 1 }];
    assert.equal(peak(b, at("2027-01-01T08:00"), at("2027-01-02T12:00")), 2);
  });
  test("an overdue loan blocks every later moment", () => {
    assert.equal(peak([{ start: "2026-11-01T07:00", end: null, quantity: 1 }], at("2030-01-01T09:00"), at("2030-01-01T12:00")), 1);
  });
  ```

- [ ] **Step 2: Run the tests and check they fail.**
  - Run: `node --test jstests/` from `reuse/`.
  - Expected: FAIL, because `peak is not a function`.

- [ ] **Step 3: Implement `peak`.**

- [ ] **Step 4: Run the tests again.**
  - Run: `node --test jstests/`.
  - Expected: PASS.

### Task 3: Form and Browse page

**Files:**
- Modify: `reuse/static/js/shared/items-ui.js` (`openRequestForm`)
- Modify: `reuse/static/js/user/browse.js` (`card`)

**Interfaces:**
- **Consumes:**
  - `GET /api/items/<id>/bookings/` from Task 1.
  - `R.slots.peak` from Task 2.
  - The new fields in `item_dict`.

- [ ] **Step 1: Change the form.**
  - `max = Math.max(1, item.lendable_qty)`. The `${max} available` text becomes `${max} in total`.
  - After the modal opens, fetch the bookings once.
  - In `fill()`:
    - Mark a borrow slot `t` as booked when `peak(b, t, t) > lendable - qty`.
    - Mark a return slot `r` as booked when `peak(b, borrow, r) > lendable - qty`. This applies only when `borrow` is set.
    - A booked option is disabled and its label ends in ` — booked`.
  - Call `refresh()` again on a quantity change.
  - Add `<p class="muted" id="rf-booked">` under the date fields. It lists up to 5 bookings, for example "Booked: Jan 1, 7:00 AM – Jan 4, 7:00 AM (3 of 3 units)". Use the same `fmt` helpers the file already uses.
  - When a borrow day is chosen and every borrow slot that hasn't passed is booked, show "Fully booked this day" in that field's `.field-error`.
  - If the fetch fails, gray nothing. The server still checks.

- [ ] **Step 2: Change the Browse card.**
  - When `is_available` is true and `available_qty` is 0, the tag reads "Booked now · other dates open". Otherwise it reads `${available_qty} of ${total_qty} available now`.
  - `renderCount` keeps counting `is_available`.

- [ ] **Step 3: Check it in the browser with two accounts and the exact scenario.**
  - Use a throwaway DB and blanked keys, following the memory note.
  - Set up 3 rackets. User A requests all 3 for Jan 1, 2027 7:00 AM to Jan 4, 2027 7:00 AM, and an admin approves it.
  - As User B, check:
    - The card shows Request and "3 of 3 available now".
    - Jan 1: 7:00 AM onward is grayed and labeled "booked". The office opens at 7:00, so that is the whole day: "Fully booked this day".
    - Jan 2 and Jan 3: every slot is grayed and "Fully booked this day" shows.
    - Jan 4: 7:00 AM onward is open.
    - Dec 31: open.
    - With a borrow time of Dec 31 9:00 AM, return slots after Jan 1 7:00 AM are grayed.
    - Submitting Jan 4 7:00 AM to 3:00 PM succeeds.
    - A forced POST for Jan 2 is refused with "No units of … are free".
  - Edit User B's pending request and confirm its own times aren't grayed.
  - Take a screenshot of the grayed Jan 1 list.
