# Date-based availability (short design)

## Why
In user testing, one approved future reservation (3 of 3 badminton rackets, Jan 1 7:00 AM to Jan 4 7:00 AM, 2027) made the item unavailable on every date.
The cause is a single global `reserved_qty` counter. Availability must depend on the dates someone picks.

## Goals
- A unit is in use for a time span only if one of these covers that span:
  - an approved reservation, from its borrow time to its return time
  - an active borrowing, from now to its due time
  - a repair, always
- Pending requests hold no units.
- The server re-checks the chosen dates on create, on edit and on approve, and refuses with a message that names the clashing booking time.
- In the request form, time slots that are booked for the chosen quantity are grayed out.
  - Each grayed slot is labeled "booked".
  - A line under the dates lists the booked spans.
  - A day with no free slot says "Fully booked this day".
- Boundaries are half-open: a booking that ends at Jan 4 7:00 AM frees Jan 4 7:00 AM, and a request may end exactly when another starts.

## Non-goals
These are pushed back as not needed for the bug:
- A date filter on the Browse page. The request form is where dates are checked.
- A custom calendar. This is option A: the native date box stays, and the time lists do the graying.
- Showing who holds a booking. Only the times and the unit counts are shown.

## Approaches
- **A (picked):** keep the native date box and gray out booked slots in the existing time lists. It respects exact times and keeps the REUSE styling, at the least cost.
- **B:** a custom calendar with grayed days. It shows more, but it's a new component and it changes the look.

## Design
- **Server: units free over a span.** One function returns how many units are free over a span: the units not in repair, minus the most units in use at any moment in that span.
  - It can leave out one request, so editing or approving doesn't count the request against itself.
  - `_require_quantity` is replaced by it in `create_request`, `edit_request` and `approve_request`.
- **Server: bookings list.** `GET /api/items/<id>/bookings/` returns the item's capacity (units not in repair) and its future bookings as start, end and quantity. It contains no names.
- **"Available now".** `available_qty` means units free at this moment: total − repair − borrowed − approved reservations that cover now.
  - The card tag and the "available only" filter read it.
  - The notify-on-return trigger also reads it, unchanged.
  - `reserved_qty` stays as an admin count of approved units not yet picked up. Approving or canceling a reservation no longer changes what is shown as available on other dates.
- **Browse button.**
  - Request shows whenever any unit isn't in repair.
  - Notify Me shows only when every unit is under repair or out of stock.
- **Form.**
  - The quantity max becomes the capacity.
  - The page fetches the bookings once and grays each borrow slot, and each return slot for the chosen borrow time, where fewer than the chosen quantity are free.
  - The slots are recomputed when the quantity changes.

## Already built (found while planning)
Another session already added date-based server checks in `core/logic/borrowing.py`:
- `committed_units(item_id, start, end)` and `free_units(item, start, end)`.
- These are applied in `create_request`, `edit_request` and `approve_request`.

What is still missing is everything the user sees:
- `item_dict` and the Browse button still read the global `available_qty`, which subtracts `reserved_qty`.
- The form caps the quantity at that count and grays nothing.

The admin-side counters (`available_qty`, `reserved_qty`) are left as they are.

## My calls (check these)
- An overdue borrowing blocks every date until it is returned. That is the existing server rule, kept on purpose, and it reverses my earlier "up to now only" call.
- A unit in repair blocks all dates until staff change the repair count.

## Done when
1. Backend tests cover the rackets scenario.
2. A real browser run with two accounts passes:
   - User A gets 3 rackets approved for Jan 1 7:00 AM to Jan 4 7:00 AM.
   - User B can request Dec 31 and Jan 4 7:00 AM onward.
   - User B sees Jan 1 7:00 AM to Jan 4 6:30 AM grayed, and gets refused there by the server.
