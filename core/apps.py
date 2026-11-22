from django.apps import AppConfig
from django.conf import settings
from django.core import checks


class CoreConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "core"


@checks.register(checks.Tags.security)
def face_key_is_set(app_configs, **kwargs):
    """Shown by runserver, migrate and check: the most likely way every saved face becomes unreadable."""
    if settings.DEBUG or settings.FACE_TEMPLATE_KEY:
        return []
    return [checks.Warning(
        "FACE_TEMPLATE_KEY is empty, so saved faces are encrypted with a key made from SECRET_KEY. "
        "If SECRET_KEY ever changes, no saved face can be read and every user must add their school ID again.",
        hint='Set FACE_TEMPLATE_KEY in .env (python -c "from cryptography.fernet import Fernet; '
             'print(Fernet.generate_key().decode())"), then run: python manage.py rotate_face_key',
        id="core.W001",
    )]
