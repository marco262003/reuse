"""Create notifications and deliver them through web, email and SMS."""
import logging
import queue
import threading
from datetime import timedelta

from django.conf import settings
from django.core.mail import send_mail
from django.db import IntegrityError, connection, transaction
from django.db.models import F
from django.utils import timezone

from ..models import Delivery, DeliveryChannel, DeliveryStatus, Notification
from ..integrations.sms_textbee import SMSNotConfigured, send_sms

log = logging.getLogger(__name__)

ALL_CHANNELS = ("web", "email", "sms")
# A send takes seconds (EmailJS waits up to 15 s). A delivery still pending after this was lost,
# for example when the server restarted, and process_due_notifications sends it.
STUCK_AFTER = timedelta(minutes=5)


def create_notification(user, ntype, message, *, request=None, borrowing=None, item=None,
                        dedupe_key=None, channels=ALL_CHANNELS):
    """
    Save the web notification and a pending row per email/SMS channel, then send those
    on a background thread after the transaction commits, so the admin's page does not wait.
    Returns None when dedupe_key shows this notification already exists.
    """
    if dedupe_key and Notification.objects.filter(user=user, dedupe_key=dedupe_key).exists():
        return None
    try:
        with transaction.atomic():
            note = Notification.objects.create(
                user=user, type=ntype, message=message, request=request,
                borrowing=borrowing, item=item, dedupe_key=dedupe_key,
            )
            Delivery.objects.create(
                notification=note, channel=DeliveryChannel.WEB,
                status=DeliveryStatus.SENT, attempts=1, attempted_at=timezone.now(),
            )
            external = tuple(c for c in channels if c != "web")
            Delivery.objects.bulk_create([Delivery(notification=note, channel=c) for c in external])
    except IntegrityError:  # another worker created the same reminder first
        return None

    if external:
        transaction.on_commit(lambda: _send_later(note.pk, external))
    return note


_outbox = queue.SimpleQueue()
_sender = None
_sender_lock = threading.Lock()


def _send_later(notification_id, channels):
    """One sender thread for the whole process: sends go out one by one, on one database connection."""
    global _sender
    if not settings.NOTIFY_IN_BACKGROUND:
        return deliver_external(notification_id, channels)
    _outbox.put((notification_id, channels))
    with _sender_lock:
        if _sender is None or not _sender.is_alive():
            _sender = threading.Thread(target=_send_forever, name="notification-sender", daemon=True)
            _sender.start()


def _send_forever():
    while True:
        job = _outbox.get()
        try:
            deliver_external(*job)
        except Exception:  # noqa: BLE001 - the row stays pending and the scheduled command retries it
            log.exception("Background send of notification %s failed", job[0])
        finally:
            connection.close()  # the queue can sit idle for hours; don't hold a connection meanwhile


def deliver_external(notification_id, channels):
    try:
        note = Notification.objects.select_related("user").get(pk=notification_id)
    except Notification.DoesNotExist:
        return
    for channel in channels:
        deliver_one(note, channel)


def deliver_one(note, channel):
    """
    Send one notification on one channel. A failure never touches the saved web notification.
    Returns None when the delivery was already sent or another sender is sending it right now.
    """
    delivery, _ = Delivery.objects.get_or_create(notification=note, channel=channel)
    now = timezone.now()
    # Claim the row in one UPDATE: of the background thread and the scheduled command,
    # only the first one marks it "pending, attempted now", and the other one skips it.
    claimed = (
        Delivery.objects.filter(pk=delivery.pk)
        .exclude(status=DeliveryStatus.SENT)
        .exclude(status=DeliveryStatus.PENDING, attempted_at__gt=now - STUCK_AFTER)
        .update(status=DeliveryStatus.PENDING, attempts=F("attempts") + 1, attempted_at=now)
    )
    if not claimed:
        return None
    delivery.refresh_from_db()
    user = note.user

    if channel == DeliveryChannel.EMAIL and not (user.notify_email and user.email):
        return _finish(delivery, DeliveryStatus.SKIPPED, "Email notifications are off for this user.")
    if channel == DeliveryChannel.SMS and not (user.notify_sms and user.mobile):
        return _finish(delivery, DeliveryStatus.SKIPPED, "SMS notifications are off or no mobile number.")

    try:
        if channel == DeliveryChannel.EMAIL:
            send_mail("REUSE notification", note.message, settings.DEFAULT_FROM_EMAIL, [user.email])
        else:
            send_sms(user.mobile, f"REUSE: {note.message}")
        return _finish(delivery, DeliveryStatus.SENT)
    except SMSNotConfigured:
        return _finish(delivery, DeliveryStatus.SKIPPED, "SMS provider is not configured.")
    except Exception as exc:  # noqa: BLE001 - recorded, can be retried by the scheduled command
        log.exception("Could not deliver notification %s via %s", note.pk, channel)
        return _finish(delivery, DeliveryStatus.FAILED, str(exc)[:300])


def _finish(delivery, status, error=""):
    delivery.status = status
    delivery.error = error
    delivery.save(update_fields=["status", "error"])  # attempts and attempted_at were set by the claim
    return delivery
