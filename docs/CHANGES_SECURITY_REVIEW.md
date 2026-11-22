# Changes from the security review (November 21, 2026)

A plain list of what was changed, why, and where. Every change has automated tests; the full suite (190 tests) passes.

---

## 1. Security fixes

### Face login could be bypassed with just the password
- **Problem:** someone who knew a user's password could upload their own ID, replace that user's stored face, and pass the face scan.
- **Fix:** adding an ID at login now only works for accounts that have **no** face on file yet.
- **To change someone's face:** an admin uses **Reset face login** first.
- **Where:** `core/api_auth.py` (`enroll_id`).

### The face encryption key could be worked out from the source code
- **Problem:** the key was derived from the old default secret written in `settings.py`, so anyone with the code and a database copy could decrypt the stored faces.
- **Fix:** a new random key was generated, all stored faces were re-encrypted with it, and the old key was removed.
- **Nobody had to re-upload their ID.** All 5 stored faces still work.
- **New:** `FACE_TEMPLATE_KEY` can hold two keys during a change (new first, old second).
- **New command:** `python manage.py rotate_face_key` re-encrypts everything with the new key.
- **Where:** `core/idscan/faces.py`, `core/management/commands/rotate_face_key.py`.

### Admin accounts were protected by a password only
- **Admins now do the face scan too:** `FACE_LOGIN_EXEMPT_SUPERUSERS` is now `False`.
- **Django's `/admin/` no longer has its own password-only login:** visitors are sent to the normal REUSE login (password + face).
- **No more default admin password:** `create_reuse_admin` used to create `admin@reuse.com` / `admin123`. It now requires `REUSE_ADMIN_PASSWORD` and refuses weak passwords.
- **Where:** `core/registration_config.py`, `reuse_project/urls.py`, `core/management/commands/create_reuse_admin.py`.

### Staff could take over other staff accounts
- **Problem:** a staff member could change another staff member's email, reset their password, and take the account over.
- **Fix:** only a **superuser** can edit, deactivate, delete or reset the face login of a staff account.
- Staff can still manage ordinary student and faculty accounts.
- **Where:** `core/views_admin.py`.

### Debug mode was on while the site was public
- **Problem:** with debug mode on, any server error showed a detailed debug page to visitors.
- **Fix:** the public (ngrok) server now runs with debug off.
- **New setting:** `DJANGO_SERVE_MEDIA=1` keeps item and profile photos working with debug off.
- **Errors still print** in the server terminal.
- **How to run it:** see "Sharing it through ngrok" in the README.
- **Where:** `reuse_project/settings.py`, `reuse_project/urls.py`.

---

## 2. Wrong information fixed

### "Due Soon" label
- **Problem:** every active borrowing showed "Due Soon", even one due in 10 days.
- **Fix:** "Due Soon" now shows only in the last 24 hours before the due time. Otherwise it shows "Active".
- **Where:** `core/serializers.py`.

### SMS device setting typo
- **Problem:** `.env` had `TEXT_DEVICE_ID` instead of `TEXTBEE_DEVICE_ID`, so the chosen phone was ignored.
- **Fix:** renamed. SMS now goes through the phone named in that setting.

### Leftovers removed
- The unused `FACE_S3_BUCKET` setting in `.env`.
- Old cached files from deleted code (`face_aws`, `tests_identity`).

---

## 3. New feature: one account with both roles (borrower + admin)

- **Staff can now use the borrower pages:** Browse, My Requests, My Borrowings, Profile, Notifications.
- **Switching sides:**
  - **Admin View** button on the borrower side.
  - **User View** button and sidebar item on the admin side.
- **After login,** staff still land on the admin dashboard.
- **Safeguard:** an admin can **never** approve, reject, confirm pickup or confirm the return of **their own** request. Another admin has to do it.
  - On their own rows, the admin tables show a note instead of buttons.
  - The rule also applies to Django's `/admin/` bulk actions.
  - They can still cancel their own request from the borrower side.
- **Account given both roles:** the faculty account `24-36652@g.batstate-u.edu.ph` was made staff (not superuser).
- **Where:** `core/views_pages.py`, `core/services.py`, `core/face_login.py`, `templates/base_app.html`, `templates/admin/base_admin.html`, `templates/admin/requests.html`, `templates/admin/borrowings.html`.

---

## 4. Borrowing rules fixed

### Reservations no longer lock stock forever
- **New setting:** `PICKUP_GRACE_HOURS` (default **24**) in `settings.py`.
- **Not picked up in time:** an approved reservation is canceled 24 hours after the requested borrow time, and its units go back into stock.
- **Not reviewed in time:** a pending request is closed with a message.
- In both cases the borrower is notified.
- **This runs** inside `python manage.py process_due_notifications`.

### Late requests can't be approved
- Once the borrow time is more than 24 hours past, the request can't be approved. Reject it, or ask the borrower for a new one.

### Deactivating an account frees its stock
- Its pending requests are canceled and its reservations are released.
- Items already picked up are not affected; they still have to come back.
- Works from both the admin dashboard and Django's `/admin/`.

### No lending archived items or deactivated accounts
- They can't be approved or picked up.

### Return condition is checked
- Only real conditions (New, Good, Fair, Poor) are accepted. Before, any text was saved.

- **Where:** `core/services.py`, `core/views_admin.py`, `core/admin.py`, `core/management/commands/process_due_notifications.py`.

---

## 5. New settings and commands at a glance

| Name | What it does |
|---|---|
| `FACE_TEMPLATE_KEY=<new>,<old>` | Allows two keys while changing the face encryption key. |
| `python manage.py rotate_face_key` | Re-encrypts all stored faces with the first key. |
| `REUSE_ADMIN_PASSWORD` | Required by `create_reuse_admin`; there is no default anymore. |
| `FACE_LOGIN_EXEMPT_SUPERUSERS` | Now `False`: admins do the face scan. |
| `PICKUP_GRACE_HOURS` | Hours after the borrow time before a request or reservation is closed (24). |
| `DJANGO_SERVE_MEDIA=1` | Serves uploaded photos when debug is off (demos only). |
| `DUE_SOON_HOURS` | Now also controls the "Due Soon" label for borrowers (24). |

---

## 6. Tests added

- **`core/tests_security.py`:** covers every fix above:
  - the face bypass is blocked;
  - key rotation;
  - the `/admin/` login redirect;
  - no default admin password;
  - "Due Soon" labels;
  - both roles and the own-request safeguard;
  - staff-account protection;
  - expiry of old requests;
  - deactivation releasing stock;
  - archived items and deactivated users;
  - the return-condition check.
- **Updated:** two existing tests that assumed admins skip the face scan.
- **Result:** 190 tests, all passing.

---

## 7. Things that need a person

- **Run the scheduled command once.** `python manage.py process_due_notifications`
  - Two old requests will be closed: **R00009** (pending) and **R00008** (reserved, never picked up).
  - Those borrowers get an email and SMS.
- **Schedule it** every 10–15 minutes (Windows Task Scheduler), so reminders and expiry happen on their own.
- **Set up a second admin.** Your own requests need another admin to approve them.
  - `admin@reuse.com` has no face on file yet and probably isn't a real mailbox.
  - Give it a real email, or make another real person staff.
- **Use the `https://` ngrok link** while the server runs with debug off. `http://127.0.0.1:8000` won't keep you logged in.

---

## 8. Still open (not changed yet)

- **Borrowing limits:** maximum loan length, maximum quantity, maximum open requests, and blocking users with overdue items. These need the limits decided first.
- **Sign-up doesn't prove the person is the one on the ID:** add a live selfie at registration.
- **Stronger login limits:** a shared cache, a per-account limit, and the real client IP behind a proxy.
- **Account enumeration:** password reset says whether an email is registered.
- **No per-IP limit** on the code-check endpoints.
- **Email and SMS are sent while the page waits:** move sending to the background.
- **Item save can overwrite stock counts:** saving an item can overwrite reserved and borrowed counts that changed a moment earlier.
- **HTTPS headers** for real hosting: HSTS, the HTTPS redirect, a Content Security Policy.
- **Item condition is tracked for the whole item,** not per unit.
- **Overdue reminders are sent only once.**
- **Third-party content:**
  - item photos look like downloads from Google Images: replace or credit them;
  - add the font license file (`OFL.txt`);
  - credit the OpenCV face models in the README.
