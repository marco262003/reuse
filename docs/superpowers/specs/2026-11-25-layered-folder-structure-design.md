# REUSE folder restructure: design

Date: 2026-11-25. Status: waiting for approval. Nothing has been moved yet.

## Why

The owner wants to open the project and find, from the folder names alone, where the logic, the framework setup, the design (HTML, CSS, JS), the database, the API and the outside services (AWS and the rest) live. Folders say what kind of code a file is; file names say which feature it belongs to. The owner chose this target tree and asked that it not be replaced with a different architecture.

## Goals

1. The project matches the target tree below, with real files moved and every reference updated.
2. Behavior stays the same: every URL, page, API answer, email and SMS text, audit label, permission check and database table is unchanged.
3. Every rule (code that changes data or decides yes or no) lives in `core/logic/`. `core/api/` and `core/pages/` only read the request, call logic, and return JSON or HTML.

## Non-goals

- No new features, URL changes, dependency changes or new migrations.
- The `core` app keeps its name, and the project stays a single Django app. Splitting it into several apps would rename tables in the live database.
- Historical records keep their old paths: `docs/CHANGES_SECURITY_REVIEW.md` and everything under `docs/superpowers/`.

## Anti-goals (a failure even if the app runs)

- **Old and new copies side by side.** No compatibility files that re-export old paths. Old files are removed, so a missed reference fails loudly instead of quietly using a stale copy.
- **Any write to the real `reuse` database during the work or the checks**, or any real email, SMS or S3 upload.
- **A new migration file.**
- **Any change to a message, an audit label or the shape of an API answer.**

## Facts this design rests on (checked 2026-11-25)

- **Database:** PostgreSQL 18.6, database `reuse`, migrations 0001 to 0007 all applied. Migration 0001 refers to `core.models.UserManager`, so that name must stay importable from `core.models`. The database user can create databases, so checks can run on a throwaway copy.
- **`.env` holds live keys** for EmailJS, TextBee and AWS S3 (bucket `reuseiduploads`). `settings.py` loads `.env` with `setdefault`, so variables set in the shell take priority. The project's own `verify` skill already uses this to isolate test runs.
- **Starting point:** all 218 Python tests and all 13 JS tests (`node --test jstests`) pass.
- **Git:** branch `reuse-system-update`, with 34 changed or untracked files. No other Claude session is running.
- **Logger names follow module paths** (`getLogger(__name__)`). Two tests check log output by logger name (`core.security`, `core.idscan.storage`). `LOGGING` in settings configures no `core.*` logger, so renamed loggers lose nothing.
- **`templates/admin/` holds the custom dashboard's templates.** None of the names collide with Django admin's own templates.

## Approaches

| | Approach | Outcome |
|---|---|---|
| A | Folders by kind of code (logic, api, pages, models, integrations), with feature names inside | **Chosen by the owner** |
| B | Folders by feature (accounts/, borrowing/, inventory/) | Rejected: "where is the database?" or "where is AWS?" has no single answer, and the admin pages span every feature |
| C | Several Django apps | Rejected: moving the custom User model to another app renames tables and rewrites migrations on the live database |

## File map

### Python

| Now | After | How |
|---|---|---|
| `core/models.py` | `core/models/` package (see the model split below) | split |
| `core/services.py` | `core/logic/borrowing.py` | move; in step 2 it also receives the item-save rules |
| (new) | `core/logic/accounts.py` | new in step 2 (see below) |
| `core/registration.py` | `core/logic/registration.py` | move |
| `core/registration_fields.py` | `core/logic/registration_fields.py` | move (not listed in the tree; it's the list of sign-up field rules, so it belongs in logic) |
| `core/face_login.py` | `core/logic/face_login.py` | move |
| `core/notifications.py` | `core/logic/notifications.py` | move |
| `core/analytics.py` | `core/logic/analytics.py` | move |
| `core/names.py` | `core/logic/names.py` | move |
| `core/validators.py` | `core/logic/validators.py` | move; gains the shared image check in step 2 |
| `core/security.py` | `core/logic/security.py` | move (it includes the client-address middleware, so the settings entry is updated) |
| `core/api.py` | `core/api/responses.py` | move; in step 2 it also receives `service_fail` |
| `core/api_auth.py` | `core/api/auth.py` | move, then the account rules leave for `logic/accounts.py` |
| `core/api_data.py` | `core/api/data.py` | move |
| `core/api_registration.py` | `core/api/registration.py` | move |
| `core/serializers.py` | `core/api/serializers.py` | move |
| `core/views_pages.py` | `core/pages/user.py` | move |
| `core/views_admin.py` | `core/pages/staff.py` | move, then the account and item-save rules leave for logic |
| `core/idscan/storage.py` | `core/integrations/aws_s3.py` | move |
| `core/idscan/local_storage.py` | `core/integrations/aws_s3_local.py` | move |
| `core/emailjs_backend.py` | `core/integrations/email_emailjs.py` | move |
| `core/sms.py` | `core/integrations/sms_textbee.py` | move |
| `core/storage.py` | `reuse_project/static_storage.py` | move (not in the tree; only settings uses it. The new name keeps it from being confused with S3 storage) |
| `core/registration_config.py` | `reuse_project/registration_config.py` | move |
| `core/testing.py` | `core/tests/testing.py` | move |
| `core/tests.py` | `core/tests/test_core.py` | move |
| `core/tests_<name>.py` (7 files) | `core/tests/test_<name>.py` | move |
| `core/idscan/` (`__init__`, faces, liveness, mapping, ocr, preprocess) | unchanged | |
| `core/admin.py`, `apps.py`, `urls.py`, `management/`, `migrations/` | unchanged | only imports are updated; migrations are not touched at all |

New packages get an `__init__.py`: `core/models`, `core/logic`, `core/api`, `core/pages`, `core/integrations`, `core/tests`. Only `core/models/__init__.py` has content: it imports every model, plus `UserManager`, `ItemQuerySet` and `next_public_id`, so Django and migration 0001 find them under `core.models`. The other packages re-export nothing, so each module has exactly one import path.

### Model split

Each file imports only from the files listed above it, so no file imports in a loop.

| File | Contents |
|---|---|
| `accounts.py` | UserType, UserManager, User, PasswordResetCode |
| `inventory.py` | Category, Condition, ItemQuerySet, Item, ItemSubscription |
| `borrowing.py` | Counter, next_public_id, RequestStatus, Reason, BorrowRequest, BorrowingStatus, Borrowing |
| `notifications.py` | NotificationType, Notification, DeliveryChannel, DeliveryStatus, Delivery |
| `registration.py` | RegistrationDraft, IDSide, IDDocument, VerificationKind, VerificationOutcome, VerificationRecord |
| `audit.py` | AuditLog |

The app label stays `core`, so the table names, content types and permissions don't change. `makemigrations --check` must report no changes.

### Templates

| Folder | Files |
|---|---|
| `templates/auth/` | base_auth, login, create_account, reset_password, change_password |
| `templates/user/` | base_app, dashboard, browse, my_requests, borrowed, profile, notifications |
| `templates/admin/` and `templates/partials/` | unchanged |

### Static files

| Folder | Files |
|---|---|
| `static/js/shared/` | api, common, shell, slots, items-ui |
| `static/js/auth/` | login, register, auth, autofill, id_upload, face_scan |
| `static/js/user/` | dashboard, browse, requests, borrowed, notifications, profile |
| `static/js/admin/` | charts |

`static/css/`, `static/img/` and `static/fonts/` stay as they are. The fonts folder isn't in the tree, but the CSS refers to it by relative path.

### Docs

`DESIGN_INTEGRATION.md` and `POSTGRES_SETUP.md` move to `docs/`.

## References to update

- **About 96 imports between `core` modules**, including the management commands and the tests.
- **`settings.py`:**
  - `core.security.real_client_address` becomes `core.logic.security.real_client_address`
  - `core.storage.VersionedStaticStorage` becomes `reuse_project.static_storage.VersionedStaticStorage`
  - `core.emailjs_backend.EmailJSBackend` becomes `core.integrations.email_emailjs.EmailJSBackend`
  - `from core.registration_config import *` becomes `from reuse_project.registration_config import *`

  These stay the same: `INSTALLED_APPS` (`core`), `AUTH_USER_MODEL` (`core.User`), and `OCR_PROVIDER`/`FACE_PROVIDER` (`core.idscan.*`, because idscan doesn't move).
- **Module names written inside the tests:**
  - `core.notifications.*` becomes `core.logic.notifications.*`
  - `core.registration._find_portrait` becomes `core.logic.registration._find_portrait`
  - `core.testing.Fake*` becomes `core.tests.testing.Fake*`
  - `core.emailjs_backend.EmailJSBackend` becomes `core.integrations.email_emailjs.EmailJSBackend`
  - `core.api_auth.send_sms` becomes `core.logic.accounts.send_sms`
  - The log checks on `core.security` and `core.idscan.storage` become `core.logic.security` and `core.integrations.aws_s3`
- **Templates:**
  - The 10 template names passed to `render()` in `pages/user.py`
  - The 10 `{% extends %}` lines in the user and auth pages
  - The 23 `{% static 'js/…' %}` references in 13 templates
- **JS tests:** the 2 `require("../static/js/…")` paths in `jstests/`.
- **Living docs and comments that name old paths:**
  - README (the folder map and 2 references to `POSTGRES_SETUP.md`)
  - `docs/REGISTRATION_AND_FACE_LOGIN.md`
  - Comments in `settings.py`, `idscan/mapping.py` and the pages
- **URLs don't change.** Every address in `core/urls.py` and `reuse_project/urls.py` stays the same, because the JS and the links in already-sent emails depend on them.

## Step 2: rules move into `core/logic/`

The functions move with their bodies unchanged. Only the request and response handling stays behind in `api/` and `pages/`.

**`logic/accounts.py` (new) receives:**
- **Email verification:** the token salt, `make_verify_token`, `read_verify_token`, `send_verification_email`, and marking an account verified (now inside the `verify_email` page, along with the in-app notice it creates).
- **Password reset:**
  - finding the account by email or mobile number
  - hashing a code
  - sending a code by email or SMS
  - issuing a code (cooldown, hourly limit, saving it, and deleting it again if sending fails)
  - checking a code (attempt limit, expiry, constant-time comparison, single use)
  - the reset session window and the `reset_session_valid` check
  - setting the new password (save it, end the user's other sessions, audit)
- **Changing the password:** check the current one, set the new one, audit. Keeping the current browser session alive stays in the endpoint, because it acts on the request.
- **Profile photo:** check the file, then replace the stored photo.
- **Staff actions on accounts (from `pages/staff.py`):**
  - the "only a superuser may change a staff account" rule
  - reading and checking the add/edit user form
  - creating an account and sending its welcome email
  - updating an account
  - deleting an account (refused for your own account and for accounts with borrowing history)
  - resetting someone's face login
  - deactivating an account (end sessions, cancel open requests, audit)
  - reactivating an account
- **The Django admin's "deactivate accounts" action** (`core/admin.py`) uses the same deactivate function as the dashboard. Today the same steps are written out in both places.

**Other moves in step 2:**
- **Item saving:** the item create/edit rules in `pages/staff.py` move to `logic/borrowing.py`. That covers the locked row, the quantity checks, the "back in stock" notices and the audit entry. The page keeps showing the same messages.
- **Image checks:** the profile photo and the item photo are checked by the same steps today (5 MB limit, JPG/PNG/WEBP, a readable image). That becomes one function in `logic/validators.py`, which takes each caller's exact messages, so the wording doesn't change. (An earlier message called this "photo shrinking". It's a check, not a resize.)
- **`service_fail`** moves from `api/registration.py` to `api/responses.py`, so `api/auth.py` no longer imports from another endpoint file. `service_call` in `api/data.py` stays as it is: it always includes `"code"` in its answer, and `service_fail` doesn't, so merging them would change the API's answers.

**What emails look like afterwards:** email is sent only from logic. Account emails come from `accounts.py`, the sign-in code from `face_login.py`, and notifications from `notifications.py`. Nothing in `api/` or `pages/` sends email.

**These stay where they are, on purpose,** because they're one-line updates or display-only choices and moving them wouldn't make anything easier to find:
- the per-visitor rate limits in `api/auth.py`: failed logins, reset-code requests per address, and the resend-verification cooldown. They're keyed on the visitor's address and the cache, so they protect the endpoint itself rather than express an account rule.
- marking notifications as read (`api/data.py`)
- signing up for "notify me when available" (`api/data.py`)
- the archive/activate item toggle and the return-condition-to-repair mapping (`pages/staff.py`)
- all list, filter and dashboard queries

## How this gets checked

**Before anything moves:** three new tests are added that cover what today's tests miss. They must pass on the current code first.
1. Every module name written in `settings.py` and `registration_config.py` can actually be loaded.
2. Every page opens (status 200) for the right kind of visitor: guest, user or staff.
3. Every file named in a `{% static %}` tag in any template exists.

**After each phase:**
- `manage.py check`
- `makemigrations --check --dry-run`, which must report no changes
- the full Python test suite (218 plus the new tests)
- `node --test jstests` (13)
- importing every module under `core`, which catches errors in modules no test loads
- a search for any leftover old path outside the historical docs

**At the end:**
- **Real database, read-only:** `showmigrations core` must show 0001 to 0007 applied and nothing pending. Nothing is written.
- **Throwaway database:** create `reuse_restructure_check` on the same PostgreSQL server, then `migrate`, `seed_demo`, and a staff account.
- **Server:** run it on 127.0.0.1:8765 with `EMAILJS_SERVICE_ID`, `TEXTBEE_API_KEY`, `ID_BUCKET` and the AWS keys set to empty for that process only. Emails print to the terminal, SMS is skipped, and S3 is replaced by the local stand-in.
- **In a real browser:**
  - The login and create-account pages load with all their scripts, with no missing files and no browser errors.
  - User workflow: dashboard, browse, request an item, my requests, notifications, profile.
  - Admin workflow: dashboard, analytics charts, approve the request, confirm pickup, confirm return, user list and detail, add a user, deactivate and reactivate them, reset a face.
  - Every static file loads, and the server log shows no errors.

  The face scan needs a camera, so test sessions are created from the shell, the way the project's `verify` skill does it.
- **Clean-up:** drop the throwaway database and stop the server.
- **The owner checks these once by hand,** because they can't be checked without real services: a live face scan with the camera, an ID upload to the real S3 bucket, and one real EmailJS email and one TextBee SMS.

## Checkpoint and commits

1. Check the files about to be committed for secrets. `.env`, `db.sqlite3`, `idscan_models/` and `media/profiles/` are git-ignored and stay out.
2. Commit the current working tree on `reuse-system-update` as the checkpoint.
3. Create the branch `restructure-folders`, with one commit per verified phase: (0) safety tests, (1) moves, (2) rules into logic, (3) docs.
4. Push nothing.

To roll back: `git checkout reuse-system-update`.

## Calls made in this design (the owner should check these)

1. `registration_fields.py` goes to `logic/`. `core/storage.py` becomes `reuse_project/static_storage.py`.
2. Test files are renamed to the usual `test_*.py` pattern (`tests.py` becomes `test_core.py`).
3. Step 2 also moves the item-save rules into `logic/borrowing.py`, beyond `accounts.py`, because the tree says logic holds every rule.
4. The small updates and the per-visitor rate limits listed above stay where they are.
5. Reactivation keeps its two existing audit labels. The dashboard writes `account_activated` and the Django admin writes `account_reactivated`. Each caller passes its own label, so the audit log reads exactly as before.
6. `ServiceError` and `audit()` stay in `logic/borrowing.py`, even though accounts, registration and face login use them. Moving them would mean adding a file the tree doesn't have.
7. All checks run on a throwaway database with outside services switched off. The real database is only read.
8. There are no compatibility files for old import paths.

## Left to the builder

- Exact function names inside `logic/accounts.py`
- The order of moves within a phase
- Relative imports inside `core`, as today. Tests use absolute `core.…` imports.

## Known issues kept as they are (reported at the end)

- The two reactivation audit labels (call 5).
- `idscan/mapping.py` imports `logic/names.py`, so an engine file reads a rule file. `names.py` is pure Python, so nothing imports in a loop.
- The historical docs keep the old paths.

## Update 2026-11-25: scope trimmed (owner ran ponytail ultra)

The target tree is built unchanged. These additions beyond the tree are dropped because they don't serve findability:
- the item-save rules move, the shared image check, and the `service_fail` move
- moving `core/storage.py` (it stays in `core/`)
- moving the profile photo and reactivation into `accounts.py`

`logic/accounts.py` holds email verification, password reset and change, and the staff actions on accounts, including the one deactivation function that the dashboard and the Django admin share.
