"""Django's built-in admin (/admin/), trimmed to what the REUSE dashboard (/admin-dashboard/) does not have:
granting staff rights and notification settings (Users), the full verification log, and Notify Me subscriptions.
Items, requests, borrowings, audit logs and sent messages are managed in the dashboard only."""
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth.forms import UserChangeForm, UserCreationForm
from django.contrib.auth.models import Group

from .models import ItemSubscription, User, VerificationRecord
from .logic.accounts import deactivate_account
from .logic.borrowing import audit

admin.site.unregister(Group)  # REUSE doesn't use permission groups


# ---------------------------------------------------------------------------
# Users
# ---------------------------------------------------------------------------
class UserCreateForm(UserCreationForm):
    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("email", "first_name", "middle_name", "last_name", "suffix", "mobile", "user_type")


class UserEditForm(UserChangeForm):
    class Meta(UserChangeForm.Meta):
        model = User
        fields = "__all__"


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    form = UserEditForm
    add_form = UserCreateForm
    ordering = ("email",)
    list_display = ("email", "full_name", "user_type", "is_email_verified", "is_active")
    list_filter = ("user_type", "is_email_verified", "is_active", "is_staff")
    search_fields = ("email", "first_name", "last_name", "mobile", "student_id_number")
    readonly_fields = ("face_model", "face_enrolled_at", "consent_at")
    fieldsets = (
        (None, {"fields": ("email", "password")}),
        ("Name", {"fields": ("first_name", "middle_name", "last_name", "suffix")}),
        ("Profile", {"fields": ("mobile", "user_type", "is_email_verified", "notify_email", "notify_sms")}),
        ("From the school ID", {"fields": (
            "student_id_number", "program", "year_level", "college", "sex",
        )}),
        ("Face login", {"fields": ("face_model", "face_enrolled_at", "consent_at")}),
        ("Permissions", {"fields": ("is_active", "is_staff", "is_superuser", "groups", "user_permissions")}),
        ("Dates", {"fields": ("last_login", "date_joined")}),
    )
    add_fieldsets = (
        (None, {"classes": ("wide",), "fields": (
            "email", "first_name", "middle_name", "last_name", "suffix", "mobile", "user_type", "password1", "password2",
        )}),
    )
    actions = ["deactivate_accounts", "reactivate_accounts"]

    @admin.action(description="Deactivate selected accounts (blocks login, ends sessions)")
    def deactivate_accounts(self, request, queryset):
        for user in queryset:
            deactivate_account(user, request.user)  # also frees stock held by their requests
        self.message_user(request, f"{queryset.count()} account(s) deactivated.")

    @admin.action(description="Reactivate selected accounts")
    def reactivate_accounts(self, request, queryset):
        for user in queryset:
            user.is_active = True
            user.save(update_fields=["is_active"])
            audit(request.user, "account_reactivated", user)
        self.message_user(request, f"{queryset.count()} account(s) reactivated.")


# ---------------------------------------------------------------------------
# Read-only verification log, and Notify Me subscriptions
# ---------------------------------------------------------------------------
class ReadOnlyAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(VerificationRecord)
class VerificationRecordAdmin(ReadOnlyAdmin):
    list_display = ("created_at", "user", "kind", "outcome", "similarity", "ip")
    list_filter = ("kind", "outcome")
    search_fields = ("user__email", "ip")


admin.site.register(ItemSubscription)
