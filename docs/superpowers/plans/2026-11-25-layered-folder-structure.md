# REUSE Layered Folder Restructure Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Reorganize REUSE into folders by kind of code (models, logic, api, pages, integrations, tests, grouped templates and scripts) with identical behavior, then move the account rules and the item-save rules into `core/logic/`.

**Architecture:** One Django app (`core`) whose modules move into subpackages with `git mv`, so no copy is left at an old path. `core/models/` becomes a package that re-exports every model under `core.models`, which keeps migrations, table names and `AUTH_USER_MODEL` unchanged. Safety tests are added first and must pass before and after every task. The test count must stay exact, so a test file that silently stops being discovered is caught.

**Tech Stack:** Python 3.14.8 (`.venv`), Django 5.2.19, PostgreSQL 18.6, Pillow, boto3, Node test runner for `jstests/`.

**Spec:** `docs/superpowers/specs/2026-11-25-layered-folder-structure-design.md`

**Scope trim (2026-11-25, owner ran ponytail ultra):** these parts are dropped because they don't help find things.
- Task 12 (item-save rules) is dropped.
- Task 10 moves only email verification, password reset and password change. The profile photo, the shared image check and `service_fail` stay where they are.
- Task 11 moves the staff account actions plus deactivation (shared by the dashboard and the Django admin). Reactivation stays inline.
- Task 7 moves only `registration_config.py`; `core/storage.py` stays.
- New tests: the 8 Task 1 guards, `ResendVerificationTests`, and the Django-admin deactivation test (expected totals: 226, then 227, then 228).

## Global Constraints

- **Shell:** all commands run in Git Bash from `/c/Users/User/Desktop/REUSE/reuse`. Variables don't carry over from one Bash call to the next, so put every variable on the same command line as the command that needs it.
- **`RUN` means this exact prefix:** `env TEXTBEE_API_KEY= EMAILJS_SERVICE_ID= AWS_ACCESS_KEY_ID= AWS_SECRET_ACCESS_KEY= .venv/Scripts/python.exe`. The empty values override the live keys in `.env`, so no real SMS, email or S3 call can happen. Never run Python for this work without it.
- **`TEST`** is `RUN manage.py test core --noinput 2>&1 | tail -4`. It must print `Ran <N> tests` and `OK`, with N as stated in each task.
- **`CHECKS`** is all three of:
  - `RUN manage.py check`, which prints `System check identified no issues (0 silenced).`
  - `RUN manage.py makemigrations --check --dry-run`, which prints `No changes detected`
  - `node --test jstests`, which prints `ℹ pass 13` and `ℹ fail 0`
- **Moves:** use `git mv` for every move and rename. Leave no file behind at an old path. Add no compatibility file that re-exports old paths.
- **No new migrations, dependencies or URL changes.** The app label stays `core`. `core/migrations/` is never edited.
- **Behavior is identical:** every user-visible message, audit `action` string, JSON key and redirect stays the same. Function bodies move unchanged, except for the lines named in a task.
- **Imports:** inside `core`, use relative imports (`from ..models import Item`, `from .borrowing import audit`). Tests use absolute imports (`from core.models import Item`).
- **The real `reuse` database is read-only for this work.** The test runner's `test_reuse` database and the Task 14 throwaway database `reuse_restructure_check` are the only databases written.
- **Commits:** after each task, commit only once its checks pass. Use a message `refactor: <task title>` (Task 1: `test: …`), ending with the line `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Never push.
- **Stop rule:** if a check fails in a way this plan does not predict, stop and report it. Never weaken a test to make it pass.

## Review Focus

These are the failure modes the spec implies but the existing 218 tests do not exercise. Each is pinned by a test in Task 1:
1. **A module name written only in settings stops loading after a move.** This covers the EmailJS backend, the static-file storage, the client-address middleware, and the OCR and face providers. The site should still start, and production email should still send. Pinned by `test_every_module_path_named_in_the_settings_loads`.
2. **A page no existing test opens points at a moved template.** This covers browse, profile, staff analytics, user detail and change-password. Every page should still render. Pinned by `test_guest_pages`, `test_borrower_pages` and `test_staff_dashboard_pages`.
3. **A `{% static %}` path still names a script or image at its old location.** The page would load but its buttons would do nothing. Pinned by `test_every_static_file_a_template_names_exists`.
4. **A module no test imports is broken by a moved import.** This covers the `fetch_face_models`, `rotate_face_key` and `seed_demo` commands and `aws_s3_local`. Commands should still run. Pinned by `test_every_module_imports`.
5. **The Django admin at `/admin/` breaks after the models split or the admin import changes.** Each model's admin list should still open. Pinned by `test_django_admin_pages`.

Model changes that sneak in are pinned by `test_models_match_the_migrations`.

---

## Path map (old to new; used by Tasks 2 to 9)

| Old | New |
|---|---|
| `core/tests.py`, `core/tests_<x>.py` | `core/tests/test_core.py`, `core/tests/test_<x>.py` |
| `core/testing.py` | `core/tests/testing.py` |
| `core/models.py` | `core/models/{__init__,accounts,inventory,borrowing,notifications,registration,audit}.py` |
| `core/idscan/storage.py` | `core/integrations/aws_s3.py` |
| `core/idscan/local_storage.py` | `core/integrations/aws_s3_local.py` |
| `core/emailjs_backend.py` | `core/integrations/email_emailjs.py` |
| `core/sms.py` | `core/integrations/sms_textbee.py` |
| `core/services.py` | `core/logic/borrowing.py` |
| `core/{registration,registration_fields,face_login,notifications,analytics,names,validators,security}.py` | `core/logic/<same name>.py` |
| `core/api.py` | `core/api/responses.py` |
| `core/api_auth.py`, `api_data.py`, `api_registration.py` | `core/api/auth.py`, `data.py`, `registration.py` |
| `core/serializers.py` | `core/api/serializers.py` |
| `core/views_pages.py`, `core/views_admin.py` | `core/pages/user.py`, `core/pages/staff.py` |
| `core/registration_config.py` | `reuse_project/registration_config.py` |
| `core/storage.py` | `reuse_project/static_storage.py` |

These stay where they are: `core/admin.py`, `apps.py`, `urls.py`, `management/`, `migrations/`, and `core/idscan/` (`__init__`, faces, liveness, mapping, ocr, preprocess).

---

### Task 1: Checkpoint, isolated baseline, safety-net tests

**Files:**
- Create: `core/tests_structure.py`

**Interfaces:**
- Produces: the 8 test methods below. Task 2 moves the file to `core/tests/test_structure.py`, and Task 7 edits one path in it.

- [ ] **Step 1: Check the checkpoint for secrets.** Run `git add -A && git status --porcelain`. No line may name `.env`, `db.sqlite3`, `idscan_models/` or `media/` (`.env.example` is allowed). Then run `git diff --cached -- .env.example`. Every value it adds must be empty or an obvious placeholder. If a real key appears, run `git reset` and stop.
- [ ] **Step 2: Commit the checkpoint on `reuse-system-update`.** Run `git commit -m "chore: checkpoint before folder restructure"`, with the Co-Authored-By line.
- [ ] **Step 3: Create the work branch.** Run `git switch -c restructure-folders`.
- [ ] **Step 4: Run the isolated baseline.** Run `TEST`. Expected: `Ran 218 tests`, `OK`. Any other result: stop and report it, because the isolation changed an outcome.
- [ ] **Step 5: Write `core/tests_structure.py`.**

```python
"""Guards for the folder restructure: things the other tests never load."""
import importlib
import pkgutil
import re
import time
from io import StringIO
from pathlib import Path

from django.conf import settings
from django.contrib import admin
from django.contrib.staticfiles import finders
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils.module_loading import import_string

import core
import reuse_project
from core.models import User

ROOT = Path(settings.BASE_DIR)
SETTINGS_FILES = [ROOT / "reuse_project" / "settings.py", ROOT / "core" / "registration_config.py"]
DOTTED = re.compile(r"""["']((?:core|reuse_project)\.[A-Za-z_][\w.]*)["']""")
PASSWORD = "Strong@123"


def load(path):
    try:
        return importlib.import_module(path)
    except ImportError:
        return import_string(path)


class SettingsPathTests(SimpleTestCase):
    def test_every_module_path_named_in_the_settings_loads(self):
        paths = {p for f in SETTINGS_FILES for p in DOTTED.findall(f.read_text(encoding="utf-8"))}
        paths.discard(settings.AUTH_USER_MODEL)  # "core.User" is app_label.Model, not a module path
        self.assertGreaterEqual(len(paths), 7)
        for path in sorted(paths):
            with self.subTest(path=path):
                self.assertIsNotNone(load(path))


class EveryPageOpensTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.member = User.objects.create_user(
            email="page.member@g.batstate-u.edu.ph", password=PASSWORD, first_name="Page", last_name="Member",
            mobile="+639175550001", is_email_verified=True)
        cls.staff = User.objects.create_superuser("page.staff@reuse.com", PASSWORD, first_name="Page", last_name="Staff")

    def assertOpens(self, urls):
        for url in urls:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)

    def test_guest_pages(self):
        self.assertOpens(["/login/", "/create-account/", "/reset-password/"])
        session = self.client.session
        session["reset_user_id"], session["reset_expires"] = self.member.pk, time.time() + 600
        session.save()
        self.assertOpens(["/change-password/"])

    def test_borrower_pages(self):
        self.client.force_login(self.member)
        self.assertOpens(["/dashboard/", "/browse/", "/requests/", "/borrowed/", "/profile/", "/notifications/"])

    def test_staff_dashboard_pages(self):
        self.client.force_login(self.staff)
        self.assertOpens([
            "/admin-dashboard/", "/admin-dashboard/analytics/", "/admin-dashboard/items/", "/admin-dashboard/requests/",
            "/admin-dashboard/borrowings/", "/admin-dashboard/returns/", "/admin-dashboard/users/",
            "/admin-dashboard/users/new/", f"/admin-dashboard/users/{self.member.pk}/", "/admin-dashboard/notifications/",
        ])

    def test_django_admin_pages(self):
        self.client.force_login(self.staff)
        self.assertOpens([reverse(f"admin:{m._meta.app_label}_{m._meta.model_name}_changelist") for m in admin.site._registry])


class StaticFilesTests(SimpleTestCase):
    def test_every_static_file_a_template_names_exists(self):
        names = set()
        for page in (ROOT / "templates").rglob("*.html"):
            names.update(re.findall(r"""{%\s*static\s+['"]([^'"]+)['"]""", page.read_text(encoding="utf-8")))
        self.assertGreaterEqual(len(names), 20)
        self.assertEqual(sorted(n for n in names if not finders.find(n)), [])


class EveryModuleImportsTests(SimpleTestCase):
    def test_every_module_imports(self):
        failures = []
        for package in (core, reuse_project):
            for info in pkgutil.walk_packages(package.__path__, package.__name__ + ".", onerror=failures.append):
                try:
                    importlib.import_module(info.name)
                except Exception as exc:  # noqa: BLE001
                    failures.append(f"{info.name}: {exc!r}")
        self.assertEqual(failures, [])


class MigrationsTests(TestCase):
    def test_models_match_the_migrations(self):
        out = StringIO()
        try:
            call_command("makemigrations", "--check", "--dry-run", stdout=out, stderr=out)
        except SystemExit:
            self.fail("Models changed without a migration:\n" + out.getvalue())
```

- [ ] **Step 6: Run `TEST`.** Expected: `Ran 226 tests`, `OK`. These are guards, so they must pass on today's code. A failure means a bug exists today: stop and report it instead of fixing it.
- [ ] **Step 7: Commit.** Run `git add core/tests_structure.py && git commit -m "test: guards for the folder restructure"`, with the Co-Authored-By line.

---

### Task 2: Move the tests into the `core/tests/` package

**Files:**
- Create: `core/tests/__init__.py` (empty)
- Move (git mv):
  - `core/tests.py` → `core/tests/test_core.py`
  - `core/tests_analytics.py` → `core/tests/test_analytics.py`
  - `tests_emailjs` → `test_emailjs`
  - `tests_face_login` → `test_face_login`
  - `tests_idscan` → `test_idscan`
  - `tests_names` → `test_names`
  - `tests_registration` → `test_registration`
  - `tests_security` → `test_security`
  - `core/tests_structure.py` → `core/tests/test_structure.py`
  - `core/testing.py` → `core/tests/testing.py`

**Interfaces:**
- Produces: the test helpers live at `core.tests.testing` (`picture`, `frame`, `lines`, `fake_storage`, `FakeOCR`, `FakeFaces`, `FAKE_ENGINES`, `ANA`, `BEN`, `template_for`). `FAKE_ENGINES` maps to `"core.tests.testing.FakeOCR"` and `"core.tests.testing.FakeFaces"`.

- [ ] **Step 1: Make the moves.** Run all the `git mv` commands above.
- [ ] **Step 2: Run `TEST`.** Expected: errors such as `ImportError: attempted relative import` and `ModuleNotFoundError`.
- [ ] **Step 3: Rewrite every relative import in `core/tests/*.py` as an absolute `core.` import.** That includes the imports inside functions:
  - `from . import services` becomes `from core import services`
  - `from .api_auth import …` becomes `from core.api_auth import …`
  - `from .testing import …` becomes `from core.tests.testing import …`
  - `from .tests_face_login import …` becomes `from core.tests.test_face_login import …`

  In `testing.py`, `from .idscan import faces, storage` becomes `from core.idscan import faces, storage`, and the same applies for `.idscan.ocr`. Replace the string `"core.testing.` with `"core.tests.testing.` in `testing.py` (`FAKE_ENGINES`) and in `test_idscan.py` (the `override_settings` call).
- [ ] **Step 4: Run `TEST`.** Expected: `Ran 226 tests`, `OK`. The same count proves every file is still discovered. Then run `grep -rnE "^\s*from \.|\"core\.testing\." core/tests/`, which must print nothing. Then run `ls core/tests*.py core/testing.py 2>&1`, which must print `No such file`.
- [ ] **Step 5: Run `CHECKS`, then commit** ("move the tests into core/tests").

---

### Task 3: Split `models.py` into the `core/models/` package

**Files:**
- Create: `core/models/__init__.py`, `accounts.py`, `inventory.py`, `borrowing.py`, `notifications.py`, `registration.py`, `audit.py`
- Delete: `core/models.py`. Its largest part moves with `git mv core/models.py core/models/accounts.py`, which keeps the history.

**Interfaces:**
- Produces: every name currently importable from `core.models` stays importable from `core.models`. That includes `UserManager` (migration 0001 uses `core.models.UserManager`), `ItemQuerySet` and `next_public_id`.

- [ ] **Step 1: Split the classes in their current order, keeping the comments.**

| File | Contents |
|---|---|
| `accounts.py` | UserType, UserManager, User, PasswordResetCode |
| `inventory.py` | Category, Condition, ItemQuerySet, Item, ItemSubscription |
| `borrowing.py` | Counter, next_public_id, RequestStatus, Reason, BorrowRequest, BorrowingStatus, Borrowing |
| `notifications.py` | NotificationType, Notification, DeliveryChannel, DeliveryStatus, Delivery |
| `registration.py` | RegistrationDraft, IDSide, IDDocument, VerificationKind, VerificationOutcome, VerificationRecord |
| `audit.py` | AuditLog |

  Each file imports the Django names it uses. Cross-file imports only go upward in this list:
  - `inventory` imports `from .accounts import User`
  - `borrowing` imports `User` and `Item`
  - `notifications` imports `User`, `Item`, `BorrowRequest` and `Borrowing`
  - `registration` and `audit` import `User`
- [ ] **Step 2: Write `core/models/__init__.py`.** It needs a one-line docstring and explicit imports of every class, plus `UserManager`, `ItemQuerySet` and `next_public_id`. Use 6 `from .<file> import …` lines, in the order of the table.
- [ ] **Step 3: Run `CHECKS`.** Expected: `No changes detected`, which shows the database schema is untouched.
- [ ] **Step 4: Run `TEST`.** Expected: `Ran 226 tests`, `OK`. Then run `ls core/models.py`, which must fail with `No such file`.
- [ ] **Step 5: Commit** ("split models into core/models").

---

### Task 4: Move the outside-service adapters into `core/integrations/`

**Files:**
- Create: `core/integrations/__init__.py` (empty)
- Move: the 4 integration rows of the path map
- Modify:
  - `core/registration.py`, `core/notifications.py`, `core/api_auth.py` (imports)
  - `core/integrations/aws_s3.py:51-54` (`from . import aws_s3_local`, then `aws_s3_local.ensure_running()`)
  - `reuse_project/settings.py:228-230` (comment and `EMAIL_BACKEND = "core.integrations.email_emailjs.EmailJSBackend"`)
  - `core/registration_config.py:34` (the comment's path)
  - Tests: `core/tests/testing.py`, `test_emailjs.py`, `test_idscan.py`, `test_registration.py`

**Interfaces:**
- Produces: the modules `core.integrations.aws_s3`, `aws_s3_local`, `email_emailjs` (with `EmailJSBackend` and `EmailJSError`) and `sms_textbee` (with `send_sms` and `SMSNotConfigured`). Code refers to them by these names (`aws_s3.fetch(...)`), with no `storage` alias.

- [ ] **Step 1: Point the tests at the new modules first.**
  - In the four test files, use `from core.integrations import aws_s3` (and `email_emailjs`), and rename the uses (`storage.` becomes `aws_s3.`, `emailjs_backend.` becomes `email_emailjs.`).
  - `override_settings(EMAIL_BACKEND="core.integrations.email_emailjs.EmailJSBackend")`
  - `assertLogs("core.integrations.aws_s3", "ERROR")`
  - `patch.multiple(aws_s3, ...)` in `testing.fake_storage`
- [ ] **Step 2: Run `TEST`.** Expected: `ModuleNotFoundError: No module named 'core.integrations'`.
- [ ] **Step 3: Make the moves and update the production imports listed under Files.** In `registration.py`, `from .idscan import faces, mapping, preprocess, storage` becomes `from .idscan import faces, mapping, preprocess` plus `from .integrations import aws_s3`, with each use renamed. `.sms` becomes `.integrations.sms_textbee` in `notifications.py` and `api_auth.py`.
- [ ] **Step 4: Run `TEST`.** Expected: 226, `OK`. Then run `grep -rnE "idscan\.storage|idscan import [^#]*storage|local_storage|emailjs_backend|from \.sms import|core\.sms" --include=*.py core reuse_project`, which must print nothing.
- [ ] **Step 5: Run `CHECKS`, then commit** ("move outside-service adapters into core/integrations").

---

### Task 5: Move the rule modules into `core/logic/`

**Files:**
- Create: `core/logic/__init__.py` (empty)
- Move: the 9 logic rows of the path map
- Modify:
  - `core/idscan/mapping.py:9`, which becomes `from ..logic.names import NO_COMMA, parse_name`
  - `core/admin.py`, `api_auth.py`, `api_data.py`, `api_registration.py`, `views_admin.py`, `views_pages.py`
  - `core/management/commands/check_id_template.py`, `create_reuse_admin.py`, `process_due_notifications.py`
  - `reuse_project/settings.py:88`, which becomes `"core.logic.security.real_client_address"`, and the line-151 comment, which becomes `core.logic.validators`
  - Tests

**Interfaces:**
- Produces: `core.logic.borrowing`, with every public name of the old `services.py`: `ServiceError(message, status=400, errors=None, code=None)`, `audit(actor, action, target, details=None)`, `close_open_requests(user, actor) -> (canceled, released)`, `item_stock_changed(item, was_available_qty)`, and the request and transaction functions. Also `core.logic.{registration, registration_fields, face_login, notifications, analytics, names, validators, security}`, with their current names.

- [ ] **Step 1: Point the tests at `core.logic` first.**
  - `from core.logic import borrowing`, with `services.` renamed to `borrowing.`
  - `from core.logic.borrowing import …` and `from core.logic import security`
  - The patch strings `"core.logic.notifications.Delivery.objects.get_or_create"`, `"core.logic.notifications.send_mail"` and `"core.logic.registration._find_portrait"`
  - `assertLogs("core.logic.security", "WARNING")`

  Leave `"core.api_auth.send_sms"` alone (Task 6 updates it).
- [ ] **Step 2: Run `TEST`.** Expected: `ModuleNotFoundError: No module named 'core.logic'`.
- [ ] **Step 3: Make the moves.** Inside the moved files:
  - `.models` becomes `..models`, `.integrations` becomes `..integrations`, and `.idscan` becomes `..idscan`
  - `from . import idscan` becomes `from .. import idscan`
  - `from .services import` becomes `from .borrowing import`
  - Sibling imports stay single-dot

  Then update the callers listed under Files. The modules still at the `core/` level use `from .logic.borrowing import …` or `from .logic import …`. The management commands use absolute imports such as `from core.logic import registration`.
- [ ] **Step 4: Run `TEST`.** Expected: 226, `OK`. Then run both of these greps, which must print nothing:
  - `grep -rnE "core\.(services|registration|registration_fields|face_login|notifications|analytics|names|validators|security)([^a-z_]|$)" --include=*.py core reuse_project`
  - `grep -rnE "^\s*from \.(services|face_login|analytics|names|validators|security|registration_fields) import" --include=*.py core | grep -vE "^core/(logic|models)/"`
- [ ] **Step 5: Run `CHECKS`, then commit** ("move rule modules into core/logic").

---

### Task 6: Move the API and page modules into `core/api/` and `core/pages/`

**Files:**
- Create: `core/api/__init__.py` and `core/pages/__init__.py` (both empty)
- Move: the 7 api and pages rows of the path map
- Modify: `core/urls.py:4` and the tests (`test_core.py`, `test_face_login.py`, `test_security.py`)

**Interfaces:**
- Produces: `core.api.responses` (`ok`, `fail`, `api_view`), `core.api.auth`, `core.api.data`, `core.api.registration`, `core.api.serializers`, `core.pages.user`, `core.pages.staff`. `core/urls.py` imports them as `from .api import auth as api_auth, data as api_data, registration as api_registration` and `from .pages import user as pages, staff as staff_pages`, so `urlpatterns` stays byte-identical.

- [ ] **Step 1: Update the tests first.**
  - `from core.api.auth import FACE_MESSAGES` in `test_face_login.py`, and `from core.api.auth import make_verify_token` in `test_core.py`
  - `from core.api.serializers import borrowing_dict`
  - The patch string `"core.api.auth.send_sms"`
- [ ] **Step 2: Run `TEST`.** Expected: `ModuleNotFoundError: No module named 'core.api.auth'`.
- [ ] **Step 3: Make the moves.** Inside the moved files:
  - `from .api import` becomes `from .responses import`
  - `from .api_registration import service_fail` becomes `from .registration import service_fail`
  - `from .api_auth import` becomes `from ..api.auth import` (in `pages/user.py`)
  - `.models` becomes `..models`, `.logic` becomes `..logic`, and `.idscan` becomes `..idscan`
  - `from .serializers` stays (same package)

  Then update `core/urls.py` as given under Interfaces.
- [ ] **Step 4: Run `TEST`.** Expected: 226, `OK`. Then run `grep -rnE "api_auth|api_data|api_registration|views_pages|views_admin" --include=*.py core reuse_project`. It may only show `core/urls.py` lines.
- [ ] **Step 5: Run `CHECKS`, then commit** ("move api and page modules into core/api and core/pages").

---

### Task 7: Move the two configuration files into `reuse_project/`

**Files:**
- Move: `core/registration_config.py` → `reuse_project/registration_config.py` and `core/storage.py` → `reuse_project/static_storage.py`
- Modify:
  - `reuse_project/settings.py:178`, which becomes `"reuse_project.static_storage.VersionedStaticStorage"`
  - `reuse_project/settings.py:259`, which becomes `from reuse_project.registration_config import *  # noqa: E402,F401,F403`
  - `core/tests/test_structure.py`: `SETTINGS_FILES[1]` becomes `ROOT / "reuse_project" / "registration_config.py"`

- [ ] **Step 1: Edit `SETTINGS_FILES[1]` in `test_structure.py`, then run `TEST`.** Expected: 1 error (`FileNotFoundError` for `reuse_project/registration_config.py`).
- [ ] **Step 2: Make both moves and the two settings edits.** `registration_config.py` computes `_BASE_DIR = Path(__file__).resolve().parent.parent`. That stays correct, because `reuse_project/` sits at the same depth as `core/`.
- [ ] **Step 3: Run `TEST`.** Expected: 226, `OK`. Then run `grep -rnE "core\.registration_config|core\.storage" --include=*.py core reuse_project`, which must print nothing.
- [ ] **Step 4: Run `CHECKS`, then commit** ("move configuration files into reuse_project").

---

### Task 8: Group the templates into `templates/auth/` and `templates/user/`

**Files:**
- Move: `templates/{base_auth,login,create_account,reset_password,change_password}.html` → `templates/auth/`, and `templates/{base_app,dashboard,browse,my_requests,borrowed,profile,notifications}.html` → `templates/user/`
- Modify: `core/pages/user.py` (the 10 template names) and the `{% extends %}` line of each moved page

- [ ] **Step 1: Make the moves, then run `TEST`.** Expected: `EveryPageOpensTests` fails with `TemplateDoesNotExist`.
- [ ] **Step 2: Update the template names.**
  - In `pages/user.py`, prefix each template name with `auth/` (login, create_account, reset_password, change_password) or `user/` (dashboard, browse, my_requests, borrowed, profile, notifications).
  - In `templates/user/*.html`, `{% extends "base_app.html" %}` becomes `{% extends "user/base_app.html" %}`.
  - In `templates/auth/*.html`, `{% extends "base_auth.html" %}` becomes `{% extends "auth/base_auth.html" %}`.
  - `admin/` and `partials/` are untouched.
- [ ] **Step 3: Run `TEST`.** Expected: 226, `OK`. Then run `grep -rnE "[\"'](login|create_account|reset_password|change_password|dashboard|browse|my_requests|borrowed|profile|notifications|base_app|base_auth)\.html" core templates`, which must print nothing.
- [ ] **Step 4: Run `CHECKS`, then commit** ("group templates into auth and user").

---

### Task 9: Group the scripts into `static/js/{shared,auth,user,admin}/`

**Files:**
- Move:
  - `static/js/{api,common,shell,slots,items-ui}.js` → `static/js/shared/`
  - `{login,register,auth,autofill,id_upload,face_scan}.js` → `static/js/auth/`
  - `{dashboard,browse,requests,borrowed,notifications,profile}.js` → `static/js/user/`
  - `charts.js` → `static/js/admin/`
- Modify: the 23 `{% static 'js/…' %}` tags in 13 templates, `jstests/autofill.test.js:4` (`../static/js/auth/autofill.js`) and `jstests/slots.test.js:4` (`../static/js/shared/slots.js`)

- [ ] **Step 1: Make the moves, then run `TEST` and `node --test jstests`.** Expected: `test_every_static_file_a_template_names_exists` fails and lists 18 missing `js/` names, and both JS test files fail with `Cannot find module`.
- [ ] **Step 2: Update the paths.** Rewrite each tag to `{% static 'js/<folder>/<file>.js' %}` using the folders under Files, and update the two `require()` paths.
- [ ] **Step 3: Run `TEST` and `CHECKS`.** Expected: 226, `OK`, and `pass 13`. Then run `grep -rnE "static 'js/[a-z_-]+\.js'" templates`, which must print nothing.
- [ ] **Step 4: Commit** ("group scripts into shared, auth, user and admin").

---

### Task 10: Account rules part 1 (verification, password reset, password change, profile photo) into `core/logic/accounts.py`

**Files:**
- Create: `core/logic/accounts.py` and `core/tests/test_accounts.py`
- Modify:
  - `core/api/auth.py`
  - `core/api/responses.py` (receives `service_fail`)
  - `core/api/registration.py` (imports `service_fail` from `.responses`)
  - `core/pages/user.py`
  - `core/logic/validators.py`
  - `core/tests/testing.py` (gains `upload`, `gif` and `OVER_5_MB`)
  - `core/tests/test_core.py`

**Interfaces:**
- Consumes:
  - `core.logic.borrowing.audit` and `ServiceError`
  - `core.logic.security.invalidate_user_sessions`
  - `core.logic.notifications.create_notification`
  - `core.integrations.sms_textbee.send_sms` and `SMSNotConfigured`
- Produces, in `core/logic/accounts.py`:
  - `VERIFY_SALT = "reuse-email-verify"` and `RESET_SESSION_SECONDS = 10 * 60`
  - `make_verify_token(user) -> str`, `read_verify_token(token) -> User | None`, `send_verification_email(user) -> None`
  - `mark_email_verified(user) -> None`: the body of today's `verify_email` page from `if not user.is_email_verified:` to the notification
  - `find_user(identifier) -> tuple[channel | None, User | None, error | None]` (was `_find_user`), `hash_code(user, code) -> str` (was `_hash_code`), `send_reset_code(user, channel, code) -> None` (was `_send_reset_code`)
  - `issue_reset_code(user, channel) -> None`: today's `reset_send_code` from `now = timezone.now()` to the end, minus the `return sent` lines
  - `redeem_reset_code(user, code) -> bool`: today's lines 381-388, returning True only when this call consumed a valid code
  - `reset_session_valid(request) -> bool`
  - `set_new_password(user, password) -> None`: set, save `["password"]`, `invalidate_user_sessions(user)`, `audit(user, "password_reset", user)`
  - `change_password(user, password) -> None`: set, save `["password"]`, `audit(user, "password_changed", user)`. The current-password check stays in the endpoint's field-error list.
  - `set_profile_image(user, uploaded) -> str | None`: returns the error message, or saves the photo (deleting the old file first) and returns None
- Produces, elsewhere:
  - `core/logic/validators.py`: `check_image(uploaded, too_big: str, invalid: str) -> str | None`. The order is size over 5 MB (`too_big`), then the format not JPEG/PNG/WEBP (`"Upload a JPG, PNG, or WEBP image."`), then any exception while opening or verifying (`invalid`). It rewinds the file before returning None, and Pillow is imported inside the function.
  - `core/api/responses.py`: `service_fail(exc)`, moved unchanged
  - `core/tests/testing.py`: `upload(name, data, content_type="image/png") -> SimpleUploadedFile`, `gif() -> bytes` (an 8×8 GIF), and `OVER_5_MB = b"\0" * (5 * 1024 * 1024 + 1)`

- [ ] **Step 1: Add the three helpers to `testing.py`, then write the endpoint tests in `core/tests/test_accounts.py`.** These describe today's behavior:

```python
import shutil
import tempfile
from pathlib import Path
from unittest.mock import patch

from django.core import mail
from django.core.cache import cache
from django.test import SimpleTestCase, TestCase, override_settings

from core.models import User
from core.tests.testing import OVER_5_MB, gif, picture, upload

PASSWORD = "Strong@123"
MEDIA = Path(tempfile.gettempdir()) / "reuse-test-media"


def member(verified=True):
    return User.objects.create_user(email="acct@g.batstate-u.edu.ph", password=PASSWORD, first_name="Acc",
                                    last_name="Member", mobile="+639175550101", is_email_verified=verified)


class ResendVerificationTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_sends_one_new_link_then_asks_to_wait(self):
        user = member(verified=False)
        ask = lambda: self.client.post("/api/auth/resend-verification/", {"email": user.email}, content_type="application/json")
        self.assertEqual(ask().status_code, 200)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("/verify-email/", mail.outbox[0].body)
        again = ask()
        self.assertEqual((again.status_code, again.json()["message"]), (429, "Please wait a minute before asking for another link."))


@override_settings(MEDIA_ROOT=MEDIA)
class ProfilePhotoTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(MEDIA, ignore_errors=True)
        super().tearDownClass()

    def setUp(self):
        self.user = member()
        self.client.force_login(self.user)

    def send(self, name, data, content_type="image/png"):
        return self.client.post("/api/me/profile-image/", {"image": upload(name, data, content_type)})

    def test_a_png_is_saved(self):
        res = self.send("me.png", picture())
        self.assertEqual((res.status_code, res.json()["message"]), (200, "Profile photo updated."))
        self.user.refresh_from_db()
        self.assertTrue(self.user.profile_image.name.startswith("profiles/"))

    def test_a_gif_is_refused(self):
        res = self.send("me.gif", gif(), "image/gif")
        self.assertEqual((res.status_code, res.json()["message"]), (400, "Upload a JPG, PNG, or WEBP image."))

    def test_a_file_that_is_not_an_image_is_refused(self):
        self.assertEqual(self.send("me.png", b"not an image").json()["message"], "The uploaded file is not a valid image.")

    def test_a_file_over_5_mb_is_refused(self):
        self.assertEqual(self.send("me.png", OVER_5_MB).json()["message"], "Profile photo must be 5 MB or smaller.")
```

- [ ] **Step 2: Run `TEST`.** Expected: `Ran 231 tests`, `OK`. These pass on today's code.
- [ ] **Step 3: Add the direct tests.** They fail until the code exists.
  - In the test file, add `from core.logic import accounts` and `from core.logic.validators import check_image` to the imports.
  - In `test_core.py`, change the import to `from core.logic.accounts import make_verify_token` and the patch to `patch("core.logic.accounts.send_sms", ...)`.

```python
class ResetCodeTests(TestCase):
    def test_a_code_works_once(self):
        user = member()
        with patch("core.logic.accounts.secrets.randbelow", return_value=123456):
            accounts.issue_reset_code(user, "email")
        self.assertIn("123456", mail.outbox[0].body)
        self.assertFalse(accounts.redeem_reset_code(user, "000000"))
        self.assertTrue(accounts.redeem_reset_code(user, "123456"))
        self.assertFalse(accounts.redeem_reset_code(user, "123456"))


class ImageCheckTests(SimpleTestCase):
    def test_check_image_messages(self):
        check = lambda data, name="x.png": check_image(upload(name, data), too_big="Too big.", invalid="Broken.")
        self.assertIsNone(check(picture()))
        self.assertEqual(check(OVER_5_MB), "Too big.")
        self.assertEqual(check(gif(), "x.gif"), "Upload a JPG, PNG, or WEBP image.")
        self.assertEqual(check(b"not an image"), "Broken.")
```

- [ ] **Step 4: Run `TEST`.** Expected: `ImportError: cannot import name 'accounts' from 'core.logic'`.
- [ ] **Step 5: Create `logic/accounts.py` with the Produces functions, and slim the callers.** Move the bodies from `api/auth.py` and `pages/user.py`. The endpoints keep:
  - request parsing and the field-error dicts
  - the per-visitor rate limits (login failures, reset sends per address, resend cooldown)
  - the response texts (`INVALID_CODE`, `FACE_MESSAGES` and so on)
  - setting and popping the reset session keys (using `accounts.RESET_SESSION_SECONDS`)
  - `update_session_auth_hash`
  - the "Choose a profile photo first." check

  Specific changes:
  - `reset_send_code` ends with `if user: accounts.issue_reset_code(user, channel)` and then `return sent`.
  - `reset_verify_code` uses `if not user or not accounts.redeem_reset_code(user, code): return invalid`.
  - `set_profile_image` calls `check_image(uploaded, too_big="Profile photo must be 5 MB or smaller.", invalid="The uploaded file is not a valid image.")`.
  - `pages/user.py` imports `mark_email_verified`, `read_verify_token` and `reset_session_valid` from `..logic.accounts`. Its `verify_email` page becomes the token check, `accounts.mark_email_verified(user)`, and the same two redirects.
  - Move `service_fail` to `responses.py`.
- [ ] **Step 6: Run `TEST`.** Expected: `Ran 233 tests`, `OK`. Then run both of these greps, which must print nothing:
  - `grep -nE "send_mail|PasswordResetCode|signing\.|hmac|PIL|set_password|secrets\." core/api/auth.py`
  - `grep -nE "\.save\(|create_notification" core/pages/user.py`
- [ ] **Step 7: Run `CHECKS`, then commit** ("move account rules into core/logic/accounts (part 1)").

---

### Task 11: Account rules part 2 (staff actions on accounts) into `core/logic/accounts.py`

**Files:**
- Modify: `core/logic/accounts.py`, `core/pages/staff.py`, `core/admin.py`
- Test: `core/tests/test_accounts.py`

**Interfaces:**
- Consumes: `core.logic.borrowing.close_open_requests(user, actor) -> (canceled, released)`, `core.logic.registration.discard_id_images(user)`, `ServiceError`, `audit`
- Produces, in `core/logic/accounts.py`:
  - `STAFF_ONLY_SUPERUSER = "Only a superuser can change a staff account."`
  - `may_manage(actor, user) -> bool`: False when `user.is_staff and not actor.is_superuser`
  - `read_user_form(post, user=None) -> tuple[dict, list[str]]` (was `_read_user_form(request, user)`, and now takes `request.POST`)
  - `create_account(values, by) -> tuple[User, bool]`: creates the user, audits `account_created`, and sends the welcome email with today's text. The bool is False when sending raised.
  - `update_account(user, values, by) -> None`: audits `account_updated`
  - `delete_account(user, by) -> None`: raises `ServiceError("You cannot delete your own account here.")` or `ServiceError("This account has borrowing history. Deactivate it instead.")`, otherwise does today's clean-up, audits `account_deleted`, and deletes the user
  - `reset_face(user, by) -> None`: audits `face_reset`
  - `deactivate_account(user, by) -> tuple[int, int]`: in order: save `is_active=False`, `audit(by, "account_deactivated", user)`, `invalidate_user_sessions(user)`, then `return close_open_requests(user, by)`
  - `reactivate_account(user, by, action: str) -> None`: the dashboard passes `"account_activated"` and the Django admin passes `"account_reactivated"`

- [ ] **Step 1: Write the behavior tests** in `test_accounts.py`. They pass on today's code.
  - Add `from datetime import timedelta`, `from django.contrib.sessions.models import Session`, `from django.test import Client`, `from django.utils import timezone` and `from core.models import AuditLog, BorrowRequest, Item` to the imports.
  - `audit()` stores a user's email as the `target_id`.

```python
class StaffAccountActionTests(TestCase):
    def setUp(self):
        self.boss = User.objects.create_superuser("boss.acct@reuse.com", PASSWORD, first_name="Boss", last_name="Acct")
        self.student = member()
        self.client.force_login(self.boss)

    def pending_request(self):
        item = Item.objects.create(name="Projector", category="av", total_qty=3)
        now = timezone.now()
        return BorrowRequest.objects.create(request_id="R09001", user=self.student, item=item, quantity=1,
                                            reason="class_activity", borrow_at=now + timedelta(days=1),
                                            return_at=now + timedelta(days=2))

    def logged(self, action):
        return AuditLog.objects.filter(action=action, target_id=self.student.email).exists()

    def test_dashboard_reactivation_is_logged_as_activated(self):
        User.objects.filter(pk=self.student.pk).update(is_active=False)
        self.client.post(f"/admin-dashboard/users/{self.student.pk}/toggle/")
        self.student.refresh_from_db()
        self.assertTrue(self.student.is_active and self.logged("account_activated"))

    def test_django_admin_reactivation_is_logged_as_reactivated(self):
        User.objects.filter(pk=self.student.pk).update(is_active=False)
        self.client.post("/admin/core/user/", {"action": "reactivate_accounts", "_selected_action": [self.student.pk]})
        self.student.refresh_from_db()
        self.assertTrue(self.student.is_active and self.logged("account_reactivated"))

    def test_django_admin_deactivation_ends_sessions_and_cancels_requests(self):
        req = self.pending_request()
        Client().force_login(self.student)
        self.client.post("/admin/core/user/", {"action": "deactivate_accounts", "_selected_action": [self.student.pk]})
        self.student.refresh_from_db()
        req.refresh_from_db()
        self.assertFalse(self.student.is_active)
        self.assertEqual(req.status, "canceled")
        self.assertFalse(any(s.get_decoded().get("_auth_user_id") == str(self.student.pk) for s in Session.objects.all()))
        self.assertTrue(self.logged("account_deactivated"))
```

- [ ] **Step 2: Run `TEST`.** Expected: `Ran 236 tests`, `OK`.
- [ ] **Step 3: Add the direct test.** It fails until the code exists.

```python
    def test_deactivate_account_reports_what_it_closed(self):
        self.pending_request()
        self.assertEqual(accounts.deactivate_account(self.student, self.boss), (1, 0))
```

- [ ] **Step 4: Run `TEST`.** Expected: `AttributeError: module 'core.logic.accounts' has no attribute 'deactivate_account'`.
- [ ] **Step 5: Implement the Produces functions by moving the bodies out of `pages/staff.py` and `admin.py`.**
  - The pages keep `get_object_or_404`, the `messages.*` calls with today's texts, and the redirects.
  - `_may_manage(request, user)` becomes `if not accounts.may_manage(request.user, user): messages.error(request, accounts.STAFF_ONLY_SUPERUSER); return False`.
  - `user_delete` catches `ServiceError` and shows `exc.message`.
  - `user_toggle` calls `deactivate_account` (and shows today's message with the counts) or `reactivate_account(user, request.user, "account_activated")`.
  - In `admin.py`, `deactivate_accounts` loops over `deactivate_account(user, request.user)`, and `reactivate_accounts` loops over `reactivate_account(user, request.user, "account_reactivated")`. Drop the imports nothing uses any more.
- [ ] **Step 6: Run `TEST`.** Expected: `Ran 237 tests`, `OK`. Then run `grep -nE "create_user|send_mail|invalidate_user_sessions|close_open_requests|face_template|discard_id_images" core/pages/staff.py core/admin.py`, which must print nothing.
- [ ] **Step 7: Run `CHECKS`, then commit** ("move staff account actions into core/logic/accounts (part 2)").

---

### Task 12: Item-save rules into `core/logic/borrowing.py`

**Files:**
- Modify: `core/logic/borrowing.py` and `core/pages/staff.py`
- Create: `core/tests/test_item_save.py`

**Interfaces:**
- Consumes: `core.logic.validators.check_image` (Task 10), `item_stock_changed`, `audit`
- Produces: `core.logic.borrowing.save_item(item_id, data, image, by) -> Item`
  - This is today's body inside `with transaction.atomic():` in `item_save`. It locks with `select_for_update` and raises `Item.DoesNotExist` for an unknown id.
  - It reads the fields from `data` with today's defaults.
  - It checks the photo with `check_image(image, too_big="Item image must be 5 MB or smaller.", invalid="The uploaded item image is not a valid image.")` and raises `ValueError(err)`.
  - It keeps every other `ValueError` text, `full_clean`, `save`, `item_stock_changed`, and `audit(by, "item_created" | "item_updated", item)`.
  - The page keeps the POST check and today's messages. It turns `Item.DoesNotExist` into `Http404` (caught before the generic `except Exception`).

- [ ] **Step 1: Write the behavior tests.** They pass on today's code.

```python
import shutil
import tempfile
from pathlib import Path

from django.contrib.messages import get_messages
from django.test import TestCase, override_settings

from core.models import Item, User
from core.tests.testing import OVER_5_MB, gif, upload

MEDIA = Path(tempfile.gettempdir()) / "reuse-test-media-items"


@override_settings(MEDIA_ROOT=MEDIA)
class ItemSaveTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(MEDIA, ignore_errors=True)
        super().tearDownClass()

    def setUp(self):
        self.staff = User.objects.create_superuser("items.staff@reuse.com", "Strong@123", first_name="Item", last_name="Staff")
        self.client.force_login(self.staff)

    def save(self, image):
        data = {"name": "Projector", "category": "av", "condition": "good", "total_qty": "3", "repair_qty": "0", "image": image}
        return [str(m) for m in get_messages(self.client.post("/admin-dashboard/items/save/", data).wsgi_request)]

    def test_an_item_photo_over_5_mb_is_refused(self):
        self.assertEqual(self.save(upload("p.png", OVER_5_MB)), ["Item image must be 5 MB or smaller."])

    def test_a_broken_item_photo_is_refused(self):
        self.assertEqual(self.save(upload("p.png", b"not an image")), ["The uploaded item image is not a valid image."])

    def test_a_gif_item_photo_is_refused(self):
        self.assertEqual(self.save(upload("p.gif", gif(), "image/gif")), ["Upload a JPG, PNG, or WEBP image."])
```

- [ ] **Step 2: Run `TEST`.** Expected: `Ran 240 tests`, `OK`.
- [ ] **Step 3: Add the direct test.** It fails until the code exists. Add `from core.logic.borrowing import save_item` to the imports.

```python
    def test_save_item_refuses_a_total_below_the_units_in_use(self):
        item = Item.objects.create(name="Projector", category="av", total_qty=3, reserved_qty=2)
        with self.assertRaisesMessage(ValueError, "Total quantity cannot be less than reserved, borrowed, and under-repair units."):
            save_item(str(item.pk), {"name": "Projector", "category": "av", "total_qty": "1", "repair_qty": "0"}, None, self.staff)
```

- [ ] **Step 4: Run `TEST`.** Expected: `ImportError: cannot import name 'save_item'`.
- [ ] **Step 5: Move the body into `save_item`, and reduce `item_save` to the POST check, the call, and the message handling.** One known difference must be reported in Task 14: an item photo that makes Pillow raise its own `ValueError` now shows "The uploaded item image is not a valid image." instead of Pillow's text, which is what profile photos already do.
- [ ] **Step 6: Run `TEST`.** Expected: `Ran 241 tests`, `OK`. This includes `ItemEditDuringApprovalTests`, which proves the row lock still holds. Then run `grep -nE "transaction\.atomic|select_for_update|PIL|full_clean|item_stock_changed" core/pages/staff.py`, which must print nothing.
- [ ] **Step 7: Run `CHECKS`, then commit** ("move item-save rules into core/logic/borrowing").

---

### Task 13: Move the root docs and update every living reference

**Files:**
- Move: `DESIGN_INTEGRATION.md` → `docs/DESIGN_INTEGRATION.md` and `POSTGRES_SETUP.md` → `docs/POSTGRES_SETUP.md`
- Modify:
  - `README.md`: lines 25 and 248 (`docs/POSTGRES_SETUP.md`), lines 188 and 216 (`reuse_project/registration_config.py`), and the `## Folder map` block
  - `docs/REGISTRATION_AND_FACE_LOGIN.md`: every old path, per the path map
  - Comments: `reuse_project/settings.py:228`, `core/idscan/mapping.py:3`, and `core/pages/user.py` ("lives in services.py" becomes "lives in logic/borrowing.py")
- Untouched: `docs/CHANGES_SECURITY_REVIEW.md` and `docs/superpowers/`

- [ ] **Step 1: Replace the README `## Folder map` code block with this text:**

```
manage.py
docs/                 POSTGRES_SETUP.md, DESIGN_INTEGRATION.md, REGISTRATION_AND_FACE_LOGIN.md
reuse_project/        FRAMEWORK SETTINGS: settings.py, urls.py, wsgi.py,
                      registration_config.py (every tunable value for ID sign-up and face login),
                      static_storage.py (CSS/JS URLs that change when the file changes)
templates/            DESIGN: auth/ (login, sign-up, password reset), user/ (borrower pages),
                      admin/ (staff dashboard), partials/
static/               DESIGN: css/style.css, img/, fonts/,
                      js/shared/ js/auth/ js/user/ js/admin/
core/
  apps.py, admin.py, urls.py   FRAMEWORK: Django setup, Django admin actions, every route
  migrations/                  DATABASE: history of table changes
  models/                      DATABASE: accounts, inventory, borrowing, notifications, registration, audit
  logic/                       LOGIC: every rule; both the user and staff sides call these
    borrowing.py               requests, approvals, pickups, returns, stock, item saving
    accounts.py                verification, password reset/change, profile photo, staff actions on accounts
    registration.py, registration_fields.py   ID-first sign-up
    face_login.py              pending sign-in, face scan, email-code fallback
    notifications.py           web + email + SMS delivery, tracked per channel
    analytics.py, names.py, validators.py, security.py
  api/                         API: the JSON endpoints the JavaScript calls (responses, auth, data,
                               registration, serializers)
  pages/                       WEB PAGES: user.py (borrower pages), staff.py (staff dashboard)
  integrations/                OUTSIDE SERVICES: aws_s3.py (+ aws_s3_local.py stand-in), email_emailjs.py, sms_textbee.py
  idscan/                      ID READING AND FACE MATCHING: preprocess, ocr, mapping, faces, liveness
  management/commands/         SCHEDULED JOBS AND ADMIN COMMANDS
  tests/                       all tests, plus the stand-ins in testing.py
jstests/              tests for static/js/auth/autofill.js and static/js/shared/slots.js (node --test jstests)
idscan_models/        the downloaded face model files (not in git)
```

- [ ] **Step 2: Do the other edits listed under Files.**
- [ ] **Step 3: Search for leftover old paths.** Run this; it must print nothing:

```bash
grep -rnE "core/(models|services|registration|registration_fields|registration_config|face_login|notifications|analytics|names|validators|security|api|api_auth|api_data|api_registration|serializers|views_pages|views_admin|emailjs_backend|sms|storage|testing|tests)\.py|idscan/(storage|local_storage)\.py|static/js/[a-z_-]+\.js" --include=*.py --include=*.md --include=*.html --include=*.js . --exclude-dir=.venv --exclude-dir=superpowers | grep -v CHANGES_SECURITY_REVIEW
```

- [ ] **Step 4: Run `TEST` and `CHECKS`.** Expected: 241, `OK`. Then commit ("move root docs and update references").

---

### Task 14: Final verification on a throwaway database and in a browser

**Files:** none changed. The outputs go into the final report.

- [ ] **Step 1: Run `CHECKS` and `TEST` (241, `OK`) one last time,** and keep the outputs.
- [ ] **Step 2: Check the real database, read-only.** Run `RUN manage.py showmigrations core`. Expected: `[X]` for 0001 through 0007, and nothing else.
- [ ] **Step 3: Create the throwaway database.** Run `RUN manage.py shell -c "from django.db import connection; connection.cursor().execute('CREATE DATABASE reuse_restructure_check')"`.
- [ ] **Step 4: Prepare it.** Set `export DB_NAME=reuse_restructure_check ID_BUCKET= DJANGO_DEBUG=1 DJANGO_ALLOWED_HOSTS=127.0.0.1,localhost PYTHONUNBUFFERED=1`, then run:
  - `RUN manage.py migrate -v 0`
  - `RUN manage.py seed_demo`
  - `REUSE_ADMIN_PASSWORD=Check@12345 RUN manage.py create_reuse_admin`, which creates `admin@reuse.com`, who signs in with the password alone
- [ ] **Step 5: Start the server in the background,** with the same variables: `RUN manage.py runserver 127.0.0.1:8765 --noreload` writing to `<scratchpad>/server.log`. Wait for `Starting development server`.
- [ ] **Step 6: Create a logged-in session for `demo@g.batstate-u.edu.ph`.** The face scan needs a camera, so do it in `RUN manage.py shell`: a `SessionStore` with `_auth_user_id`, `_auth_user_backend="django.contrib.auth.backends.ModelBackend"` and `_auth_user_hash=user.get_session_auth_hash()`. Print the key.
- [ ] **Step 7: Run the guest, user and admin workflows in a real browser** (Playwright). For each page, the browser console must show no errors, and no `/static/` request may fail.
  - **Guest (no cookie):** `/login/` and `/create-account/` load all their scripts.
  - **User (with the `sessionid` cookie from Step 6):**
    - `/dashboard/`, `/browse/`, then request the first available item through the browse page form, using the earliest slot the form offers (office hours are 07:00 to 17:00, with a 3-hour minimum)
    - `/requests/` shows the request
    - If a later step is refused because the borrow time hasn't come yet, that's today's rule: record the message as expected behavior instead of forcing the step.
  - **Admin (log in at `/login/` as `admin@reuse.com` / `Check@12345`):**
    - `/admin-dashboard/` with its charts, and `/admin-dashboard/analytics/`
    - Approve the request at `/admin-dashboard/requests/`, then Confirm Pickup
    - Confirm the return at `/admin-dashboard/returns/`
    - `/admin-dashboard/users/` and a user's detail page
    - Add a user (the welcome email appears in `server.log`)
    - Deactivate, then activate, that user, and reset their face login
  - **User again:** `/notifications/` shows the approval and return notices, and `/borrowed/` shows the past borrowing.
  - **Don't upload any photo,** because the tests cover that with a temporary media folder.
- [ ] **Step 8: Read the server log.** `grep -nE "Traceback| 500 | 404 " <scratchpad>/server.log` must print nothing.
- [ ] **Step 9: Clean up.**
  - Stop the server.
  - Run `RUN manage.py shell -c "from django.db import connection; connection.cursor().execute('DROP DATABASE reuse_restructure_check')"` without the Step 4 variables.
  - Then `git status --porcelain` must print nothing (no stray media or log files).
- [ ] **Step 10: Write the final report** with these parts:
  1. The final tree, from `git ls-files core reuse_project templates static docs jstests | grep -v "^docs/superpowers"`, grouped by folder.
  2. Moved, renamed, split and modified files, from `git diff --stat -M --summary reuse-system-update..restructure-folders`.
  3. Updated imports and dependencies by area: settings, tests, templates, scripts, commands.
  4. The actual outputs of `CHECKS`, `TEST`, `showmigrations` and the browser run, each with pass or fail.
  5. Remaining issues: the two reactivation audit labels (kept), the Pillow `ValueError` text difference for item photos (Task 12), `idscan/mapping.py` importing `logic/names.py`, the historical docs keeping old paths, and the 4 checks only the owner can do (live face scan, a real S3 ID upload, a real EmailJS email, a real TextBee SMS).
