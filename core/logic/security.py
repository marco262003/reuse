import logging

from django.conf import settings
from django.contrib.sessions.models import Session
from django.utils import timezone


def invalidate_user_sessions(user, keep_key=None):
    """
    Log a user out everywhere (password reset, account deactivation).
    Simple version: fine for a campus-sized deployment. For very large session
    tables, store the user id on the session row instead.
    """
    for session in Session.objects.filter(expire_date__gte=timezone.now()):
        if keep_key and session.session_key == keep_key:
            continue
        if str(session.get_decoded().get("_auth_user_id")) == str(user.pk):
            session.delete()


log = logging.getLogger(__name__)
_proxy_warning_shown = False


def real_client_address(get_response):
    """
    Behind ngrok every request comes from 127.0.0.1. With BEHIND_PROXY on, take the visitor's
    address from the last X-Forwarded-For entry: the proxy adds it, and a visitor can only fake
    the entries before it. Login limits, ID-read limits and the audit log all read REMOTE_ADDR.
    """
    def middleware(request):
        global _proxy_warning_shown
        forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
        if settings.BEHIND_PROXY and forwarded:
            request.META["REMOTE_ADDR"] = forwarded.rsplit(",", 1)[-1].strip()
        elif forwarded and not _proxy_warning_shown:
            _proxy_warning_shown = True
            log.warning("Requests arrive through a proxy such as ngrok, so every visitor looks like %s. "
                        "Set DJANGO_BEHIND_PROXY=1, or login and reset limits are shared by everyone.",
                        request.META.get("REMOTE_ADDR"))
        return get_response(request)
    return middleware
