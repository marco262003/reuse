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
SETTINGS_FILES = [ROOT / "reuse_project" / "settings.py", ROOT / "reuse_project" / "registration_config.py"]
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
            "/admin-dashboard/", "/admin-dashboard/items/", "/admin-dashboard/requests/",
            "/admin-dashboard/borrowings/", "/admin-dashboard/returns/", "/admin-dashboard/users/",
            "/admin-dashboard/users/new/", f"/admin-dashboard/users/{self.member.pk}/", "/admin-dashboard/notifications/",
            "/admin-dashboard/audit-logs/", "/admin-dashboard/sent-messages/",
        ])

    def test_django_admin_pages(self):
        self.client.force_login(self.staff)
        self.assertOpens([reverse(f"admin:{m._meta.app_label}_{m._meta.model_name}_changelist") for m in admin.site._registry])

    def test_django_admin_keeps_only_what_the_dashboard_lacks(self):
        from core.models import ItemSubscription, User, VerificationRecord
        # Items, requests, borrowings, audit logs and sent messages live in /admin-dashboard/ instead.
        self.assertEqual(set(admin.site._registry), {User, VerificationRecord, ItemSubscription})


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
