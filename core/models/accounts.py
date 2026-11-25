"""Accounts: who can sign in, and the codes that reset a password or finish a sign-in."""
from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.db import models
from django.utils import timezone


class UserType(models.TextChoices):
    STUDENT = "student", "Student"
    FACULTY = "faculty", "Faculty"
    STAFF = "staff", "Staff"


class UserManager(BaseUserManager):
    use_in_migrations = True

    def _create_user(self, email, password, **extra):
        if not email:
            raise ValueError("An email address is required.")
        user = self.model(email=self.normalize_email(email).lower(), **extra)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_user(self, email, password=None, **extra):
        extra.setdefault("is_staff", False)
        extra.setdefault("is_superuser", False)
        return self._create_user(email, password, **extra)

    def create_superuser(self, email, password=None, **extra):
        extra.setdefault("is_staff", True)
        extra.setdefault("is_superuser", True)
        extra.setdefault("is_email_verified", True)
        return self._create_user(email, password, **extra)


class User(AbstractBaseUser, PermissionsMixin):
    email = models.EmailField(unique=True)
    # The name is kept as separate parts, never as one string.
    first_name = models.CharField(max_length=60)
    middle_name = models.CharField(max_length=60, blank=True)
    last_name = models.CharField(max_length=60)
    suffix = models.CharField(max_length=10, blank=True)
    mobile =models.CharField(max_length=13, unique=True, null=True, blank=True)  # stored as +639XXXXXXXXX
    user_type = models.CharField(max_length=10, choices=UserType.choices, default=UserType.STUDENT)

    is_active = models.BooleanField(default=True)  # False = deactivated by an admin
    is_staff = models.BooleanField(default=False)
    is_email_verified = models.BooleanField(default=False)
    profile_image = models.ImageField(upload_to="profiles/", blank=True, null=True)

    # Consent for email / SMS notifications (web notifications are always saved).
    notify_email = models.BooleanField(default=True)
    notify_sms = models.BooleanField(default=True)
    # Staff only: when they last opened the Notifications page; newer attention items count as new.
    alerts_seen_at = models.DateTimeField(null=True, blank=True)

    date_joined = models.DateTimeField(default=timezone.now)

    # Read from the school ID at registration; the person can correct any of them.
    student_id_number = models.CharField(max_length=20, unique=True, null=True, blank=True)
    program = models.CharField(max_length=120, blank=True)
    year_level = models.CharField(max_length=20, blank=True)
    sex = models.CharField(max_length=10, blank=True)
    college = models.CharField(max_length=120, blank=True)

    # Face login. The template is an encrypted list of numbers made from the ID portrait, not a photo.
    face_template = models.BinaryField(null=True, blank=True, editable=False)
    face_model = models.CharField(max_length=40, blank=True)
    face_enrolled_at = models.DateTimeField(null=True, blank=True)
    consent_at = models.DateTimeField(null=True, blank=True)  # agreed to ID and face processing

    objects = UserManager()

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["first_name", "last_name"]

    def __str__(self):
        return self.email

    @property
    def full_name(self):
        middle = f"{self.middle_name}." if len(self.middle_name) == 1 else self.middle_name  # older accounts keep a full middle name
        return " ".join(part for part in (self.first_name, middle, self.last_name, self.suffix) if part)

    @property
    def short_name(self):
        return f"{self.first_name} {self.last_name}".strip()


class PasswordResetCode(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="reset_codes")
    channel = models.CharField(max_length=5, choices=[("email", "Email"), ("sms", "SMS")])
    # "login" codes finish a sign-in when the face scan could not; they never reset a password.
    purpose = models.CharField(max_length=5, choices=[("reset", "Password reset"), ("login", "Sign-in")], default="reset")
    code_hash = models.CharField(max_length=64)
    created_at = models.DateTimeField(default=timezone.now)
    expires_at = models.DateTimeField()
    attempts = models.PositiveSmallIntegerField(default=0)
    consumed = models.BooleanField(default=False)

    class Meta:
        ordering = ["-created_at"]
