"""Turn model objects into the dictionaries the frontend expects."""
from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from ..logic.borrowing import free_units
from ..models import BorrowingStatus, NotificationType, RequestStatus


def iso(value):
    return timezone.localtime(value).isoformat() if value else None


def item_brief(item):
    return {
        "id": item.pk,
        "name": item.name,
        "image_url": (item.image.url if item.image else item.image_url),
        "category": item.category,
        "category_label": item.get_category_display(),
    }


def item_dict(item, subscribed=False, pending_request_id=None, next_available_at=None):
    data = item_brief(item)
    now, lendable = timezone.now(), item.total_qty - item.repair_qty
    data.update(
        description=item.description,
        condition=item.condition,
        condition_label=item.get_condition_display(),
        pickup_return_area=item.pickup_return_area,
        # shortcut: two queries per item; fine for a school inventory, annotate if Browse gets slow.
        available_qty=free_units(item, now, now),  # free right now; future reservations don't count
        lendable_qty=lendable,
        total_qty=item.total_qty,
        times_borrowed=item.times_borrowed,
        date_added=iso(item.date_added),
        is_available=lendable > 0,  # bookable for some dates; the form checks the chosen ones
        unavailable_reason=item.unavailable_reason,
        # Soonest a unit is expected back (unavailable items only). A past time means a late return.
        next_available_at=iso(next_available_at),
        subscribed=subscribed,
        pending_request_id=pending_request_id,
    )
    return data


def request_dict(req):
    borrowing = getattr(req, "borrowing", None) if req.status == RequestStatus.FULFILLED else None
    return {
        "id": req.request_id,
        "approval_id": req.approval_id,
        "borrowing_id": borrowing.borrowing_id if borrowing else None,
        "item": item_brief(req.item),
        "quantity": req.quantity,
        "borrow_at": iso(req.borrow_at),
        "return_at": iso(req.return_at),
        "reason": req.reason,
        "reason_label": req.get_reason_display(),
        "reason_other": req.reason_other,
        "details": req.details,
        "purpose": req.purpose,
        "status": req.status,
        "status_label": req.get_status_display(),
        "rejection_reason": req.rejection_reason,
        "created_at": iso(req.created_at),
        "can_edit": req.status == RequestStatus.PENDING,
        "can_cancel": req.status in (RequestStatus.PENDING, RequestStatus.APPROVED),
        "receipt_id": req.request_id,  # the transaction's one receipt
    }


def borrowing_status(borrowing):
    """
    Outstanding items are Overdue, Due Soon (inside DUE_SOON_HOURS, the same window as the
    reminder and the admin pages) or Active. Recalculated on every request.
    """
    if borrowing.status == BorrowingStatus.RETURNED:
        return "returned", "Returned"
    now = timezone.now()
    if borrowing.due_at < now:
        return "overdue", "Overdue"
    if borrowing.due_at <= now + timedelta(hours=settings.DUE_SOON_HOURS):
        return "due_soon", "Due Soon"
    return "active", "Active"


def borrowing_dict(borrowing):
    status, label = borrowing_status(borrowing)
    req = borrowing.request
    return {
        "kind": "borrowing",
        "id": borrowing.borrowing_id,
        "request_id": req.request_id,
        "approval_id": req.approval_id,
        "return_id": borrowing.return_id,
        "item": item_brief(borrowing.item),
        "quantity": borrowing.quantity,
        "returned_qty": borrowing.returned_qty,
        "picked_up_at": iso(borrowing.picked_up_at),
        "due_at": iso(borrowing.due_at),
        "returned_at": iso(borrowing.returned_at),
        "status": status,
        "status_label": label,
        "purpose": req.purpose,
        "pickup_area": borrowing.item.pickup_return_area,
        "return_area": borrowing.item.pickup_return_area,
        "receipt_id": req.request_id,
    }


def canceled_reservation_dict(req):
    """A reservation that was approved and then canceled before pickup (shown in history)."""
    return {
        "kind": "reservation",
        "id": req.request_id,
        "request_id": req.request_id,
        "approval_id": req.approval_id,
        "item": item_brief(req.item),
        "quantity": req.quantity,
        "picked_up_at": None,
        "due_at": iso(req.return_at),
        "returned_at": None,
        "canceled_at": iso(req.canceled_at),
        "status": "canceled",
        "status_label": "Canceled",
        "purpose": req.purpose,
        "pickup_area": req.item.pickup_return_area,
        "return_area": req.item.pickup_return_area,
        "receipt_id": req.request_id,
    }


def notification_dict(note):
    link = None
    if note.type in (NotificationType.REQUEST_APPROVED, NotificationType.REQUEST_REJECTED,
                     NotificationType.RESERVATION_CANCELED) and note.request_id:
        link = f"/requests/?open={note.request.request_id}"
    elif note.type in (NotificationType.DUE_SOON, NotificationType.OVERDUE) and note.borrowing_id:
        link = f"/borrowed/?open={note.borrowing.borrowing_id}"
    elif note.type == NotificationType.RETURN_CONFIRMED and note.borrowing_id:
        link = f"/borrowed/?tab=history&open={note.borrowing.borrowing_id}"
    elif note.type == NotificationType.ITEM_AVAILABLE and note.item_id:
        link = f"/browse/?item={note.item_id}"
    elif note.type == NotificationType.SIGN_IN_ALERT:
        link = "/profile/"
    return {
        "id": note.pk,
        "type": note.type,
        "message": note.message,
        "is_read": note.is_read,
        "created_at": iso(note.created_at),
        "link": link,
    }


def user_dict(user):
    return {
        "id": user.pk,
        "full_name": user.full_name,
        "short_name": user.short_name,
        "email": user.email,
        "mobile": user.mobile or "",
        "user_type": user.user_type,
        "user_type_label": user.get_user_type_display(),
        "profile_image_url": user.profile_image.url if user.profile_image else "",
        "face_login": bool(user.face_template),
    }
