"""Account rules: email verification, password reset and change, and what staff may do to an account."""
import hashlib
import hmac
import logging
import secrets
import time
from datetime import timedelta

from django.conf import settings
from django.core import signing
from django.core.mail import send_mail
from django.db.models import F
from django.utils import timezone

from ..integrations.sms_textbee import SMSNotConfigured, send_sms
from ..models import NotificationType, PasswordResetCode, User
from . import validators as v
from .borrowing import audit
from .notifications import create_notification
from .security import invalidate_user_sessions

log = logging.getLogger(__name__)

VERIFY_SALT = "reuse-email-verify"
RESET_SESSION_SECONDS = 10 * 60


# ---------------------------------------------------------------------------
# Email verification
# ---------------------------------------------------------------------------
def make_verify_token(user):
    return signing.dumps({"uid": user.pk}, salt=VERIFY_SALT)


def read_verify_token(token):
    """Return the user for a valid, unexpired token, otherwise None."""
    try:
        data = signing.loads(token, salt=VERIFY_SALT, max_age=settings.EMAIL_VERIFY_MAX_AGE_SECONDS)
    except signing.BadSignature:  # includes SignatureExpired
        return None
    return User.objects.filter(pk=data.get("uid")).first()


def send_verification_email(user):
    link = f"{settings.SITE_URL}/verify-email/{make_verify_token(user)}/"
    body = (
        f"Hi {user.full_name},\n\n"
        "Welcome to REUSE. Please verify your school email by opening this link:\n"
        f"{link}\n\n"
        "The link works for 3 days. If you didn't create this account, ignore this email."
    )
    send_mail(
        "Verify your REUSE account",
        body,
        settings.DEFAULT_FROM_EMAIL,
        [user.email],
    )


def mark_email_verified(user):
    if not user.is_email_verified:
        user.is_email_verified = True
        user.save(update_fields=["is_email_verified"])
        create_notification(
            user, NotificationType.ACCOUNT_VERIFIED,
            "Your account has been successfully verified. You can now use REUSE.",
            channels=("web",),
        )


# ---------------------------------------------------------------------------
# Password reset: send code -> verify code -> change password
# ---------------------------------------------------------------------------
def hash_code(user, code):
    return hmac.new(settings.SECRET_KEY.encode(), f"{user.pk}:{code}".encode(), hashlib.sha256).hexdigest()


def find_user(identifier):
    """Return (channel, user, error_message)."""
    identifier = (identifier or "").strip()
    if not identifier:
        return None, None, v.REQUIRED
    if "@" in identifier:
        email = v.normalize_email(identifier)
        if err := v.check_email(email):
            return None, None, err
        return "email", User.objects.filter(email__iexact=email, is_active=True).first(), None
    mobile = v.normalize_mobile(identifier)
    if not mobile:
        return None, None, "Enter your registered mobile number in +63 format."
    return "sms", User.objects.filter(mobile=mobile, is_active=True).first(), None


def send_reset_code(user, channel, code):
    minutes = settings.RESET_CODE_TTL_SECONDS // 60
    text = f"Your REUSE verification code is {code}. It expires in {minutes} minutes. Don't share it with anyone."
    if channel == "email":
        send_mail("Your REUSE verification code", text, settings.DEFAULT_FROM_EMAIL, [user.email])
        return
    try:
        send_sms(user.mobile, text)
    except SMSNotConfigured:
        if not settings.DEBUG:
            raise
        log.warning("DEV ONLY - SMS provider not configured. Reset code for %s is %s", user.mobile, code)


def issue_reset_code(user, channel):
    """Send a new code, unless one went out a moment ago or the hourly limit is reached."""
    now = timezone.now()
    recent = PasswordResetCode.objects.filter(user=user, purpose="reset", created_at__gte=now - timedelta(hours=1))
    last = recent.first()  # newest first
    if last and (now - last.created_at).total_seconds() < settings.RESET_RESEND_COOLDOWN_SECONDS:
        return
    if recent.count() >= settings.RESET_MAX_SENDS_PER_HOUR:
        return

    code = f"{secrets.randbelow(10 ** 6):06d}"
    record = PasswordResetCode.objects.create(
        user=user, channel=channel, code_hash=hash_code(user, code),
        expires_at=now + timedelta(seconds=settings.RESET_CODE_TTL_SECONDS),
    )
    try:
        send_reset_code(user, channel, code)
    except Exception:  # noqa: BLE001
        # Answered like an unknown account, or an outage would show who is registered.
        # The code is deleted, so the person may ask again at once.
        log.exception("Could not send reset code to user %s", user.pk)
        record.delete()


def redeem_reset_code(user, code):
    """True only when this call used up a valid, unexpired reset code."""
    record = PasswordResetCode.objects.filter(user=user, purpose="reset", consumed=False).first()
    if not record or record.expires_at < timezone.now() or record.attempts >= settings.RESET_MAX_ATTEMPTS:
        return False
    PasswordResetCode.objects.filter(pk=record.pk).update(attempts=F("attempts") + 1)
    if not hmac.compare_digest(record.code_hash, hash_code(user, code)):
        return False
    # Nothing is updated when someone used it a split second earlier.
    return bool(PasswordResetCode.objects.filter(pk=record.pk, consumed=False).update(consumed=True))


def reset_session_valid(request):
    return bool(
        request.session.get("reset_user_id")
        and request.session.get("reset_expires", 0) > time.time()
    )


def set_new_password(user, password):
    user.set_password(password)
    user.save(update_fields=["password"])
    invalidate_user_sessions(user)
    audit(user, "password_reset", user)


def change_password(user, password):
    user.set_password(password)
    user.save(update_fields=["password"])
    audit(user, "password_changed", user)
