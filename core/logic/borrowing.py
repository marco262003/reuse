"""
All inventory and transaction rules live here, so the user pages and the admin
site go through exactly the same code. Views stay thin; the database stays consistent.
"""
import logging
from datetime import date, datetime, timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import F
from django.utils import timezone

from ..models import (
    AuditLog, Borrowing, BorrowingStatus, BorrowRequest, Condition, Item, ItemSubscription,
    NotificationType, Reason, RequestStatus, next_public_id,
)
from .notifications import create_notification

log = logging.getLogger(__name__)

REQUIRED = "Please fill out this field."


class ServiceError(Exception):
    def __init__(self, message, status=400, errors=None, code=None):
        super().__init__(message)
        self.message = message
        self.status = status
        self.errors = errors or {}
        self.code = code


def audit(actor, action, target, details=None):
    public_id = (
        getattr(target, "request_id", None)
        or getattr(target, "borrowing_id", None)
        or getattr(target, "email", None)
        or str(target.pk)
    )
    AuditLog.objects.create(
        actor=actor if getattr(actor, "pk", None) else None,
        action=action,
        target_type=target.__class__.__name__,
        target_id=str(public_id),
        details=details or {},
    )


# ---------------------------------------------------------------------------
# Availability notifications
# ---------------------------------------------------------------------------
def item_stock_changed(item, was_available_qty):
    """Call after any change to an item's quantities. An archived item is never announced as available."""
    if item.is_active and was_available_qty == 0 and item.available_qty > 0:
        notify_subscribers(item)


def notify_subscribers(item):
    """Notify each subscriber exactly once. The UPDATE 'claims' the subscription atomically."""
    now = timezone.now()
    for sub in ItemSubscription.objects.filter(item=item, notified_at__isnull=True).select_related("user"):
        claimed = ItemSubscription.objects.filter(pk=sub.pk, notified_at__isnull=True).update(notified_at=now)
        if claimed:
            create_notification(
                sub.user, NotificationType.ITEM_AVAILABLE, f"{item.name} is now available!", item=item,
            )


# ---------------------------------------------------------------------------
# Request form validation
# ---------------------------------------------------------------------------
def _parse_moment(data, prefix, errors):
    day, clock = data.get(f"{prefix}_date"), data.get(f"{prefix}_time")
    if not day:
        errors[f"{prefix}_date"] = REQUIRED
    if not clock:
        errors[f"{prefix}_time"] = REQUIRED
    if not day or not clock:
        return None
    try:
        naive = datetime.combine(date.fromisoformat(str(day)), datetime.strptime(str(clock)[:5], "%H:%M").time())
        return timezone.make_aware(naive, timezone.get_current_timezone())
    except ValueError:
        errors[f"{prefix}_date"] = "Enter a valid date and time."
        return None


def validate_request_payload(data):
    errors = {}
    try:
        quantity = int(data.get("quantity"))
        if quantity < 1:
            raise ValueError
    except (TypeError, ValueError):
        quantity = None
        errors["quantity"] = "Enter a quantity of 1 or more."

    borrow_at = _parse_moment(data, "borrow", errors)
    return_at = _parse_moment(data, "return", errors)
    if borrow_at and borrow_at < timezone.now() - timedelta(minutes=5):
        errors["borrow_date"] = "The borrow date and time cannot be in the past."
    opens, closes = settings.OFFICE_OPENS, settings.OFFICE_CLOSES
    clock = lambda t: f"{t:%I:%M %p}".lstrip("0")
    if borrow_at and not opens <= timezone.localtime(borrow_at).time() < closes:
        errors["borrow_date"] = f"Items can be picked up from {clock(opens)} until before {clock(closes)}."
    if return_at and not opens <= timezone.localtime(return_at).time() <= closes:
        errors["return_date"] = f"Items can be returned from {clock(opens)} to {clock(closes)}."
    elif borrow_at and return_at and return_at - borrow_at < timedelta(hours=settings.MIN_BORROW_HOURS):
        errors["return_date"] = f"The item must be borrowed for at least {settings.MIN_BORROW_HOURS} hours."
    elif borrow_at and return_at and too_long(borrow_at, return_at):
        errors["return_date"] = f"Items can be borrowed for at most {settings.MAX_BORROW_DAYS} days."

    reason = data.get("reason")
    reason_other = (data.get("reason_other") or "").strip()[:200]
    if reason not in {value for value, _ in Reason.choices}:
        errors["reason"] = "Select a reason for borrowing."
    elif reason == Reason.OTHER and len(reason_other) < 3:
        errors["reason_other"] = "Tell us the specific reason."

    if errors:
        raise ServiceError("Please fix the highlighted fields.", errors=errors)
    return {
        "quantity": quantity,
        "borrow_at": borrow_at,
        "return_at": return_at,
        "reason": reason,
        "reason_other": reason_other if reason == Reason.OTHER else "",
        "details": (data.get("details") or "").strip()[:500],
    }


def _lock_item(item_id):
    try:
        return Item.objects.select_for_update().get(pk=int(item_id), is_active=True)
    except (TypeError, ValueError, Item.DoesNotExist):
        raise ServiceError("This item could not be found.", status=404)


def when(dt):
    return f"{timezone.localtime(dt):%b %d, %Y %I:%M %p}"


def committed_units(item_id, start, end, now=None):
    """The most units of one item promised at any one moment from start to end: approved
    reservations plus loans still out. A loan that is already overdue counts for the whole period."""
    now = now or timezone.now()
    changes = []
    for s, e, q in BorrowRequest.objects.filter(
        item_id=item_id, status=RequestStatus.APPROVED, borrow_at__lt=end, return_at__gt=start,
    ).values_list("borrow_at", "return_at", "quantity"):
        changes += [(max(s, start), q), (e, -q)]
    loans = Borrowing.objects.filter(item_id=item_id, status=BorrowingStatus.ACTIVE)
    for due, q in loans.annotate(out=F("quantity") - F("returned_qty")).values_list("due_at", "out"):
        if due < now:
            changes.append((start, q))
        elif due > start:
            changes += [(start, q), (due, -q)]
    peak = out = 0
    for _, q in sorted(changes):  # at the same moment a return (-q) is counted before a pickup (+q)
        out += q
        peak = max(peak, out)
    return peak


def free_units(item, start, end):
    return max(0, item.total_qty - item.repair_qty - committed_units(item.pk, start, end))


def _require_quantity(item, quantity, start, end):
    free = free_units(item, start, end)
    if quantity > free:
        raise ServiceError(
            f"{f'Only {free} unit(s)' if free else 'No units'} of {item.name} are free from {when(start)} to {when(end)}.",
            status=409, errors={"quantity": f"Only {free} available for those dates."},
        )


def overdue_loan(user):
    """The oldest loan more than OVERDUE_PENALTY_MINUTES late: it blocks new requests until fully returned."""
    cutoff = timezone.now() - timedelta(minutes=settings.OVERDUE_PENALTY_MINUTES)
    return (Borrowing.objects.filter(user=user, status=BorrowingStatus.ACTIVE, due_at__lt=cutoff)
            .select_related("item").order_by("due_at").first())


def too_long(start, end):
    return bool(settings.MAX_BORROW_DAYS) and end - start > timedelta(days=settings.MAX_BORROW_DAYS)


# ---------------------------------------------------------------------------
# User actions
# ---------------------------------------------------------------------------
def create_request(user, data):
    payload = validate_request_payload(data)
    late = overdue_loan(user)
    if late:
        raise ServiceError(
            f"You have an overdue item: {late.item.name} ({late.borrowing_id}) was due {when(late.due_at)}. "
            "Please return it before requesting another item.", status=409, code="overdue",
        )
    with transaction.atomic():
        item = _lock_item(data.get("item_id"))      # lock the row, then re-check availability
        _require_quantity(item, payload["quantity"], payload["borrow_at"], payload["return_at"])
        if BorrowRequest.objects.filter(
            user=user, item=item, status=RequestStatus.PENDING, quantity=payload["quantity"],
            borrow_at=payload["borrow_at"], return_at=payload["return_at"],
        ).exists():
            raise ServiceError("You already submitted this exact request.", status=409)
        req = BorrowRequest.objects.create(request_id=next_public_id("R"), user=user, item=item, **payload)
        audit(user, "request_created", req, {"quantity": req.quantity})
    return req


def edit_request(user, request_id, data):
    payload = validate_request_payload(data)
    with transaction.atomic():
        req = BorrowRequest.objects.select_for_update().filter(request_id=request_id, user=user).first()
        if not req:
            raise ServiceError("Request not found.", status=404)
        if req.status != RequestStatus.PENDING:
            raise ServiceError(
                "Only pending requests can be edited. Cancel the reservation first, then submit a new request.",
                status=409,
            )
        item = _lock_item(req.item_id)
        _require_quantity(item, payload["quantity"], payload["borrow_at"], payload["return_at"])
        for field, value in payload.items():
            setattr(req, field, value)
        req.save()
        audit(user, "request_edited", req, {"quantity": req.quantity})
    return req


def cancel_request(user, request_id):
    with transaction.atomic():
        req = BorrowRequest.objects.select_for_update().filter(request_id=request_id, user=user).first()
        if not req:
            raise ServiceError("Request not found.", status=404)
        if req.status == RequestStatus.PENDING:
            req.status = RequestStatus.CANCELED
            req.canceled_at = timezone.now()
            req.save()
            audit(user, "request_canceled", req)
        elif req.status == RequestStatus.APPROVED:
            _release_reservation(req, actor=user)
        else:
            raise ServiceError("This request can no longer be canceled.", status=409)
    return req


def _release_reservation(req, actor, message=None, action="reservation_canceled"):
    item = Item.objects.select_for_update().get(pk=req.item_id)
    was_available = item.available_qty
    item.reserved_qty = max(0, item.reserved_qty - req.quantity)
    item.save(update_fields=["reserved_qty"])
    req.status = RequestStatus.CANCELED
    req.canceled_at = timezone.now()
    req.save()
    audit(actor, action, req, {"released": req.quantity})
    create_notification(
        req.user, NotificationType.RESERVATION_CANCELED,
        message or f"Your reservation for {item.name} has been canceled.", request=req,
    )
    item_stock_changed(item, was_available)


# ---------------------------------------------------------------------------
# Admin actions (used by the Django admin site; the separate admin app can call them too)
# ---------------------------------------------------------------------------
OWN_TRANSACTION = "You can't {action} your own request. Another administrator has to do it."


def _require_active(req, item, then=""):
    """Archived items and deactivated accounts are never lent out."""
    if not item.is_active:
        raise ServiceError(f"{item.name} is archived, so it can't be lent. {then}".strip(), status=409)
    if not req.user.is_active:
        raise ServiceError(f"{req.user.full_name}'s account is deactivated. {then}".strip(), status=409)


def _refuse_own(owner_id, actor, action):
    """An administrator who also borrows never decides on, hands over or checks in their own items."""
    if getattr(actor, "pk", None) is not None and actor.pk == owner_id:
        raise ServiceError(OWN_TRANSACTION.format(action=action), status=403, code="own_transaction")


def approve_request(request_pk, actor):
    with transaction.atomic():
        req = BorrowRequest.objects.select_for_update().get(pk=request_pk)
        _refuse_own(req.user_id, actor, "approve")
        if req.status != RequestStatus.PENDING:
            raise ServiceError(f"{req.request_id} is not pending.", status=409)
        if req.borrow_at < timezone.now():
            raise ServiceError(
                f"{req.request_id} has expired: its borrow time ({when(req.borrow_at)}) has passed. "
                "Ask the borrower for a new request.", status=409,
            )
        if too_long(req.borrow_at, req.return_at):
            raise ServiceError(
                f"Can't approve {req.request_id}: it is longer than the {settings.MAX_BORROW_DAYS}-day borrowing limit.",
                status=409,
            )
        late = overdue_loan(req.user)
        if late:
            raise ServiceError(
                f"Can't approve {req.request_id}: {req.user.full_name} has an overdue item, {late.item.name} "
                f"({late.borrowing_id}), due {when(late.due_at)}.", status=409,
            )
        # The item row stays locked until commit, so a second approval for the same item waits and then counts this one.
        item = Item.objects.select_for_update().get(pk=req.item_id)
        _require_active(req, item)
        lendable = item.total_qty - item.repair_qty
        committed = committed_units(item.pk, req.borrow_at, req.return_at)
        if req.quantity > lendable - committed:
            raise ServiceError(
                f"Can't approve {req.request_id}: {item.name} has {lendable} lendable unit(s), and {committed} are "
                f"already reserved or out on loan between {when(req.borrow_at)} and {when(req.return_at)}. "
                f"Only {max(0, lendable - committed)} free, {req.quantity} requested.", status=409,
            )
        item.reserved_qty += req.quantity
        item.save(update_fields=["reserved_qty"])
        req.status = RequestStatus.APPROVED
        req.approval_id = next_public_id("A")
        req.approved_at = timezone.now()
        req.save()
        audit(actor, "request_approved", req, {"approval_id": req.approval_id})
        create_notification(
            req.user, NotificationType.REQUEST_APPROVED,
            f"Your request for {item.name} has been approved. The item is reserved for you.", request=req,
        )
    return req


def reject_request(request_pk, actor, reason):
    reason = (reason or "").strip()[:300]  # the same text in the record, the audit log and the message
    if not reason:
        raise ServiceError("A rejection reason is required.")
    with transaction.atomic():
        req = BorrowRequest.objects.select_for_update().get(pk=request_pk)
        _refuse_own(req.user_id, actor, "reject")
        if req.status != RequestStatus.PENDING:
            raise ServiceError(f"{req.request_id} is not pending.", status=409)
        req.status = RequestStatus.REJECTED
        req.rejection_reason = reason
        req.save()
        audit(actor, "request_rejected", req, {"reason": reason})
        create_notification(
            req.user, NotificationType.REQUEST_REJECTED,
            f"Your request for {req.item.name} has been declined. Reason: {reason}.", request=req,
        )
    return req


def cancel_reservation_as_admin(request_pk, actor):
    with transaction.atomic():
        req = BorrowRequest.objects.select_for_update().get(pk=request_pk)
        if req.status != RequestStatus.APPROVED:
            raise ServiceError(f"{req.request_id} has no active reservation.", status=409)
        _release_reservation(req, actor=actor)
    return req


NO_LONGER_OFFERED = "This item is no longer offered"


def archive_item(item_pk, actor):
    """
    Archive an item and close its open requests: pending ones are declined, reservations canceled,
    and each borrower is told. Units already out on loan are untouched. Returns (declined, canceled).
    """
    with transaction.atomic():
        # Requests before the item: the order approve, pickup and cancel lock in, so they can't deadlock with this.
        # shortcut: a request sent in the same instant can slip past and stay pending until it expires; it can't be approved.
        open_requests = list(BorrowRequest.objects.select_for_update().filter(
            item_id=item_pk, status__in=[RequestStatus.PENDING, RequestStatus.APPROVED]))
        item = Item.objects.select_for_update().get(pk=item_pk)
        if not item.is_active:
            return 0, 0  # already archived, e.g. a double click
        item.is_active = False
        item.save(update_fields=["is_active"])  # first, so releasing reservations never announces the item as available
        declined = canceled = 0
        for req in open_requests:
            if req.status == RequestStatus.PENDING:
                req.status, req.rejection_reason = RequestStatus.REJECTED, NO_LONGER_OFFERED
                req.save()
                audit(actor, "request_declined_item_archived", req)
                create_notification(
                    req.user, NotificationType.REQUEST_REJECTED,
                    f"Your request for {item.name} has been declined. Reason: {NO_LONGER_OFFERED}.", request=req,
                )
                declined += 1
                continue
            _release_reservation(
                req, actor, action="reservation_canceled_item_archived",
                message=f"Your reservation for {item.name} has been canceled because the item is no longer offered.",
            )
            canceled += 1
        audit(actor, "item_archived", item)
    return declined, canceled


def confirm_pickup(request_pk, actor):
    """The borrowing (and its B-ID) exists only after the item is physically handed over."""
    with transaction.atomic():
        req = BorrowRequest.objects.select_for_update().get(pk=request_pk)
        _refuse_own(req.user_id, actor, "confirm the pickup for")
        if req.status != RequestStatus.APPROVED:
            raise ServiceError(f"{req.request_id} is not an approved reservation.", status=409)
        item = Item.objects.select_for_update().get(pk=req.item_id)
        _require_active(req, item, then="Cancel the reservation instead.")
        on_shelf = item.total_qty - item.repair_qty - item.borrowed_qty
        if req.quantity > on_shelf:
            raise ServiceError(
                f"Only {on_shelf} unit(s) of {item.name} are on the shelf right now; the rest are still out on loan "
                "or under repair. Hand this over after they come back.", status=409,
            )
        item.reserved_qty = max(0, item.reserved_qty - req.quantity)
        item.borrowed_qty += req.quantity
        item.times_borrowed += 1
        item.save(update_fields=["reserved_qty", "borrowed_qty", "times_borrowed"])
        req.status = RequestStatus.FULFILLED
        req.save()
        borrowing = Borrowing.objects.create(
            borrowing_id=next_public_id("B"), request=req, user=req.user, item=item,
            quantity=req.quantity, picked_up_at=timezone.now(), due_at=req.return_at,
        )
        audit(actor, "pickup_confirmed", borrowing, {"request": req.request_id})
    return borrowing


def confirm_return(borrowing_pk, actor, condition=None, repair_qty=0, quantity=None, returned_at=None, expected_out=None):
    """Confirm some or all of the units still out (all by default), handed back at `returned_at`
    (now by default). Restores stock, sending units to repair when asked, and tells the user.
    The borrowing closes, with its return ID, when the last unit is back."""
    if condition and condition not in Condition.values:
        raise ServiceError("Select a valid condition for the returned item.")
    now = timezone.now()
    with transaction.atomic():
        borrowing = Borrowing.objects.select_for_update().get(pk=borrowing_pk)
        _refuse_own(borrowing.user_id, actor, "confirm the return of")
        if borrowing.status != BorrowingStatus.ACTIVE:
            raise ServiceError(f"{borrowing.borrowing_id} was already returned.", status=409)
        # The form says how many units it saw out; a double click or a second admin then finds a different number.
        if expected_out is not None and int(expected_out) != borrowing.units_out:
            raise ServiceError(f"{borrowing.borrowing_id} was already updated: {borrowing.units_out} unit(s) still out. "
                               "Check and confirm again.", status=409)
        quantity = borrowing.units_out if quantity is None else int(quantity)
        if not 1 <= quantity <= borrowing.units_out:
            raise ServiceError(f"Enter between 1 and {borrowing.units_out} units.")
        returned_at = returned_at or now
        if returned_at > now:
            raise ServiceError("The hand-back time can't be in the future.")
        if returned_at < borrowing.picked_up_at:
            raise ServiceError("The hand-back time can't be before the pickup.")
        item = Item.objects.select_for_update().get(pk=borrowing.item_id)
        was_available = item.available_qty
        item.borrowed_qty = max(0, item.borrowed_qty - quantity)
        repair_qty = max(0, min(int(repair_qty or 0), quantity))
        item.repair_qty += repair_qty
        # One return says nothing about the other units, so the item's overall condition is set by staff by hand.
        item.save(update_fields=["borrowed_qty", "repair_qty"])
        borrowing.returned_qty += quantity
        borrowing.returned_at = max(borrowing.returned_at or returned_at, returned_at)
        borrowing.confirmed_at = now
        if not borrowing.units_out:
            borrowing.status = BorrowingStatus.RETURNED
            borrowing.return_id = next_public_id("RT")
        borrowing.save()
        audit(actor, "return_confirmed", borrowing,
              {"return_id": borrowing.return_id, "to_repair": repair_qty, "condition": condition,
               "quantity": quantity, "handed_back": returned_at.isoformat()})
        create_notification(
            borrowing.user, NotificationType.RETURN_CONFIRMED,
            f"Your return of {item.name} has been confirmed." if not borrowing.units_out else
            f"Your return of {quantity} × {item.name} has been confirmed. {borrowing.units_out} still out.",
            borrowing=borrowing,
        )
        item_stock_changed(item, was_available)
    return borrowing


# ---------------------------------------------------------------------------
# Housekeeping (process_due_notifications, account deactivation)
# ---------------------------------------------------------------------------
def close_open_requests(user, actor):
    """
    When an account is deactivated: cancel its pending requests and release its reservations,
    so no stock stays locked for someone who can no longer borrow. Items already picked up
    are not touched; they still have to come back.
    """
    canceled = released = 0
    with transaction.atomic():
        for req in BorrowRequest.objects.select_for_update().filter(user=user, status=RequestStatus.PENDING):
            req.status = RequestStatus.CANCELED
            req.canceled_at = timezone.now()
            req.save()
            audit(actor, "request_canceled_account_deactivated", req)
            canceled += 1
        for req in BorrowRequest.objects.select_for_update().filter(user=user, status=RequestStatus.APPROVED):
            _release_reservation(req, actor, action="reservation_canceled_account_deactivated")
            released += 1
    return canceled, released


def expire_stale_requests(now=None):
    """
    Pending requests expire once their borrow time has passed (nobody reviewed them in time) and are
    declined. Approved ones are canceled PICKUP_GRACE_HOURS after the borrow time (nobody picked them
    up), which returns the reserved units to stock. Returns (declined, released).
    """
    now = now or timezone.now()
    cutoff = now - timedelta(hours=settings.PICKUP_GRACE_HOURS)
    declined = released = 0
    stale_pending = BorrowRequest.objects.filter(status=RequestStatus.PENDING, borrow_at__lt=now)
    for pk in stale_pending.values_list("pk", flat=True):
        with transaction.atomic():
            req = BorrowRequest.objects.select_for_update().select_related("item").get(pk=pk)
            if req.status != RequestStatus.PENDING:
                continue
            req.status = RequestStatus.REJECTED
            req.rejection_reason = "It wasn't reviewed before the borrow time"
            req.save()
            audit(None, "request_expired", req)
            create_notification(
                req.user, NotificationType.REQUEST_REJECTED,
                f"Your request for {req.item.name} was closed because it wasn't reviewed before the borrow time. "
                "You can send a new request.", request=req,
            )
            declined += 1
    stale_approved = BorrowRequest.objects.filter(status=RequestStatus.APPROVED, borrow_at__lt=cutoff)
    for pk in stale_approved.values_list("pk", flat=True):
        with transaction.atomic():
            req = BorrowRequest.objects.select_for_update().select_related("item").get(pk=pk)
            if req.status != RequestStatus.APPROVED:
                continue
            _release_reservation(
                req, None, action="reservation_expired",
                message=f"Your reservation for {req.item.name} was canceled because it wasn't picked up in time.",
            )
            released += 1
    return declined, released
