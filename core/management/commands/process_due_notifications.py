"""
Run every 5 minutes (cron / Task Scheduler), so the 30-minute warning and the 1-hour notice go out on time:

    python manage.py process_due_notifications

Creates "due soon" notifications, the overdue warning (OVERDUE_WARNING_MINUTES late) and the
borrowing-block notice (OVERDUE_PENALTY_MINUTES late), each once per borrowing, expires pending requests
whose borrow time has passed and cancels reservations not picked up PICKUP_GRACE_HOURS
after it (so reserved units go back into stock), retries email/SMS deliveries that failed or were never sent, and removes sign-ups that were never finished.
"""
from datetime import timedelta
from urllib.error import HTTPError
from urllib.request import urlopen

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db.models import Q
from django.utils import timezone

from core.models import Borrowing, BorrowingStatus, Delivery, DeliveryStatus, NotificationType
from core.logic.notifications import STUCK_AFTER, create_notification, deliver_one
from core.logic.registration import purge_expired_drafts
from core.logic.borrowing import expire_stale_requests


def site_is_up():
    try:
        urlopen(settings.SITE_URL, timeout=3)
    except HTTPError as exc:
        # ngrok answers "endpoint offline" itself when nothing runs behind the tunnel.
        return "ngrok-error-code" not in exc.headers
    except OSError:
        return False
    return True


class Command(BaseCommand):
    help = "Create due-soon / overdue notifications and retry failed deliveries."

    def handle(self, *args, **options):
        # Only act while the site answers, so a stopped server never sends real email/SMS.
        # NOTIFY_IN_BACKGROUND is False under `manage.py test`, which skips the check.
        if settings.NOTIFY_IN_BACKGROUND and not site_is_up():
            self.stdout.write("Server is not running; nothing sent.")
            return
        # No page waits here, and a background send would be cut off when this process exits.
        settings.NOTIFY_IN_BACKGROUND = False
        now = timezone.now()
        soon = now + timedelta(hours=settings.DUE_SOON_HOURS)
        created = 0

        declined, released = expire_stale_requests(now)
        if declined or released:
            self.stdout.write(
                f"{declined} unreviewed request(s) closed, {released} unclaimed reservation(s) released."
            )

        warn_after = timedelta(minutes=settings.OVERDUE_WARNING_MINUTES)
        penalty_after = timedelta(minutes=settings.OVERDUE_PENALTY_MINUTES)
        active = Borrowing.objects.filter(status=BorrowingStatus.ACTIVE).select_related("user", "item")
        for b in active:
            if b.due_at + warn_after <= now:
                # Warning only; the block itself is checked live (overdue_loan), not set here.
                note = create_notification(
                    b.user, NotificationType.OVERDUE,
                    f"{b.item.name} is overdue. Please return it within 30 minutes to avoid a borrowing block.",
                    borrowing=b, dedupe_key=f"overdue:{b.pk}",
                )
                if b.due_at + penalty_after <= now:
                    penalty = create_notification(
                        b.user, NotificationType.OVERDUE,
                        f"{b.item.name} is now 1 hour overdue. You can't request new items until it is returned and confirmed.",
                        borrowing=b, dedupe_key=f"penalty:{b.pk}",
                    )
                    created += 1 if penalty else 0
            elif b.due_at <= now:
                continue  # grace period: nothing until the warning time
            elif b.due_at <= soon:
                due_text = timezone.localtime(b.due_at).strftime("%B %d, %Y at %I:%M %p")
                note = create_notification(
                    b.user, NotificationType.DUE_SOON,
                    f"Reminder: {b.item.name} is due for return on {due_text}.",
                    borrowing=b, dedupe_key=f"due_soon:{b.pk}",
                )
            else:
                continue
            created += 1 if note else 0

        retried = 0
        unsent = Q(status=DeliveryStatus.FAILED) | Q(status=DeliveryStatus.PENDING, notification__created_at__lt=now - STUCK_AFTER)
        # A day-old "approved" or "returned" message is out of date: skip it instead of sending it late,
        # except an overdue reminder while the item is still out: it is created only once per borrowing.
        stale = Delivery.objects.filter(unsent, notification__created_at__lt=now - timedelta(days=1)).exclude(
            notification__type=NotificationType.OVERDUE, notification__borrowing__status=BorrowingStatus.ACTIVE)
        stale.update(status=DeliveryStatus.SKIPPED, error="Too old to send.")
        # Pending this long means the background send was lost (server restart). One that is
        # being sent right now is skipped by deliver_one, so nothing goes out twice.
        retry = Delivery.objects.filter(unsent, attempts__lt=3).select_related("notification__user")
        for delivery in retry:
            if deliver_one(delivery.notification, delivery.channel):
                retried += 1

        self.stdout.write(self.style.SUCCESS(f"{created} reminder(s) created, {retried} delivery retry(ies)."))

        # Sign-ups that were started but never finished, with the ID photos uploaded for them.
        purged = purge_expired_drafts()
        if purged:
            self.stdout.write(f"{purged} unfinished sign-up(s) removed.")
