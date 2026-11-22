import os

from django.core.management.base import BaseCommand, CommandError

from core import validators as v
from core.models import User


class Command(BaseCommand):
    help = (
        "Create the initial REUSE staff administrator if it does not already exist. "
        "Set REUSE_ADMIN_PASSWORD (and optionally REUSE_ADMIN_EMAIL) first; there is no default password."
    )

    def handle(self, *args, **options):
        email = os.environ.get("REUSE_ADMIN_EMAIL", "admin@reuse.com").strip().lower()
        password = os.environ.get("REUSE_ADMIN_PASSWORD", "")
        if User.objects.filter(email__iexact=email).exists():
            self.stdout.write(self.style.WARNING(
                f"Admin account {email} already exists. Its password was NOT changed."
            ))
            return
        if not password:
            raise CommandError("Set REUSE_ADMIN_PASSWORD in .env (or the environment) before creating the administrator.")
        if err := v.check_password(password):
            raise CommandError(f"REUSE_ADMIN_PASSWORD is too weak. {err}")
        admin = User.objects.create_superuser(
            email=email, password=password, first_name="REUSE", last_name="Administrator", user_type="staff",
        )
        self.stdout.write(self.style.SUCCESS(
            f"Created staff administrator: {admin.email}. At the first login they add a school ID for the face scan."
        ))
