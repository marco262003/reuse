"""Login, registration, email verification and password reset endpoints."""
import logging
import time

from django.conf import settings
from django.contrib.auth import logout, update_session_auth_hash
from django.contrib.auth.hashers import make_password
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.contrib.auth.decorators import login_required
from django.views.decorators.http import require_POST
from django.http import JsonResponse

from ..logic import accounts, face_login, registration, validators as v
from .responses import api_view, fail, ok
from .registration import service_fail
from ..idscan.faces import FaceEngineUnavailable
from ..models import Notification, User
from ..logic.borrowing import ServiceError

log = logging.getLogger(__name__)

INVALID_CODE = "Invalid or expired verification code."
BAD_LOGIN = "Email or password is incorrect."
FACE_PAUSED = "We couldn't confirm it's you with the camera, so we sent a sign-in code to your school email."
ENROLL_CODE = "To add your school ID, first enter the code we sent to your school email."
FACE_MESSAGES = {
    "not_confirmed": "We couldn't confirm it's you. Follow the prompts in good light and try again.",
    "no_face": "We couldn't see your face in every step. Keep your face in the frame and don't turn too far.",
    "multiple_faces": "More than one face was in view. Only you should be in the frame.",
}



@api_view(["POST"], auth=False)
def register(request):
    try:
        user = registration.register(request, request.data)
    except ServiceError as exc:
        return service_fail(exc)

    try:
        accounts.send_verification_email(user)
    except Exception:  # noqa: BLE001
        log.exception("Verification email failed for %s", user.email)
        return ok({
            "email_sent": False,
            "message": "Your account was created, but we couldn't send the verification email. "
                       "Log in and choose \"Resend verification link\".",
        }, status=201)
    return ok({"email_sent": True, "message": "A verification link has been sent to your school email."}, status=201)


@api_view(["POST"], auth=False)
def resend_verification(request):
    email = v.normalize_email(request.data.get("email"))
    generic = {"message": "If this account is waiting for verification, we sent a new link to your school email."}
    if v.check_email(email):
        return ok(generic)
    key = f"resend-verify:{email}"
    if cache.get(key):
        return fail("Please wait a minute before asking for another link.", 429)
    cache.set(key, 1, 60)
    user = User.objects.filter(email__iexact=email, is_active=True, is_email_verified=False).first()
    if user:
        try:
            accounts.send_verification_email(user)
        except Exception:  # noqa: BLE001
            log.exception("Verification email failed for %s", email)
    return ok(generic)


# ---------------------------------------------------------------------------
# Login / logout
# ---------------------------------------------------------------------------
def _throttle_key(request, email):
    return f"login-fail:{request.META.get('REMOTE_ADDR', '?')}:{email}"


@api_view(["POST"], auth=False)
def login_view(request):
    """Step 1 of logging in. A correct password starts a pending sign-in; the face scan finishes it."""
    email = v.normalize_email(str(request.data.get("email") or ""))
    password = request.data.get("password") if isinstance(request.data.get("password"), str) else ""
    errors = {}
    if not email:
        errors["email"] = v.REQUIRED
    if not password:
        errors["password"] = v.REQUIRED
    if errors:
        return fail("Please fix the highlighted fields.", errors=errors)

    key = _throttle_key(request, email)
    failures = cache.get(key, 0)
    if failures >= settings.LOGIN_MAX_FAILURES:
        return fail("Too many failed attempts. Try again in 15 minutes.", 429)

    user = User.objects.filter(email__iexact=email).first()
    if user is None:
        make_password(password)  # spend the time a real check takes, so timing doesn't reveal the account
    if user is None or not user.check_password(password):
        cache.set(key, failures + 1, 15 * 60)
        return fail(BAD_LOGIN, 401)  # the same answer for an unknown email and a wrong password
    if not user.is_active:
        return fail("This account has been deactivated. Please contact the administrator.", 403)
    if not user.is_email_verified:
        return fail("Account not verified. Please verify your email before logging in.", 403, code="unverified")

    cache.delete(key)
    face_login.begin(request, user)
    return _next_step(request, user)


# ---------------------------------------------------------------------------
# Step 2 of logging in: face scan, or the email-code fallback
# ---------------------------------------------------------------------------
def _sign_in_again():
    return fail("Your sign-in timed out. Please log in again.", 401, redirect="/login/")


def _next_step(request, user):
    """Tell the browser what this pending sign-in needs next."""
    step = face_login.next_step(request, user)
    if step == "done":
        return ok({"redirect": face_login.complete(request, user)})
    if step == "email_code":
        try:
            face_login.send_code(user)  # no new email when one was sent a moment ago
        except ServiceError as exc:
            return service_fail(exc)
        return ok({"next": step, "message": FACE_PAUSED if face_login.has_usable_template(user) else ENROLL_CODE})
    return ok({"next": step, "attempts_left": face_login.attempts_left(user)})


@api_view(["POST"], auth=False)
def face_scan(request):
    user = face_login.pending_user(request)
    if not user:
        return _sign_in_again()
    if face_login.next_step(request, user) != "face_scan":
        return _next_step(request, user)
    return ok(face_login.start_challenge(request, user))


@api_view(["POST"], auth=False)
def face_verify(request):
    user = face_login.pending_user(request)
    if not user:
        return _sign_in_again()
    if face_login.next_step(request, user) != "face_scan":
        return _next_step(request, user)
    frames = request.data.get("frames")
    if not isinstance(frames, list) or not frames:
        return fail("Take the face scan first.", 400)
    try:
        result, left = face_login.verify(request, user, str(request.data.get("challenge_id") or ""), frames)
    except FaceEngineUnavailable:
        log.exception("Face engine unavailable")
        return fail("Face scan isn't available right now. Please try again in a moment.", 503)

    if result == "success":
        return ok({"redirect": face_login.complete(request, user)})
    if result == "challenge_expired":
        return fail("That took too long. Let's try again.", 410, code=result)
    if result in ("no_face", "multiple_faces"):
        return fail(FACE_MESSAGES[result], 422, code=result, attempts_left=left)
    if left:
        # A mismatch and a failed liveness check look the same from outside.
        return fail(FACE_MESSAGES["not_confirmed"], 401, code="not_confirmed", attempts_left=left)
    try:
        face_login.send_code(user)
    except ServiceError as exc:
        return service_fail(exc)
    return fail(FACE_PAUSED, 423, code="face_paused", next="email_code")


@api_view(["POST"], auth=False)
def enroll_id(request):
    """An account without a reference face (older, or created by an administrator) adds its school ID."""
    user = face_login.pending_user(request)
    if not user:
        return _sign_in_again()
    if face_login.next_step(request, user) != "enroll_id":
        # Only an account with no usable face, after the emailed code in this sign-in, may add one.
        # Otherwise a correct password alone could swap in someone else's face and pass the scan.
        # To replace a face, an administrator uses "Reset face login" first.
        if not face_login.has_usable_template(user):
            return fail(ENROLL_CODE, 409, next="email_code")
        return fail("This account already has a face on file. Ask an administrator to reset it.", 409,
                    code="already_enrolled")
    try:
        registration.enroll(request, user, request.data.get("consent"))
    except ServiceError as exc:
        return service_fail(exc)
    return _next_step(request, user)


@api_view(["POST"], auth=False)
def login_code_send(request):
    user = face_login.pending_user(request)
    if not user:
        return _sign_in_again()
    try:
        wait = face_login.send_code(user)
    except ServiceError as exc:
        return service_fail(exc)
    if wait:
        return fail("Please wait before asking for another code.", 429, retry_after=wait)
    return ok({
        "message": "We sent a sign-in code to your school email.",
        "cooldown": settings.RESET_RESEND_COOLDOWN_SECONDS,
    })


@api_view(["POST"], auth=False)
def login_code_verify(request):
    user = face_login.pending_user(request)
    if not user:
        return _sign_in_again()
    code = str(request.data.get("code") or "").strip()
    if not code:
        return fail("Please fill out the required fields.", errors={"code": v.REQUIRED})
    if not face_login.check_code(request, user, code):
        return fail(INVALID_CODE, 400, errors={"code": INVALID_CODE})
    if not face_login.has_usable_template(user):
        return _next_step(request, user)  # the code proved the inbox: now the school ID, then a face scan
    return ok({"redirect": face_login.complete(request, user)})


@api_view(["POST"])
def logout_view(request):
    logout(request)  # flushes the session on the server
    return ok({"redirect": "/login/"})


# ---------------------------------------------------------------------------
# Password reset: send code -> verify code -> change password
# ---------------------------------------------------------------------------
@api_view(["POST"], auth=False)
def reset_send_code(request):
    # Counted per visitor before anything else, so no one can try many numbers or spam SMS.
    key = f"reset-send:{request.META.get('REMOTE_ADDR', '?')}"
    cache.add(key, 0, 3600)
    if cache.incr(key) > settings.RESET_MAX_SENDS_PER_IP_PER_HOUR:
        return fail("Too many codes requested. Please try again later.", 429, retry_after=3600)

    channel, user, err = accounts.find_user(request.data.get("identifier"))
    if err:
        return fail(err, errors={"identifier": err})
    # The same answer whether or not the account exists, and when no new code is sent.
    sent = ok({
        "channel": channel,
        "cooldown": settings.RESET_RESEND_COOLDOWN_SECONDS,
        "message": f"If this {'email address' if channel == 'email' else 'mobile number'} is registered, "
                   "we sent a verification code to it.",
    })
    if user:
        accounts.issue_reset_code(user, channel)
    return sent


@api_view(["POST"], auth=False)
def reset_verify_code(request):
    identifier = (request.data.get("identifier") or "").strip()
    code = str(request.data.get("code") or "").strip()
    errors = {}
    if not identifier:
        errors["identifier"] = v.REQUIRED
    if not code:
        errors["code"] = v.REQUIRED
    if errors:
        return fail("Please fill out the required fields.", errors=errors)

    channel, user, err = accounts.find_user(identifier)
    if err:
        return fail(err, errors={"identifier": err})
    invalid = fail(INVALID_CODE, 400, errors={"code": INVALID_CODE})
    # An unknown account gets the same answer as a wrong code: this step doesn't reveal who is registered either.
    if not user or not accounts.redeem_reset_code(user, code):
        return invalid

    # The server remembers who passed verification; the next step can't be skipped.
    request.session["reset_user_id"] = user.pk
    request.session["reset_expires"] = time.time() + accounts.RESET_SESSION_SECONDS
    return ok({"redirect": "/change-password/"})


@api_view(["POST"], auth=False)
def reset_change_password(request):
    if not accounts.reset_session_valid(request):
        return fail("Your reset session expired. Please request a new code.", 403, redirect="/reset-password/")

    password = request.data.get("password") or ""
    confirm = request.data.get("confirm_password") or ""
    errors = {}
    if err := v.check_password(password):
        errors["password"] = err
    if not confirm:
        errors["confirm_password"] = v.REQUIRED
    elif password != confirm:
        errors["confirm_password"] = "Passwords do not match."
    if errors:
        return fail("Please fix the highlighted fields.", errors=errors)

    user = User.objects.filter(pk=request.session["reset_user_id"], is_active=True).first()
    if not user:
        return fail("Your reset session expired. Please request a new code.", 403, redirect="/reset-password/")
    accounts.set_new_password(user, password)
    request.session.pop("reset_user_id", None)
    request.session.pop("reset_expires", None)
    return ok({"message": "Your password has been changed successfully.", "redirect": "/login/?pwchanged=1"})


# ---------------------------------------------------------------------------
# Profile
# ---------------------------------------------------------------------------
@api_view(["GET"])
def me(request):
    from .serializers import user_dict

    unread = Notification.objects.filter(user=request.user, is_read=False).count()
    return ok({"user": user_dict(request.user), "unread_count": unread})




@login_required
@require_POST
def upload_profile_image(request):
    """Accept one validated profile photo upload for the authenticated user."""
    uploaded = request.FILES.get("image")
    if not uploaded:
        return fail("Choose a profile photo first.")
    if uploaded.size > 5 * 1024 * 1024:
        return fail("Profile photo must be 5 MB or smaller.")
    try:
        from PIL import Image as PILImage
        uploaded.seek(0)
        img = PILImage.open(uploaded)
        if img.format not in {"JPEG", "PNG", "WEBP"}:
            return fail("Upload a JPG, PNG, or WEBP image.")
        img.verify()
        uploaded.seek(0)
    except Exception:
        return fail("The uploaded file is not a valid image.")
    user = request.user
    if user.profile_image:
        user.profile_image.delete(save=False)
    user.profile_image = uploaded
    user.save(update_fields=["profile_image"])
    from .serializers import user_dict
    return ok({"message": "Profile photo updated.", "user": user_dict(user)})


@api_view(["POST"])
def change_password(request):
    current = request.data.get("current_password") or ""
    password = request.data.get("password") or ""
    confirm = request.data.get("confirm_password") or ""
    errors = {}
    if not current:
        errors["current_password"] = v.REQUIRED
    elif not request.user.check_password(current):
        errors["current_password"] = "Current password is incorrect."
    if err := v.check_password(password):
        errors["password"] = err
    if not confirm:
        errors["confirm_password"] = v.REQUIRED
    elif password != confirm:
        errors["confirm_password"] = "Passwords do not match."
    if errors:
        return fail("Please fix the highlighted fields.", errors=errors)

    accounts.change_password(request.user, password)
    update_session_auth_hash(request, request.user)  # keep this session, drop the others
    return ok({"message": "Password changed successfully."})
