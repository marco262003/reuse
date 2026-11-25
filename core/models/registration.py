"""ID-first registration and face login: sign-ups in progress, uploaded IDs and the verification log."""
import uuid

from django.db import models
from django.db.models import Q
from django.utils import timezone

from .accounts import User


class RegistrationDraft(models.Model):
    """A sign-up in progress. Its id lives in the visitor's session and authorises the ID calls."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(default=timezone.now)
    expires_at = models.DateTimeField()
    ip = models.GenericIPAddressField(null=True, blank=True)
    uploads = models.PositiveSmallIntegerField(default=0)
    extractions = models.PositiveSmallIntegerField(default=0)
    # Held here until the account exists.
    face_template = models.BinaryField(null=True, blank=True, editable=False)
    face_model = models.CharField(max_length=40, blank=True)


class IDSide(models.TextChoices):
    FRONT = "front", "Front"
    BACK = "back", "Back"


class IDDocument(models.Model):
    """What we know about an uploaded school ID image. The image itself lives in object storage."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    draft = models.ForeignKey(RegistrationDraft, null=True, blank=True, on_delete=models.CASCADE, related_name="documents")
    user = models.ForeignKey(User, null=True, blank=True, on_delete=models.CASCADE, related_name="id_documents")
    side = models.CharField(max_length=5, choices=IDSide.choices)
    storage_key = models.CharField(max_length=200)
    content_type = models.CharField(max_length=30)
    size_bytes = models.PositiveIntegerField(default=0)
    sha256 = models.CharField(max_length=64, blank=True, db_index=True)
    raw_name = models.TextField(blank=True)  # the name exactly as OCR read it, for audit
    name_format = models.CharField(max_length=10, blank=True)
    field_confidence = models.JSONField(default=dict, blank=True)  # field name -> confidence, no values
    face_found = models.BooleanField(default=False)
    ocr_engine = models.CharField(max_length=40, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    image_deleted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["sha256"], condition=Q(user__isnull=False, side="front"), name="one_account_per_id_image",
            )
        ]


class VerificationKind(models.TextChoices):
    ID_EXTRACT = "id_extract", "ID read"
    FACE_LOGIN = "face_login", "Face scan"
    EMAIL_CODE = "email_code", "Email code"


class VerificationOutcome(models.TextChoices):
    SUCCESS = "success", "Success"
    NO_MATCH = "no_match", "Face did not match"
    LIVENESS_FAILED = "liveness_failed", "Liveness check failed"
    NO_FACE = "no_face", "No face found"
    MULTIPLE_FACES = "multiple_faces", "More than one face"
    BAD_FILE = "bad_file", "Unusable file"
    DUPLICATE = "duplicate", "ID already registered"
    WRONG_CODE = "wrong_code", "Wrong code"
    ERROR = "error", "Error"


class VerificationRecord(models.Model):
    """Audit log of ID checks and face logins. It never holds images or face templates."""

    user = models.ForeignKey(User, null=True, blank=True, on_delete=models.CASCADE, related_name="verification_records")
    draft_id = models.UUIDField(null=True, blank=True)
    kind = models.CharField(max_length=10, choices=VerificationKind.choices)
    outcome = models.CharField(max_length=15, choices=VerificationOutcome.choices)
    similarity = models.FloatField(null=True, blank=True)
    ip = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["user", "kind", "created_at"])]

    def __str__(self):
        return f"{self.created_at:%Y-%m-%d %H:%M} {self.kind} {self.outcome}"
