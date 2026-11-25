"""Notifications, saved in the database and linked to the user and the transaction, and their deliveries."""
from django.db import models
from django.utils import timezone

from .accounts import User
from .borrowing import Borrowing, BorrowRequest
from .inventory import Item


class NotificationType(models.TextChoices):
    ACCOUNT_VERIFIED = "account_verified", "Account verified"
    REQUEST_APPROVED = "request_approved", "Request approved"
    REQUEST_REJECTED = "request_rejected", "Request rejected"
    RESERVATION_CANCELED = "reservation_canceled", "Reservation canceled"
    ITEM_AVAILABLE = "item_available", "Item available"
    DUE_SOON = "due_soon", "Due soon"
    OVERDUE = "overdue", "Overdue"
    RETURN_CONFIRMED = "return_confirmed", "Return confirmed"
    SIGN_IN_ALERT = "sign_in_alert", "Sign-in alert"


class Notification(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="notifications")
    type = models.CharField(max_length=24, choices=NotificationType.choices)
    message = models.TextField()  # a 150-character item name plus a 300-character rejection reason must fit
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(default=timezone.now)

    request = models.ForeignKey(BorrowRequest, null=True, blank=True, on_delete=models.SET_NULL)
    borrowing = models.ForeignKey(Borrowing, null=True, blank=True, on_delete=models.SET_NULL)
    item = models.ForeignKey(Item, null=True, blank=True, on_delete=models.SET_NULL)

    # e.g. "overdue:12" - makes sure the same reminder is never created twice.
    dedupe_key = models.CharField(max_length=80, null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["user", "is_read"])]
        constraints = [models.UniqueConstraint(fields=["user", "dedupe_key"], name="unique_notification_per_dedupe_key")]


class DeliveryChannel(models.TextChoices):
    WEB = "web", "REUSE web"
    EMAIL = "email", "Email"
    SMS = "sms", "SMS"


class DeliveryStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    SENT = "sent", "Sent"
    FAILED = "failed", "Failed"
    SKIPPED = "skipped", "Skipped"


class Delivery(models.Model):
    """One row per notification per channel: tracks what was REALLY delivered."""

    notification = models.ForeignKey(Notification, on_delete=models.CASCADE, related_name="deliveries")
    channel = models.CharField(max_length=5, choices=DeliveryChannel.choices)
    status = models.CharField(max_length=8, choices=DeliveryStatus.choices, default=DeliveryStatus.PENDING)
    attempts = models.PositiveSmallIntegerField(default=0)
    error = models.CharField(max_length=300, blank=True)
    attempted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["notification", "channel"], name="one_delivery_per_channel")]
