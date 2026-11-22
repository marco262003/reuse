from django.contrib import admin
from django.contrib.admin.views.decorators import staff_member_required
from django.urls import include, path, re_path
from django.conf import settings
from django.views.static import serve

# Django's own admin login checks only the password, which would skip the face scan and
# the login throttle. Send anyone who is not signed in to the REUSE login page instead.
admin.site.login = staff_member_required(admin.site.login, login_url="login")

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", include("core.urls")),
]

if settings.SERVE_MEDIA:
    # Uploaded item and profile photos (see SERVE_MEDIA in settings.py).
    urlpatterns += [
        re_path(r"^media/(?P<path>.*)$", serve, {"document_root": settings.MEDIA_ROOT}),
    ]
