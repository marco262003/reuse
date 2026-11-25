"""Pages (HTML). All data is loaded by the JavaScript through the /api/ endpoints."""
from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.views.decorators.csrf import ensure_csrf_cookie

from ..logic import registration_fields as rf
from ..api.auth import read_verify_token, reset_session_valid
from ..models import Category, NotificationType
from ..logic.notifications import create_notification


def _guest_page(template, context=None):
    @ensure_csrf_cookie
    def view(request):
        if request.user.is_authenticated:
            return redirect("staff_dashboard" if request.user.is_staff else "dashboard")
        return render(request, template, context() if context else None)

    return view


def _registration_context():
    megabytes = settings.ID_UPLOAD_MAX_BYTES // (1024 * 1024)
    return {
        # The form is drawn from the field classification, and the same list drives the autofill script.
        "id_fields": [f for f in rf.FIELDS if f.source == rf.ID],
        "manual_fields": [f for f in rf.FIELDS if f.source == rf.MANUAL],
        "registration_schema": rf.schema(),
        "upload_limits": {"max_bytes": settings.ID_UPLOAD_MAX_BYTES, "types": list(settings.ID_UPLOAD_TYPES), "megabytes": megabytes},
        "id_retention_days": settings.ID_IMAGE_RETENTION_DAYS,
    }


login_page = _guest_page("auth/login.html", _registration_context)
create_account_page = _guest_page("auth/create_account.html", _registration_context)
reset_password_page = _guest_page("auth/reset_password.html")


@ensure_csrf_cookie
def change_password_page(request):
    # Only reachable after a reset code was verified on the server.
    if not reset_session_valid(request):
        return redirect("reset_password")
    return render(request, "auth/change_password.html")


def verify_email(request, token):
    user = read_verify_token(token)
    if not user:
        return redirect("/login/?verify_error=1")
    if not user.is_email_verified:
        user.is_email_verified = True
        user.save(update_fields=["is_email_verified"])
        create_notification(
            user, NotificationType.ACCOUNT_VERIFIED,
            "Your account has been successfully verified. You can now use REUSE.",
            channels=("web",),
        )
    return redirect("/login/?verified=1")


def _app_page(template):
    # Staff may use the borrower side too ("User View"). The safeguard against handling
    # their own transactions lives in services.py.
    @login_required
    @ensure_csrf_cookie
    def view(request):
        return render(request, template, {"categories": Category.choices, "borrow_rules": {
            "opens": f"{settings.OFFICE_OPENS:%H:%M}", "closes": f"{settings.OFFICE_CLOSES:%H:%M}",
            "min_hours": settings.MIN_BORROW_HOURS,
        }})

    return view


dashboard_page = _app_page("user/dashboard.html")
browse_page = _app_page("user/browse.html")
requests_page = _app_page("user/my_requests.html")
borrowed_page = _app_page("user/borrowed.html")
profile_page = _app_page("user/profile.html")
notifications_page = _app_page("user/notifications.html")
