"""What needs a staff member's attention: pending requests and overdue returns, worked out from live data."""
from ..models import Borrowing, BorrowingStatus, BorrowRequest, RequestStatus


def _open(now):
    return (BorrowRequest.objects.filter(status=RequestStatus.PENDING),
            Borrowing.objects.filter(status=BorrowingStatus.ACTIVE, due_at__lt=now))


def count_new(user, now):
    """Attention items that arrived since the user last opened the Notifications page (all of them if never)."""
    pending, overdue = _open(now)
    if user.alerts_seen_at:
        pending = pending.filter(created_at__gt=user.alerts_seen_at)
        overdue = overdue.filter(due_at__gt=user.alerts_seen_at)
    return pending.count() + overdue.count()


def rows(user, now, limit=100):
    """Every current attention item, newest first, marked new by the same rule as count_new."""
    pending, overdue = _open(now)
    out = [{"kind": "request", "obj": r, "when": r.created_at}
           for r in pending.select_related("user", "item").order_by("-created_at")[:limit]]
    out += [{"kind": "overdue", "obj": b, "when": b.due_at}
            for b in overdue.select_related("user", "item").order_by("-due_at")[:limit]]
    for row in out:
        row["new"] = user.alerts_seen_at is None or row["when"] > user.alerts_seen_at
    return sorted(out, key=lambda row: row["when"], reverse=True)[:limit]


def mark_seen(user, now):
    user.alerts_seen_at = now
    user.save(update_fields=["alerts_seen_at"])
