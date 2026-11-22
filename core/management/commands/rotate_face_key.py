"""
Re-encrypt every stored face template with a new key.

1. Make a key:  python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
2. In .env put the new key first and the old one after it:  FACE_TEMPLATE_KEY=<new>,<old>
3. Run:  python manage.py rotate_face_key
4. When it reports nothing unreadable, remove the old key:  FACE_TEMPLATE_KEY=<new>

Templates that no listed key can read are left alone and counted; those people are asked
for their school ID again at their next login.
"""
from django.core.management.base import BaseCommand
from django.db import transaction

from core.idscan import faces
from core.models import RegistrationDraft, User


class Command(BaseCommand):
    help = "Re-encrypt stored face templates with the first key in FACE_TEMPLATE_KEY."

    def handle(self, *args, **options):
        rotated = unreadable = 0
        with transaction.atomic():
            for model in (User, RegistrationDraft):
                rows = model.objects.select_for_update().exclude(face_template__isnull=True)
                for pk, blob in rows.values_list("pk", "face_template"):
                    sealed = faces.rotate(blob)
                    if sealed is None:
                        unreadable += 1
                        continue
                    model.objects.filter(pk=pk).update(face_template=sealed)
                    rotated += 1
        self.stdout.write(self.style.SUCCESS(f"{rotated} face template(s) re-encrypted with the new key."))
        if unreadable:
            self.stdout.write(self.style.WARNING(
                f"{unreadable} template(s) could not be read with any listed key and were left as they were."
            ))
        else:
            self.stdout.write("Every template now uses the first key. You can remove the old key from FACE_TEMPLATE_KEY.")
