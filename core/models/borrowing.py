"""Requests, approvals and borrowings, and the permanent IDs they carry (R00001, A00001, B00001, RT00001)."""
from datetime import timedelta

from django.conf import settings
from django.db import models, transaction
from django.utils import timezone

from .accounts import User
from .inventory import Item


class Counter(models.Model):
    name = models.CharField(max_length=10, primary_key=True)
    value = models.PositiveIntegerField(default=0)

    def __str__(self):
        return f"{self.name}: {self.value}"


def next_public_id(prefix):
    """Atomically hand out the next ID for a prefix. IDs are generated only here."""
    with transaction.atomic():
        Counter.objects.get_or_create(name=prefix)
        counter = Counter.objects.select_for_update().get(name=prefix)
        counter.value += 1
        counter.save(update_fields=["value"])
        return f"{prefix}{counter.value:05d}"


class RequestStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    APPROVED = "approved", "Approved / Reserved"
    REJECTED = "rejected", "Rejected"
    CANCELED = "canceled", "Canceled"
    FULFILLED = "fulfilled", "Picked up"


class Reason(models.TextChoices):
    CLASS = "class_activity", "Class Activity"
    PROJECT = "school_project", "School Project"
    ORG = "org_event", "Organization Event"
    FACULTY = "faculty_staff", "Faculty/Staff Activity"
    OTHER = "other", "Other"


class BorrowRequest(models.Model):
    request_id = models.CharField(max_length=10, unique=True, editable=False)    # R00001
    approval_id = models.CharField(max_length=10, unique=True, null=True, blank=True, editable=False)  # A00001
    user = models.ForeignKey(User, on_delete=models.PROTECT, related_name="requests")
    item = models.ForeignKey(Item, on_delete=models.PROTECT, related_name="requests")
    quantity = models.PositiveIntegerField()
    borrow_at = models.DateTimeField()
    return_at = models.DateTimeField()
    reason = models.CharField(max_length=20, choices=Reason.choices)
    reason_other = models.CharField(max_length=200, blank=True)
    details = models.TextField(blank=True)

    status = models.CharField(max_length=10, choices=RequestStatus.choices, default=RequestStatus.PENDING)
    rejection_reason = models.CharField(max_length=300, blank=True)
    approved_at = models.DateTimeField(null=True, blank=True)
    canceled_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["user", "status"])]

    def __str__(self):
        return f"{self.request_id} - {self.item.name} x{self.quantity}"

    @property
    def purpose(self):
        if self.reason == Reason.OTHER:
            text = self.reason_other
        else:
            text = self.get_reason_display()
        return f"{text}: {self.details}" if self.details else text


class BorrowingStatus(models.TextChoices):
    ACTIVE = "active", "Active"
    RETURNED = "returned", "Returned"


class Borrowing(models.Model):
    """Created only when the admin confirms the physical pickup."""

    borrowing_id = models.CharField(max_length=10, unique=True, editable=False)  # B00001
    return_id = models.CharField(max_length=10, unique=True, null=True, blank=True, editable=False)  # RT00001
    request = models.OneToOneField(BorrowRequest, on_delete=models.PROTECT, related_name="borrowing")
    user = models.ForeignKey(User, on_delete=models.PROTECT, related_name="borrowings")
    item = models.ForeignKey(Item, on_delete=models.PROTECT, related_name="borrowings")
    quantity = models.PositiveIntegerField()
    picked_up_at = models.DateTimeField()
    due_at = models.DateTimeField()
    returned_at = models.DateTimeField(null=True, blank=True)   # physical hand-back of the latest units
    confirmed_at = models.DateTimeField(null=True, blank=True)  # when an admin last confirmed a return (empty before 0010)
    returned_qty = models.PositiveIntegerField(default=0)       # units back so far; active until all are back
    status = models.CharField(max_length=10, choices=BorrowingStatus.choices, default=BorrowingStatus.ACTIVE)

    class Meta:
        ordering = ["-picked_up_at", "-id"]
        indexes = [models.Index(fields=["user", "status"])]

    def __str__(self):
        return f"{self.borrowing_id} - {self.item.name} x{self.quantity}"

    @property
    def is_overdue(self):
        return self.status == BorrowingStatus.ACTIVE and self.due_at < timezone.now()

    @property
    def units_out(self):
        return self.quantity - self.returned_qty

    @property
    def is_penalized(self):
        """Late mark: handed back (or still out) more than OVERDUE_PENALTY_MINUTES after the due time.
        Worked out from the times, never stored, so it can't be applied twice."""
        limit = self.due_at + timedelta(minutes=settings.OVERDUE_PENALTY_MINUTES)
        if self.status == BorrowingStatus.ACTIVE:
            return timezone.now() > limit
        # Before 0010 returned_at was the confirmation time, so old returns can't be judged fairly.
        return self.confirmed_at is not None and self.returned_at > limit
