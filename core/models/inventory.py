"""Inventory: one stock of items, shared by the user side and the admin side."""
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import F, Q
from django.utils import timezone

from .accounts import User


class Category(models.TextChoices):
    BOOKS = "books", "Books and Learning Materials"
    SUPPLIES = "supplies", "School and Office Supplies"
    SPORTS = "sports", "Sports Equipment"
    AV = "av", "Audio-Visual and Electronic Equipment"
    TOOLS = "tools", "Tools and Event Materials"


class Condition(models.TextChoices):
    NEW = "new", "New"
    GOOD = "good", "Good"
    FAIR = "fair", "Fair"
    POOR = "poor", "Poor"


class ItemQuerySet(models.QuerySet):
    def with_available(self):
        return self.annotate(avail=F("total_qty") - F("reserved_qty") - F("borrowed_qty") - F("repair_qty"))

    def available(self):
        return self.filter(is_active=True).with_available().filter(avail__gt=0)


class Item(models.Model):
    name = models.CharField(max_length=150)
    description = models.TextField(blank=True)
    category = models.CharField(max_length=12, choices=Category.choices)
    condition = models.CharField(max_length=8, choices=Condition.choices, default=Condition.GOOD)
    image_url = models.URLField(blank=True)  # Optional externally hosted image
    image = models.ImageField(upload_to="items/", blank=True, null=True)
    pickup_return_area = models.CharField(max_length=150, default="CICS Designated Pickup/Return Area")

    # One inventory, shared by the user side and the admin side.
    total_qty = models.PositiveIntegerField(default=1)
    reserved_qty = models.PositiveIntegerField(default=0)    # approved, not yet picked up
    borrowed_qty = models.PositiveIntegerField(default=0)    # picked up, not yet returned
    repair_qty = models.PositiveIntegerField(default=0)      # under repair

    times_borrowed = models.PositiveIntegerField(default=0)
    date_added = models.DateTimeField(default=timezone.now)
    is_active = models.BooleanField(default=True)

    objects = ItemQuerySet.as_manager()

    class Meta:
        ordering = ["name"]
        constraints = [
            models.CheckConstraint(
                condition=Q(total_qty__gte=F("reserved_qty") + F("borrowed_qty") + F("repair_qty")),
                name="item_units_never_exceed_total",
            )
        ]

    def __str__(self):
        return self.name

    def clean(self):
        if self.reserved_qty + self.borrowed_qty + self.repair_qty > self.total_qty:
            raise ValidationError("Reserved + borrowed + under-repair units cannot exceed the total quantity.")

    @property
    def available_qty(self):
        return max(0, self.total_qty - self.reserved_qty - self.borrowed_qty - self.repair_qty)

    @property
    def unavailable_reason(self):
        if self.available_qty > 0:
            return ""
        if self.borrowed_qty:
            return "Currently Borrowed"
        if self.reserved_qty:
            return "Fully Reserved"
        if self.repair_qty:
            return "Under Repair"
        return "Out of Stock"


class ItemSubscription(models.Model):
    """'Notify When Available'. notified_at stops duplicate notifications."""

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="subscriptions")
    item = models.ForeignKey(Item, on_delete=models.CASCADE, related_name="subscriptions")
    created_at = models.DateTimeField(auto_now_add=True)
    notified_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "item"], name="one_subscription_per_user_item")]
