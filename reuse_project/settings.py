
"""
Django settings for the REUSE project.

Environment-specific settings are read from environment variables.
Local development values are loaded from the .env file.
"""

import os
import sys
from datetime import time
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


# --- Environment variables ---------------------------------------------------
# Shell environment variables take precedence over .env values.
def _load_env_file(path):
    if not path.exists():
        return

    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()

        if not line or line.startswith("#") or "=" not in line:
            continue

        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()

        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]

        os.environ.setdefault(key, value)


_load_env_file(BASE_DIR / ".env")


# --- Security -----------------------------------------------------------------
SECRET_KEY = os.environ.get(
    "DJANGO_SECRET_KEY",
    "dev-only-secret-change-me",
)
# Off unless DJANGO_DEBUG=1 is set (the local .env sets it), so a missing .env is never an insecure server.
DEBUG = os.environ.get("DJANGO_DEBUG", "0") == "1"

if not DEBUG and SECRET_KEY == "dev-only-secret-change-me":
    from django.core.exceptions import ImproperlyConfigured

    raise ImproperlyConfigured("Set DJANGO_SECRET_KEY in .env (or the environment) when DJANGO_DEBUG is not 1.")

ALLOWED_HOSTS = [
    host.strip()
    for host in os.environ.get(
        "DJANGO_ALLOWED_HOSTS",
        "localhost,127.0.0.1",
    ).split(",")
    if host.strip()
]

CSRF_TRUSTED_ORIGINS = [
    origin.strip()
    for origin in os.environ.get(
        "DJANGO_CSRF_TRUSTED_ORIGINS",
        "",
    ).split(",")
    if origin.strip()
]


# --- Applications -------------------------------------------------------------
INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "core",
]


# --- Middleware ---------------------------------------------------------------
MIDDLEWARE = [
    "core.logic.security.real_client_address",
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]


# --- URL and templates --------------------------------------------------------
ROOT_URLCONF = "reuse_project.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "reuse_project.wsgi.application"


# --- Database -----------------------------------------------------------------
# PostgreSQL is required for normal development.
# SQLite is available only when DB_ENGINE=sqlite is explicitly requested.
DB_ENGINE = os.environ.get("DB_ENGINE", "postgres").lower()

if DB_ENGINE == "sqlite":
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
        }
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": os.environ.get("DB_NAME", "reuse"),
            "USER": os.environ.get("DB_USER", "reuse_user"),
            "PASSWORD": os.environ.get("DB_PASSWORD", ""),
            "HOST": os.environ.get("DB_HOST", "127.0.0.1"),
            "PORT": os.environ.get("DB_PORT", "5432"),
            "CONN_MAX_AGE": 60,
        }
    }


# --- Authentication -----------------------------------------------------------
AUTH_USER_MODEL = "core.User"
LOGIN_URL = "login"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Password rules are enforced by core.logic.validators.
AUTH_PASSWORD_VALIDATORS = []

# New passwords are hashed with Argon2. Older PBKDF2 hashes still work and are
# re-hashed with Argon2 the next time their owner logs in.
PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.Argon2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
]
if "test" in sys.argv:
    # Hashing speed is not what the tests check; one test switches the real hashers back on.
    PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]


# --- Language and time --------------------------------------------------------
LANGUAGE_CODE = "en-us"
TIME_ZONE = "Asia/Manila"
USE_I18N = True
USE_TZ = True


# --- Static and uploaded media ------------------------------------------------
STATIC_URL = "/static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "core.storage.VersionedStaticStorage"},
}

MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"
# Django serves uploaded photos itself only with DEBUG on. DJANGO_SERVE_MEDIA=1 keeps that
# with DEBUG off, for a demo shared through a tunnel such as ngrok. A real server should
# serve /media/ from the web server or object storage instead.
SERVE_MEDIA = DEBUG or os.environ.get("DJANGO_SERVE_MEDIA", "0") == "1"
# DJANGO_BEHIND_PROXY=1 only when the site is reached through exactly one proxy such as ngrok.
# Without a proxy it must stay off, or any visitor could pick their own address with a header.
BEHIND_PROXY = os.environ.get("DJANGO_BEHIND_PROXY", "0") == "1"

# Errors always reach the terminal, also with DEBUG off (Django would otherwise only email them).
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": "WARNING"},
    "loggers": {"django.request": {"handlers": ["console"], "level": "ERROR", "propagate": False}},
}


# --- Sessions and CSRF ---------------------------------------------------------
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
# SESSION_COOKIE_AGE is set in registration_config.py with the other sign-in timings.

SESSION_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SECURE = not DEBUG
SECURE_CONTENT_TYPE_NOSNIFF = True


# --- Cache --------------------------------------------------------------------
# Suitable for local development. Use a shared cache for multi-worker deployment.
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
    }
}


# --- Email --------------------------------------------------------------------
SITE_URL = os.environ.get("SITE_URL", "http://127.0.0.1:8000")
DEFAULT_FROM_EMAIL = os.environ.get(
    "DEFAULT_FROM_EMAIL",
    "REUSE <no-reply@reuse.local>",
)

if os.environ.get("EMAILJS_SERVICE_ID"):
    # EmailJS over HTTPS: sends with the email account connected in EmailJS (core/integrations/email_emailjs.py).
    # Its template must use {{to_email}}, {{subject}} and {{message}}; see README.
    EMAIL_BACKEND = "core.integrations.email_emailjs.EmailJSBackend"
    EMAILJS_SERVICE_ID = os.environ["EMAILJS_SERVICE_ID"]
    EMAILJS_TEMPLATE_ID = os.environ.get("EMAILJS_TEMPLATE_ID", "")
    EMAILJS_PUBLIC_KEY = os.environ.get("EMAILJS_PUBLIC_KEY", "")
    EMAILJS_PRIVATE_KEY = os.environ.get("EMAILJS_PRIVATE_KEY", "")
elif os.environ.get("EMAIL_HOST"):
    EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
    EMAIL_TIMEOUT = 20  # seconds; Django's default waits forever and would freeze the background sender
    EMAIL_HOST = os.environ["EMAIL_HOST"]
    EMAIL_PORT = int(os.environ.get("EMAIL_PORT", "587"))
    EMAIL_HOST_USER = os.environ.get("EMAIL_HOST_USER", "")
    EMAIL_HOST_PASSWORD = os.environ.get("EMAIL_HOST_PASSWORD", "")
    EMAIL_USE_TLS = os.environ.get("EMAIL_USE_TLS", "1") == "1"
else:
    # Development emails are printed in the terminal.
    EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"


# --- SMS ----------------------------------------------------------------------
# SMS goes through textbee.dev (an Android phone with a SIM sends the messages).
# Without TEXTBEE_API_KEY, SMS deliveries are recorded as skipped, never as sent.
TEXTBEE_API_KEY = os.environ.get("TEXTBEE_API_KEY", "")
TEXTBEE_DEVICE_ID = os.environ.get("TEXTBEE_DEVICE_ID", "")  # optional; default device if empty
TEXTBEE_BASE_URL = os.environ.get("TEXTBEE_BASE_URL", "https://api.textbee.dev/api/v1")


# --- ID-first registration and face login ------------------------------------------
# Every tunable value (thresholds, retries, file limits, session lengths, ID templates)
# lives in registration_config.py.
from reuse_project.registration_config import *  # noqa: E402,F401,F403


# --- REUSE business rules -----------------------------------------------------
RESET_CODE_TTL_SECONDS = 10 * 60
RESET_RESEND_COOLDOWN_SECONDS = 60
RESET_MAX_SENDS_PER_HOUR = 5
RESET_MAX_SENDS_PER_IP_PER_HOUR = 10  # code requests from one visitor, for any account
RESET_MAX_ATTEMPTS = 5

EMAIL_VERIFY_MAX_AGE_SECONDS = 3 * 24 * 60 * 60
LOGIN_MAX_FAILURES = 10
DUE_SOON_HOURS = 24
# Email/SMS are sent on a background thread so admin pages don't wait for them. Tests send
# them straight away, so they can check the result.
NOTIFY_IN_BACKGROUND = "test" not in sys.argv
# A pending request expires at its borrow time. An approved reservation may still be picked up
# this long after it; then process_due_notifications cancels it, so its units go back into stock.
PICKUP_GRACE_HOURS = 24
# Overdue policy: a warning this long after the due time, then the late mark and a borrowing block.
OVERDUE_WARNING_MINUTES = 30
OVERDUE_PENALTY_MINUTES = 60
# Office hours, every day (Philippine time). Pickups start before closing; returns are taken
# until closing. The request form reads these too, so they are set only here.
OFFICE_OPENS = time(7, 0)
OFFICE_CLOSES = time(17, 0)
MIN_BORROW_HOURS = 3
# Longest loan in days. None = no limit; set it once the lending office confirms the number.
MAX_BORROW_DAYS = None
