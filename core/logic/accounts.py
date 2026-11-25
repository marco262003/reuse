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
from ..models import NotificationType, PasswordResetCode, User, UserType
from . import names, validators as v
from .borrowing import ServiceError, audit, close_open_requests
from .notifications import create_notification
from .registration import discard_id_images
from .security import invalidate_user_sessions

log = logging.getLogger(__name__)

VERIFY_SALT = "reuse-email-verify"
RESET_SESSION_SECONDS = 10 * 60


# ---------------------------------------------------------------------------
# Email verification
# ---------------------------------------------------------------------------
def make_verify_token(user):
    # The email rides along, so a link only confirms the address it was sent to.
    return signing.dumps({"uid": user.pk, "email": user.email}, salt=VERIFY_SALT)


def read_verify_token(token):
    """Return the user for a valid, unexpired token, otherwise None."""
    try:
        data = signing.loads(token, salt=VERIFY_SALT, max_age=settings.EMAIL_VERIFY_MAX_AGE_SECONDS)
    except signing.BadSignature:  # includes SignatureExpired
        return None
    user = User.objects.filter(pk=data.get("uid")).first()
    if user and "email" in data and data["email"].lower() != user.email.lower():
        return None  # the email changed after this link was sent; links from before tokens carried it still work
    return user


def send_verification_email(user, changed=False):
    link = f"{settings.SITE_URL}/verify-email/{make_verify_token(user)}/"
    if changed:
        subject = "Confirm your new REUSE email"
        intro = "An administrator changed the email on your REUSE account to this address. Please confirm it by opening this link:"
        outro = "The link works for 3 days."
    else:
        subject = "Verify your REUSE account"
        intro = "Welcome to REUSE. Please verify your school email by opening this link:"
        outro = "The link works for 3 days. If you didn't create this account, ignore this email."
    send_mail(subject, f"Hi {user.full_name},\n\n{intro}\n{link}\n\n{outro}", settings.DEFAULT_FROM_EMAIL, [user.email])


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


# ---------------------------------------------------------------------------
# What staff may do to an account
# ---------------------------------------------------------------------------
STAFF_ONLY_SUPERUSER = "Only a superuser can change a staff account."


def may_manage(actor, user):
    """
    Staff accounts are changed only by a superuser. Otherwise one staff member could change
    another's email, reset that password and take the account over, or lock them out.
    """
    return not (user.is_staff and not actor.is_superuser)


def read_user_form(post, user=None):
    """Return (values, errors) using the same rules as self-registration."""
    values = {
        "first_name": names.clean_name_part(post.get("first_name")),
        "middle_name": names.clean_middle_initial(post.get("middle_name")),
        "last_name": names.clean_name_part(post.get("last_name")),
        "suffix": names.clean_suffix(post.get("suffix")),
        "email": v.normalize_email(post.get("email")),
        "mobile": v.normalize_mobile(post.get("mobile", "")),
        "user_type": post.get("user_type", ""),
    }
    others = User.objects.exclude(pk=user.pk) if user else User.objects.all()
    errors = []
    for name, label, required in (("first_name", "First name", True), ("middle_name", "Middle initial", False), ("last_name", "Last name", True)):
        if err := names.check_name_part(values[name], required): errors.append(f"{label}: {err}")
    if err := names.check_suffix(values["suffix"]): errors.append(f"Suffix: {err}")
    if err := v.check_email(values["email"]): errors.append(err)
    elif others.filter(email__iexact=values["email"]).exists(): errors.append("This email is already registered.")
    if not values["mobile"]: errors.append("Enter a valid Philippine mobile number (+63 9XX XXX XXXX).")
    elif others.filter(mobile=values["mobile"]).exists(): errors.append("This mobile number is already registered.")
    if values["user_type"] not in UserType.values: errors.append("Select Student, Faculty or Staff.")
    return values, errors


def create_account(values, by):
    """Return (user, emailed). No password yet: the person sets one with a reset code sent to this
    school email, and adds their school ID the first time they log in."""
    user = User.objects.create_user(password=None, is_email_verified=True, **values)
    audit(by, "account_created", user)
    try:
        send_mail(
            "Your REUSE account",
            f"Hi {user.full_name},\n\nAn administrator created a REUSE account for you. "
            f"Set your password here using this email address:\n{settings.SITE_URL}/reset-password/\n\n"
            "Have your school ID ready the first time you log in.",
            settings.DEFAULT_FROM_EMAIL, [user.email],
        )
    except Exception:  # noqa: BLE001
        return user, False
    return user, True


def update_account(user, values, by):
    """Save staff edits. A changed email must be confirmed again and the old address is told.
    Returns False if an email about the change could not be sent (the edit is saved either way)."""
    old_email = user.email
    for field, value in values.items():
        setattr(user, field, value)
    changed = user.email.lower() != old_email.lower()  # Django admin may have stored capitals; the form lowercases
    if changed:
        user.is_email_verified = False
    user.save(update_fields=list(values) + (["is_email_verified"] if changed else []))
    audit(by, "account_updated", user, {"old_email": old_email} if changed else None)
    if not changed:
        return True
    sent = True
    for send in (
        lambda: send_verification_email(user, changed=True),
        lambda: send_mail(
            "Your REUSE email was changed",
            f"Hi {user.full_name},\n\nAn administrator changed the email on your REUSE account to {user.email}. "
            "You can't sign in until that address is confirmed.\n\nIf this is wrong, contact the REUSE office.",
            settings.DEFAULT_FROM_EMAIL, [old_email],
        ),
    ):
        try:
            send()  # each separately: one failing must not stop the other
        except Exception:  # noqa: BLE001
            log.exception("Could not send an email about the email change of user %s", user.pk)
            sent = False
    return sent


def delete_account(user, by):
    if user.pk == by.pk:
        raise ServiceError("You cannot delete your own account here.")
    if user.requests.exists() or user.borrowings.exists():
        # Borrowing records must survive, so these accounts can only be deactivated.
        raise ServiceError("This account has borrowing history. Deactivate it instead.")
    discard_id_images(user)
    if user.profile_image:
        user.profile_image.delete(save=False)
    audit(by, "account_deleted", user)
    user.delete()  # the face template and the verification log go with the account


def reset_face(user, by):
    """Forget the person's face template. They add their school ID again the next time they log in."""
    discard_id_images(user)
    user.face_template, user.face_model, user.face_enrolled_at = None, "", None
    user.save(update_fields=["face_template", "face_model", "face_enrolled_at"])
    audit(by, "face_reset", user)


def deactivate_account(user, by):
    """Block login, end every session, and free the stock their open requests hold. Returns (canceled, released)."""
    user.is_active = False
    user.save(update_fields=["is_active"])
    audit(by, "account_deactivated", user)
    invalidate_user_sessions(user)
    return close_open_requests(user, by)
