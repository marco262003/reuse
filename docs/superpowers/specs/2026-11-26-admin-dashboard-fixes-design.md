# Admin dashboard fixes: design

Date: 2026-11-26. Decided with the owner in a one-question-at-a-time interview.

## Why

Staff say the admin side "keeps bugging". A full check (2026-11-26) found no crashes or script errors. What staff
experience as bugs is a set of smaller problems: sidebar numbers that vanish or mislead, forms that throw away what
was typed, lists that forget the search after every action, one-click actions that are hard to undo, and data that
quietly goes wrong (archived items with stuck requests, one return rewriting a whole item's condition, email changes
that can lock a person out). This work fixes all of them on the custom staff dashboard (`/admin-dashboard/`).

## Goals

1. Staff see the same, correct sidebar numbers on every staff page.
2. The Notifications number means "things that need my attention" and clears when I look at them.
3. No staff action loses typed input, filters or context, and every message is plain English.
4. Hard-to-undo actions ask first; data stays correct when items are archived, returned or users edited.

## Non-goals

- Making Django's built-in admin (`/admin/`) follow REUSE's rules. Its links are hidden instead (decision 12).
- Tracking condition per physical unit.
- Emailing or texting staff about alerts.
- Depending on, or changing, the scheduled `process_due_notifications` job.
- Borrower-side pages, except the messages borrowers receive from decisions 4 and 6.

## Anti-goals (a failure even if it "works")

- A confirmation dialog as the only protection: the server must still enforce every rule.
- Losing or rewriting borrowing history.
- Borrowers missing a message about something that happened to their request or account.
- Any staff page getting noticeably slower.

## Constraints

- Build on a new branch off `restructure-folders` (the files moved there; the old layout would conflict).
- Follow the existing shape: rules in `core/logic/`, staff views in `core/pages/staff.py`, server-rendered forms with
  Django messages, inline `onclick="return confirm(...)"` as already used on the user page.
- All 228 Python tests and 13 JS tests keep passing; every new behavior gets a test. Run tests with the live keys
  blanked (`env TEXTBEE_API_KEY= EMAILJS_SERVICE_ID= AWS_ACCESS_KEY_ID= AWS_SECRET_ACCESS_KEY= ...`, from Git Bash).
- One small migration is allowed (decision 2).

## Approaches considered

**Notifications number (decision 2).**
- *Picked: work it out live.* Count from data that already exists (pending requests, overdue borrowings) against a
  per-admin "last looked" time. No messages sent, works without the scheduled job, one new column.
- *Rejected: create notification records for each admin.* Reuses the notification system, but that system emails
  and texts the recipient, and overdue alerts would only appear if the scheduled job runs.

**Item condition (decision 5).**
- *Picked:* a return only decides whether the units go to repair; staff set the item's overall condition by hand.
- *Rejected:* per-unit condition tracking (accurate, much bigger change); leaving it as is.

**Archiving with open requests (decision 4).**
- *Picked:* ask first ("This will cancel 2 requests. Continue?"), then cancel them and tell each borrower.
- *Rejected:* block the archive until requests are handled; archive silently.

## Decisions

### 1. Sidebar numbers on every staff page
`_ctx()` adds the counts itself, so every staff page gets them, including the bell dot in the top bar. Dashboard and
Analytics stop passing them separately. `overdue_returns` stays available for the Dashboard's stat cards.

### 2. Notifications = things that need the admin's attention
- **What counts (owner chose "attention items"; the exact list is a builder call made here):** a pending request
  created after the admin last opened the Notifications page, and an active borrowing whose due time passed after
  that moment. Items already handled (approved, returned) drop out by themselves.
- **When it clears (owner):** opening the Notifications page.
- **Storage:** new nullable `User.alerts_seen_at` (DateTimeField). Empty means "never looked": everything currently
  pending or overdue counts. Opening the page sets it to now, after working out which rows to mark "New".
- **Delivery (owner):** the number and the page only. No email or SMS.
- **The page** replaces today's list of every borrower's notifications (those stay viewable at `/admin/`):

```
Notifications
Things that need your attention. Items new since your last visit are marked.

NEW  New request   R00012 · Projector ×1 · Juan Cruz        Nov 26, 9:14 AM    [Review]
NEW  Overdue       B00007 · Basketball ×1 · Ana Reyes       due Nov 25, 5 PM   [View]
     New request   R00010 · HDMI Cable ×2 · Lea Santos      Nov 24, 2:03 PM    [Review]
```
  The page lists every current attention item (all pending requests and all overdue active borrowings, newest
  first, at most 100), marking the ones that arrived since the previous visit as "New". It includes the admin's own
  requests (simplest; the requests page already explains another admin must handle them).
  [Review] opens Borrow Requests searched for that request ID; [View] opens Active Borrowings searched for that ID.
  The Borrow Requests number keeps counting all pending requests; the Notifications number counts only new ones.

### 3. Forms, filters and messages (no owner decision needed)
- **Typed input survives a failed save.** Manage Resources and the user page re-render the form with what was typed,
  still in edit mode, instead of redirecting to an empty form. (Add User already does this.)
- **Plain-English errors.** A blank or non-number quantity says "Total quantity must be a whole number." Model
  validation errors are shown as their plain message ("Enter a valid URL."), never as a Python dict. The catch-all
  that shows raw exception text is replaced by a generic message, with the details logged.
- **Filters survive actions.** Every action form posts to its URL with the current page's query string
  (`?{{ request.GET.urlencode }}`), and the view redirects to its own fixed list page with that same query string.
  Only a query string is carried, never a URL, so there is no redirect target to validate. Applies to
  archive/activate, request actions, confirm return, user activate/deactivate, and saving an item.
- **Specific success messages,** for example "R00001 approved. 1 × Projector is reserved for Juan Cruz.",
  "R00001 rejected.", "R00001 picked up. Borrowing B00004 started.", "R00001 reservation canceled."

### 4. Archiving an item with open requests (owner: ask first, then cancel and notify)
- Manage Resources shows how many open requests (pending or approved) each item has. When that number is above
  zero, Archive asks: "Archiving Projector will cancel 2 open requests and notify the borrowers. Continue?"
- The server always does the full job, whatever the browser did: in one transaction it archives the item, declines
  pending requests with the reason "This item is no longer offered", cancels approved reservations (releasing the
  units), audits each, and notifies each borrower. Units already out on loan are untouched and can still be returned.
- Builder call made here: pending requests are *declined with that reason* (reusing the existing "request rejected"
  message type, so no new type is needed); reservations are *canceled*. The archiving admin's own requests are
  included; the "not your own request" rule does not apply to this cleanup.

### 5. Returns don't rewrite the item's condition (owner)
The return form offers "Good" and "Needs repair". "Needs repair" sends the returned units to repair as today.
`confirm_return` stops changing `Item.condition`; staff change it in Manage Resources. Django admin's two return
actions keep working (the "to repair" one still sends units to repair).

### 6. Changing a user's email (owner)
When staff change a user's email on the user page: the account is marked unverified, the new address gets a
verification link, and the old address gets a notice naming the new one ("If this is wrong, contact the office").
If either email fails, the save still happens and staff see a warning, as Add User does today. Unverified accounts
can't sign in (already true), so a typo blocks sign-in until staff correct it; the notice tells the person.
Builder call made here: the verification link also carries the email it was sent to and only verifies while the
account still has that email, so an older link can't verify a newer address. Links issued before this change
(no email inside) keep working until they expire, so recent sign-ups aren't stranded. Nothing happens when the
page is saved with the same email.

### 7. Confirmations (owner: my pick)
Ask first on: Cancel reservation, Confirm return ("Confirm the return of 1 × Projector from Juan Cruz?"), and
Deactivate ("Deactivate Juan Cruz? Their pending requests will be canceled and reservations released."). Approve
stays one click. Delete account and Reset face login already ask.

### 8. Two borrowing pages, one job each (owner)
- **Active Borrowings:** only items currently out. Filter: all active, due soon, overdue. Confirm Return lives here.
- **Returns & Records:** only finished returns, newest first, with returned date and return ID. No actions.
Dashboard links (`?status=active`, `?status=overdue`) keep working.

### 9. Deactivate from the user page
The user page gets the same Activate/Deactivate button as the list, with the same rules (not yourself; staff
accounts only by a superuser) and the confirmation from decision 7.

### 10. User search matches email
The Manage Users search matches name parts or email. Placeholder: "Search name or email...".

### 11. Long lists in pages of 25
Manage Resources, Borrow Requests, Active Borrowings, Returns & Records and Manage Users show 25 rows per page, with
previous/next links that keep the search and filter. One shared pager partial.

### 12. Hide the Django Admin links (owner)
Remove "Django Admin" from the sidebar and the top bar. `/admin/` itself stays for emergencies. The "Profile /
Password" link, which uses Django's password page, stays (it works for every staff member).

## Left to the builder

Names (field, migration, partials, test files), exact wording of messages beyond the examples, query shapes, and
how to split the work into steps. Tests that assert the old behavior (item condition after a return, the old
Notifications page, redirects to Returns & Records after a return) are expected to change with the behavior.
