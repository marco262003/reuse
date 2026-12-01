# Admin records pages: Audit Logs and Sent Messages

Date: 2026-12-01 · Size: small change

## Why

Admins work only in the REUSE dashboard (`/admin-dashboard/`). Two useful records exist only in
Django's built-in admin (`/admin/`): the audit log (who did what, when) and the log of notifications
sent to users with their email/SMS results. The panel asks about the audit trail, and admins should
see both without leaving REUSE.

## Goals

- Add a read-only **Audit Logs** page to the REUSE admin dashboard.
- Add a read-only **Sent Messages** page to the REUSE admin dashboard.
- Reach both from the admin sidebar under a new **RECORDS** heading.

## Non-goals

- No change to any existing tab, page, rule or URL, including **Profile / Password** (user's decision).
- No change to Django admin (`/admin/`) or to `core/admin.py`.
- No new model, field or migration: both pages read existing tables (`AuditLog`, `Notification`, `Delivery`).
- Not added: a global Verification Records page (already on each user's page), Item Subscriptions,
  Groups, a "retry" button for failed messages (the scheduled command already retries).

## Anti-goals

- A page that can change or delete a record. Both pages are view-only.
- A page reachable by non-staff accounts.

## Approaches considered

1. **Two new pages in the REUSE dashboard (picked).** Reuses the dashboard's list pattern
   (`_ctx`, `_page`, toolbar, `pager.html`). Admins stay in one system.
2. Link the sidebar to Django admin's audit log and notification pages. Less code, but sends admins
   into a second interface, which the user ruled out ("REUSE dashboard only").
3. Remove Django admin entirely. Rejected earlier: loses the developer repair tool and churns tests.

## Decided

- Sidebar label **Audit Logs** (matches the user's wording; Django calls the table "Audit logs") and
  **Sent Messages**, under a new **RECORDS** heading between MANAGEMENT and ACCOUNT.
- **Audit Logs** columns: When, Who (full name and email, or "System" when there is no actor), Action
  (plain words: `request_approved` → "Request approved"), Record (target type and ID), Details
  (the JSON details as `key: value` pairs). Search by record ID, actor email or actor name. Filter
  by area: Requests (`BorrowRequest`), Borrowings (`Borrowing`), Items (`Item`), Accounts (`User`).
- **Sent Messages** columns: When, To (name and email), Type, Message, and one status badge each for
  Web, Email and SMS (Sent, Failed, Skipped, Pending, or "–" when no row exists). A failed badge shows
  its error on hover. Filter by type and "Failed only". Search by recipient name or email.
- Both: newest first, 25 rows per page, staff only, same look as Returns & Records.

## Left to the builder

- Exact CSS for the badges, reusing existing `.status` classes.
- Wording of empty-state lines and page subtitles.
