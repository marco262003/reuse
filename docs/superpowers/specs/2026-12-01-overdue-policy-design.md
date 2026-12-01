# Overdue policy: 30-minute warning, 1-hour penalty (design)

## Why
Today a borrower is blocked from new requests the moment an item is 1 minute overdue. There is no penalty.
The system only knows when the admin clicked "confirm", not when the item was actually handed back.
It also cannot record a borrower returning only some of the units.

The school wants a fair, predictable policy:
- a warning first;
- consequences only after a full hour;
- nobody penalized for an admin's slow confirmation.

## Rules (from the request, exact)
1. At the due time nothing happens. There is a 30-minute grace period.
2. At **30 minutes late**: send the borrower an overdue **warning**. No penalty and no block yet.
3. At **1 hour late**: apply the penalty and block new borrowing requests. The block lasts until every overdue unit has been physically returned and confirmed by an admin.
4. Record the due time, the physical hand-back time and the admin confirmation time separately.
5. If the item was handed back before the 1-hour mark but confirmed later, there is no penalty.
6. For a partial return, only the returned and confirmed units are cleared. The borrower stays blocked while any overdue unit is still out.
7. No duplicate warnings and no duplicate penalties.
8. Use local time (Asia/Manila, already set as `TIME_ZONE`). The scheduled job must run reliably.

## Goals
- The rules above. The 30-minute warning and the 1-hour penalty are tested separately.

## Non-goals
- Fines, points, suspensions after return, or any payment.
- A drop box or self-service return. The admin records the hand-back time.
- Separate receipts per partial return.

## Anti-goals
- A borrower penalized because the admin confirmed late, or because the job ran late.
- Any message sent twice.

## Decided
### Penalty
The penalty is the block plus a **late-return mark** that staff can see.
The mark is **worked out from the times, never stored**. A borrowing carries the mark when either of these is true:
- its last unit was handed back more than 60 minutes after `due_at`;
- it is still not fully returned and now is more than 60 minutes after `due_at`.

Because nothing is written at the 1-hour mark, the mark cannot be applied twice. It is also correct whenever the admin confirms (rule 5).

### Partial returns
One counter, `returned_qty`, on `Borrowing`.
- Each confirmation adds some units and a hand-back time.
- The borrowing stays `ACTIVE` until `returned_qty == quantity`.
- The return ID (RT) is issued when the last unit comes back.
- The audit log records each partial confirmation: quantity, hand-back time, condition.

### Times on `Borrowing`
| Field | Meaning |
|---|---|
| `due_at` | Scheduled return time (unchanged). |
| `returned_at` | Physical hand-back time of the latest units. The admin enters it; it defaults to now. Its meaning changes from "confirmed" to "handed back". |
| `confirmed_at` (new) | When the admin last confirmed a return. |

Migration:
- Existing returned rows get `returned_qty = quantity`.
- **Their `confirmed_at` stays empty, and they never show the Late badge.** Before this change, `returned_at` was the confirmation time, not the hand-back time, so judging old rows by it would mark people late because an admin was slow. *(my call)*
- For loans that are active and already more than 60 minutes overdue when the migration runs, it writes the `penalty:<pk>` dedupe key. The first job run then doesn't send a burst of real SMS and email about old loans; they were already warned. *(my call)*
- Analytics (`days_late`, the late-return counts) keeps reading `returned_at`. From now on that value is the more accurate hand-back time.

### Thresholds
Two new settings: `OVERDUE_WARNING_MINUTES = 30` and `OVERDUE_PENALTY_MINUTES = 60`.

### Block
`overdue_loan(user)` changes to: an `ACTIVE` borrowing with `due_at` more than `OVERDUE_PENALTY_MINUTES` ago.
- It is checked live, when a request is created and when one is approved (both already call it).
- No scheduled job is involved.
- The block lifts when the admin confirms the last overdue unit.

### Messages
`process_due_notifications` does the following:
- **At 30 minutes late or more**, still active: one OVERDUE warning.
  - Text: "<item> is overdue. Please return it within 30 minutes to avoid a borrowing block."
  - It keeps the existing dedupe key `overdue:<pk>`, so loans that were already warned are not warned again.
- **At 60 minutes late or more**, still active: one OVERDUE penalty notice.
  - Text: "<item> is now 1 hour overdue. You can't request new items until it is returned and confirmed."
  - Dedupe key `penalty:<pk>`.
- If the job first runs past 60 minutes, both messages go out, warning first.
- The NotificationType choices stay as they are (both use OVERDUE).

### Units still out
These all use `quantity - returned_qty` instead of `quantity` for an active borrowing:
- `committed_units`
- `/api/items/<id>/bookings/`
- `confirm_return`'s stock math

### Admin return screen
The confirm form on Active Borrowings gains two fields:
- **Units returned:** 1 up to the units still out. Defaults to all of them.
- **Handed back at:** a local date and time, defaulting to now.

Validation:
- The hand-back time must be no later than now and no earlier than `picked_up_at`.
- The repair count is capped at the units being returned.

`confirm_return(borrowing_pk, actor, condition=None, repair_qty=0, quantity=None, returned_at=None)`:
- `quantity` defaults to the units still out; `returned_at` defaults to now.
- It sets `returned_at` to the later of the stored and the given time, and `confirmed_at` to now.
- It sends the borrower one RETURN_CONFIRMED message per confirmation, with the units and the total still out.

### Staff visibility
A "Late (1 h+)" badge, derived as above, appears in two places:
- each row of Active Borrowings;
- each row of Returns & Records.

The user detail page lists no borrowings, so it gets no badge.

### Borrower side *(my call)*
- On My Borrowings, the borrower sees "2 of 3 returned" while a partial return is open. `borrowing_dict` gains `returned_qty`.
- The "Overdue" label still appears right at the due time, because the item *is* overdue. The 30 and 60 minutes only decide when the warning, the penalty and the block happen.
- The Django-admin bulk return action (`core/admin.py`) keeps returning everything at once, through the same `confirm_return` defaults.

### Scheduling
- The README and the command docstring say to run the job **every 5 minutes**.
- The README gets a ready-to-paste `schtasks` line for Windows Task Scheduler.
- The job already refuses to send when the site is down. That stays.

### Known limitation
In the rule-5 case (handed back at 45 minutes, confirmed at 90), the penalty notice has already gone out at 60 minutes. The mark and the block clear when the admin confirms, but the message can't be taken back.

## Approaches considered
| Choice | Picked | Alternative | Why |
|---|---|---|---|
| Penalty | Block + late mark (A) | Suspension after return; fines | Smallest option that fits a school lending office. |
| Recording the penalty | Derived from the times | A `penalized_at` set by the job and undone on a later confirm | No duplicates possible, and rule 5 holds automatically. |
| Partial returns | One `returned_qty` counter | A separate record per partial return | Fewer screens and less data. The audit log keeps the history. |

## Constraints
- `core/logic/borrowing.py` was last changed by the session "REUSE professor feedback implementation". Coordinate before editing it.
- Run tests from Git Bash with the live keys blanked (see the project memory note).
- Not a git repo.

## Left to the builder
- Exact markup of the two new form fields and the badge, within the existing admin styles.
- Test names and fixtures.
- Whether the "Late" check is a model property or a helper function.
