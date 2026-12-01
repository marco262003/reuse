"""Custom staff-facing REUSE administration pages."""
import logging
from datetime import datetime, time, timedelta

from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Case, Count, Q, When
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from ..logic import accounts, alerts, analytics, face_login
from ..models import (
    AuditLog, Borrowing, BorrowingStatus, BorrowRequest, Category, Condition, DeliveryStatus, Item, Notification,
    NotificationType, Reason, RequestStatus, User, UserType,
)
from ..logic.borrowing import (
    ServiceError, approve_request, archive_item, audit, cancel_reservation_as_admin, committed_units,
    confirm_pickup, confirm_return, item_stock_changed, reject_request,
)

log = logging.getLogger(__name__)


def _ctx(request, title, **extra):
    return {"admin_title": title, "admin_user": request.user, **_badge_counts(request.user, timezone.now()), **extra}


def _back(request, name, *args):
    """Back to a staff list with the search, filter and page the action was sent from (only a query string is carried)."""
    url = reverse(name, args=args)
    return redirect(f"{url}?{request.GET.urlencode()}" if request.GET else url)


def _page(request, rows):
    return Paginator(rows, 25).get_page(request.GET.get("page"))  # get_page turns bad or too-high numbers into a real page


def _badge_counts(user, now):
    """Counts the admin sidebar badges and stat cards share."""
    return {
        "pending_requests": BorrowRequest.objects.filter(status=RequestStatus.PENDING).count(),
        "overdue_returns": Borrowing.objects.filter(status=BorrowingStatus.ACTIVE, due_at__lt=now).count(),
        "unread_notifications": alerts.count_new(user, now),
    }


@staff_member_required(login_url="login")
def dashboard(request):
    now = timezone.now()
    active_items = list(Item.objects.filter(is_active=True))
    units = dict(total=0, reserved=0, borrowed=0, repair=0)
    for i in active_items:
        units["total"] += i.total_qty
        units["borrowed"] += i.borrowed_qty
        units["repair"] += i.repair_qty
        # Reservations for different dates can add up past what is on hand, so each item counts at most what it holds.
        units["reserved"] += min(i.reserved_qty, i.total_qty - i.borrowed_qty - i.repair_qty)
    out_of_stock = [i for i in active_items if i.available_qty == 0]
    back_at = analytics.next_available_map(out_of_stock)
    today = timezone.make_aware(datetime.combine(timezone.localdate(now), time.min))
    active = Borrowing.objects.filter(status=BorrowingStatus.ACTIVE)
    by_status = dict(BorrowRequest.objects.values_list("status").annotate(n=Count("id")).values_list("status", "n"))
    request_total = sum(by_status.values())
    period = analytics.date_range(request.GET, now)  # the date filter applies to the historical panels only
    period["name"] = dict(analytics.RANGES)[period["key"]]  # short label for panel headings; the dates are shown once, in the filter bar
    start, end = period["start"], period["end"]
    return render(request, "admin/dashboard.html", _ctx(
        request, "Dashboard",
        total_users=User.objects.filter(is_superuser=False).count(),  # the same people the Manage Users page lists
        ready_for_pickup=by_status.get(RequestStatus.APPROVED, 0),
        active_borrowings=active.count(),
        due_today=active.filter(due_at__gte=now, due_at__lt=today + timedelta(days=1)).count(),
        due_tomorrow=active.filter(due_at__gte=today + timedelta(days=1), due_at__lt=today + timedelta(days=2)).count(),
        total_units=units["total"],
        available_units=units["total"] - units["reserved"] - units["borrowed"] - units["repair"],
        reserved_units=units["reserved"],
        borrowed_units=units["borrowed"],
        repair_units=units["repair"],
        out_of_stock=[{"item": i, "back_at": back_at.get(i.pk)} for i in out_of_stock],
        request_total=request_total,
        request_summary=[
            {"value": value, "label": label, "count": by_status.get(value, 0),
             "pct": round(by_status.get(value, 0) / request_total * 100) if request_total else 0}
            for value, label in RequestStatus.choices
        ],
        recent_requests=BorrowRequest.objects.select_related("user", "item")[:5],
        overdue=Borrowing.objects.select_related("user", "item").filter(status=BorrowingStatus.ACTIVE, due_at__lt=now).order_by("due_at")[:5],
        trend=analytics.demand_trend(now),
        outlook=analytics.stock_outlook(now),
        risk=analytics.overdue_risk(now=now),
        period=period, ranges=analytics.RANGES,
        top=analytics.top_items(start, end),
        returns=analytics.return_histogram(start, end, now=now),
        purposes=analytics.borrowings_by("request__reason", Reason.choices, start, end),
        categories=analytics.borrowings_by("item__category", Category.choices, start, end),
    ))


ITEM_FIELDS = ("name", "category", "total_qty", "repair_qty", "condition", "image_url", "description")


def _whole(value, label):
    try:
        return int(value)
    except (TypeError, ValueError):
        raise ValueError(f"{label} must be a whole number.") from None


@staff_member_required(login_url="login")
def items(request):
    return _items_page(request)


def _items_page(request, form=None, form_open=False):
    """The Manage Resources page; after a failed save, `form` holds what was typed."""
    q = request.GET.get("q", "").strip()
    status = request.GET.get("status", "all")
    open_now = Q(requests__status__in=[RequestStatus.PENDING, RequestStatus.APPROVED])
    qs = Item.objects.annotate(open_requests=Count("requests", filter=open_now)).order_by("name", "id")
    if q:
        qs = qs.filter(name__icontains=q)
    if status == "active": qs = qs.filter(is_active=True)
    elif status == "archived": qs = qs.filter(is_active=False)
    elif status == "repair": qs = qs.filter(repair_qty__gt=0)
    page = _page(request, qs)
    edit_item = Item.objects.filter(pk=request.GET["edit"]).first() if request.GET.get("edit", "").isdigit() else None
    if form is None:
        form = {f: getattr(edit_item, f) for f in ITEM_FIELDS} if edit_item else {"total_qty": 1, "repair_qty": 0, "condition": Condition.GOOD}
    return render(request, "admin/items.html", _ctx(
        request, "Manage Items", items=page, page_obj=page, q=q, status=status, categories=Category.choices,
        conditions=Condition.choices, edit_item=edit_item, form=form, form_open=form_open,
    ))


@staff_member_required(login_url="login")
def item_save(request):
    # A failed save re-renders at this URL, so that page's relative links and filter form arrive here as GETs.
    if request.method != "POST": return _back(request, "staff_items")
    item_id = request.POST.get("item_id")
    try:
        # The row stays locked until the save, so an approval, pickup or return saved at the
        # same moment waits for this edit instead of being overwritten by the counts read here.
        with transaction.atomic():
            item = get_object_or_404(Item.objects.select_for_update(), pk=item_id) if item_id else Item()
            name = request.POST.get("name", "").strip()
            category = request.POST.get("category", "")
            condition = request.POST.get("condition", Condition.GOOD)
            total = _whole(request.POST.get("total_qty"), "Total quantity")
            repair = _whole(request.POST.get("repair_qty", item.repair_qty or 0), "Units under repair")
            description = request.POST.get("description", "").strip()
            image_url = request.POST.get("image_url", "").strip()
            uploaded_image = request.FILES.get("image")
            if uploaded_image:
                from PIL import Image as PILImage
                if uploaded_image.size > 5 * 1024 * 1024:
                    raise ValueError("Item image must be 5 MB or smaller.")
                try:
                    uploaded_image.seek(0)
                    img = PILImage.open(uploaded_image)
                    if img.format not in {"JPEG", "PNG", "WEBP"}:
                        raise ValueError("Upload a JPG, PNG, or WEBP image.")
                    img.verify()
                    uploaded_image.seek(0)
                except ValueError:
                    raise
                except Exception as exc:
                    raise ValueError("The uploaded item image is not a valid image.") from exc
            if not name: raise ValueError("Enter an item name.")
            if category not in Category.values: raise ValueError("Select a valid category.")
            if condition not in Condition.values: raise ValueError("Select a valid condition.")
            if total < 1: raise ValueError("Total quantity must be at least 1.")
            if repair < 0: raise ValueError("Under-repair quantity cannot be negative.")
            if total < item.borrowed_qty + repair:
                raise ValueError("Total quantity cannot be less than borrowed and under-repair units.")
            promised = committed_units(item.pk, timezone.now(), timezone.now() + timedelta(days=3650)) if item.pk else 0
            if total - repair < promised:
                raise ValueError(f"{promised} unit(s) are reserved or on loan at the same time, so total minus "
                                 "under-repair units cannot go below that.")
            was_available = item.available_qty if item.pk else 0
            item.name, item.category, item.condition = name, category, condition
            item.total_qty, item.repair_qty, item.description, item.image_url = total, repair, description, image_url
            if uploaded_image:
                item.image = uploaded_image
            item.full_clean()
            item.save()
            from ..logic.borrowing import item_stock_changed
            item_stock_changed(item, was_available)
            audit(request.user, "item_created" if not item_id else "item_updated", item)
    except Http404:
        raise
    except (ValueError, TypeError) as exc:
        problem = str(exc)
    except ValidationError as exc:
        problem = " ".join(exc.messages)
    except Exception:
        log.exception("Could not save item")
        problem = "Could not save the item. Please try again."
    else:
        messages.success(request, f"{item.name} saved successfully.")
        params = request.GET.copy()
        params.pop("edit", None)
        url = reverse("staff_items")
        return redirect(f"{url}?{params.urlencode()}" if params else url)
    messages.error(request, problem)
    return _items_page(request, form=request.POST, form_open=True)


@staff_member_required(login_url="login")
def item_toggle(request, item_id):
    if request.method == "POST":
        item = get_object_or_404(Item, pk=item_id)
        if item.is_active:
            declined, canceled = archive_item(item.pk, request.user)
            closed = (f" {declined} pending request(s) declined and {canceled} reservation(s) canceled. "
                      "The borrowers were notified.") if declined or canceled else ""
            messages.success(request, f"{item.name} archived.{closed}")
        else:
            item.is_active = True
            item.save(update_fields=["is_active"])
            item_stock_changed(item, 0)  # to borrowers it was unavailable while archived
            audit(request.user, "item_activated", item)
            messages.success(request, f"{item.name} activated.")
    return _back(request, "staff_items")


@staff_member_required(login_url="login")
def requests_list(request):
    q, status = request.GET.get("q", "").strip(), request.GET.get("status", "all")
    qs = BorrowRequest.objects.select_related("user", "item")
    if q: qs = qs.filter(item__name__icontains=q) | BorrowRequest.objects.select_related("user", "item").filter(_name_matches(q, "user__")) | BorrowRequest.objects.select_related("user", "item").filter(request_id__icontains=q)
    if status in RequestStatus.values: qs = qs.filter(status=status)
    # Requests waiting on staff come first: pending, then reserved for pickup, then the rest.
    qs = qs.annotate(queue=Case(
        When(status=RequestStatus.PENDING, then=0), When(status=RequestStatus.APPROVED, then=1), default=2,
    )).order_by("queue", "-created_at", "-id")
    page = _page(request, qs.distinct())
    return render(request, "admin/requests.html", _ctx(request, "Borrowing Requests", requests=page, page_obj=page, q=q, status=status, statuses=RequestStatus.choices))


@staff_member_required(login_url="login")
def request_action(request, request_id, action):
    if request.method != "POST": return redirect("staff_requests")
    req = get_object_or_404(BorrowRequest, pk=request_id)
    try:
        if action == "approve":
            approve_request(req.pk, request.user)
            done = f"approved. {req.quantity} × {req.item.name} is reserved for {req.user.full_name}."
        elif action == "reject":
            reject_request(req.pk, request.user, request.POST.get("rejection_reason", ""))
            done = "rejected."
        elif action == "pickup":
            done = f"picked up. Borrowing {confirm_pickup(req.pk, request.user).borrowing_id} started."
        elif action == "cancel":
            cancel_reservation_as_admin(req.pk, request.user)
            done = "reservation canceled."
        else: raise ServiceError("Unknown request action.")
        messages.success(request, f"{req.request_id} {done}")
    except ServiceError as exc:
        messages.error(request, exc.message)
    return _back(request, "staff_requests")


def _search_borrowings(request, status):
    """Borrowings in one status, narrowed by the search box (one filter, so the status always holds)."""
    q = request.GET.get("q", "").strip()
    qs = Borrowing.objects.select_related("user", "item", "request").filter(status=status)
    if q:
        qs = qs.filter(Q(item__name__icontains=q) | _name_matches(q, "user__") | Q(borrowing_id__icontains=q))
    return q, qs


@staff_member_required(login_url="login")
def borrowings(request):
    q, qs = _search_borrowings(request, BorrowingStatus.ACTIVE)
    status, now = request.GET.get("status", "all"), timezone.now()
    soon = now + timedelta(hours=24)
    if status == "overdue": qs = qs.filter(due_at__lt=now)
    elif status == "due_soon": qs = qs.filter(due_at__gte=now, due_at__lte=soon)
    page = _page(request, qs)
    due_soon_ids = {b.pk for b in page if now <= b.due_at <= soon}
    return render(request, "admin/borrowings.html", _ctx(request, "Active Borrowings", borrowings=page, page_obj=page, q=q, status=status, due_soon_ids=due_soon_ids))


@staff_member_required(login_url="login")
def return_management(request):
    q, qs = _search_borrowings(request, BorrowingStatus.RETURNED)
    page = _page(request, qs.order_by("-returned_at", "-id"))
    return render(request, "admin/returns.html", _ctx(request, "Returns & Records", borrowings=page, page_obj=page, q=q))


AUDIT_AREAS = [("BorrowRequest", "Requests"), ("Borrowing", "Borrowings"), ("Item", "Items"), ("User", "Accounts")]


@staff_member_required(login_url="login")
def audit_logs(request):
    """Read-only view of the audit trail (the AuditLog table Django admin also shows)."""
    q, area = request.GET.get("q", "").strip(), request.GET.get("area", "")
    qs = AuditLog.objects.select_related("actor")
    if q: qs = qs.filter(Q(target_id__icontains=q) | Q(actor__email__icontains=q) | _name_matches(q, "actor__"))
    if area in dict(AUDIT_AREAS): qs = qs.filter(target_type=area)
    page = _page(request, qs)
    for log in page:
        log.label = log.action.replace("_", " ").capitalize()
    return render(request, "admin/audit_logs.html", _ctx(request, "Audit Logs", logs=page, page_obj=page, q=q, area=area, areas=AUDIT_AREAS))


@staff_member_required(login_url="login")
def sent_messages(request):
    """Read-only view of notifications sent to users and what each channel (web, email, SMS) did."""
    q, ntype, failed = request.GET.get("q", "").strip(), request.GET.get("type", ""), request.GET.get("failed") == "1"
    qs = Notification.objects.select_related("user").prefetch_related("deliveries")
    if q: qs = qs.filter(Q(user__email__icontains=q) | _name_matches(q, "user__"))
    if ntype in NotificationType.values: qs = qs.filter(type=ntype)
    if failed: qs = qs.filter(deliveries__status=DeliveryStatus.FAILED).distinct()
    page = _page(request, qs)
    for note in page:
        note.by_channel = {d.channel: d for d in note.deliveries.all()}
    return render(request, "admin/sent_messages.html", _ctx(
        request, "Sent Messages", notes=page, page_obj=page, q=q, type=ntype, types=NotificationType.choices, failed=failed))


@staff_member_required(login_url="login")
def return_action(request, borrowing_id):
    if request.method == "POST":
        borrowing = get_object_or_404(Borrowing, pk=borrowing_id)
        condition = request.POST.get("condition", Condition.GOOD)
        try:
            quantity = int(request.POST.get("quantity") or borrowing.units_out)
            handed = (request.POST.get("handed_back") or "").strip()  # local "YYYY-MM-DDTHH:MM"; blank = now
            returned_at = timezone.make_aware(datetime.strptime(handed, "%Y-%m-%dT%H:%M")) if handed else None
            repair_qty = quantity if condition == Condition.POOR else 0
            confirm_return(borrowing.pk, request.user, condition=condition, repair_qty=repair_qty,
                           quantity=quantity, returned_at=returned_at,
                           expected_out=request.POST.get("expected_out") or None)
            messages.success(request, f"Return {borrowing.borrowing_id} confirmed ({quantity} unit(s)).")
        except (ServiceError, ValueError) as exc:
            messages.error(request, getattr(exc, "message", str(exc)))
    return _back(request, "staff_borrowings")


def _name_matches(q, prefix=""):
    """A filter for people whose name parts contain every word that was typed."""
    match = Q()
    for word in q.split():
        match &= (
            Q(**{f"{prefix}first_name__icontains": word})
            | Q(**{f"{prefix}middle_name__icontains": word})
            | Q(**{f"{prefix}last_name__icontains": word})
        )
    return match


def _may_manage(request, user):
    if not accounts.may_manage(request.user, user):
        messages.error(request, accounts.STAFF_ONLY_SUPERUSER)
        return False
    return True


@staff_member_required(login_url="login")
def users(request):
    q, user_type = request.GET.get("q", "").strip(), request.GET.get("type", "all")
    qs = User.objects.filter(is_superuser=False).order_by("last_name", "first_name", "id")
    if q: qs = qs.filter(_name_matches(q) | Q(email__icontains=q))
    if user_type in UserType.values: qs = qs.filter(user_type=user_type)
    page = _page(request, qs)
    return render(request, "admin/users.html", _ctx(request, "User Management", users=page, page_obj=page, q=q, user_type=user_type, user_types=UserType.choices))


@staff_member_required(login_url="login")
def user_new(request):
    if request.method == "POST":
        values, errors = accounts.read_user_form(request.POST)
        if not errors:
            user, emailed = accounts.create_account(values, request.user)
            if emailed:
                messages.success(request, f"{user.full_name} created. They were emailed how to set a password.")
            else:
                messages.warning(request, f"{user.full_name} created, but the email failed. Ask them to use Reset Password.")
            return redirect("staff_user_detail", user.pk)
        for error in errors: messages.error(request, error)
    return render(request, "admin/user_new.html", _ctx(request, "Add User", user_types=UserType.choices, form=request.POST))


USER_FIELDS = ("first_name", "middle_name", "last_name", "suffix", "email", "mobile", "user_type")


@staff_member_required(login_url="login")
def user_detail(request, user_id):
    user = get_object_or_404(User, pk=user_id, is_superuser=False)
    values = {f: getattr(user, f) for f in USER_FIELDS}
    if request.method == "POST":
        if not _may_manage(request, user):
            return redirect("staff_user_detail", user.pk)
        cleaned, errors = accounts.read_user_form(request.POST, user)
        if not errors:
            email_changed = cleaned["email"] != user.email.lower()
            if not accounts.update_account(user, cleaned, request.user):
                messages.warning(request, f"{user.full_name} saved, but an email failed. "
                                          "Ask them to try signing in and choose Resend verification link.")
            elif email_changed:
                messages.success(request, f"{user.full_name} saved. They must confirm {user.email} before they can sign in. "
                                          "A link was sent there, and their old address was told.")
            else:
                messages.success(request, f"{user.full_name} saved.")
            return redirect("staff_user_detail", user.pk)
        for error in errors: messages.error(request, error)
        values = request.POST  # show what was typed, not the stored values
    return render(request, "admin/user_detail.html", _ctx(
        request, user.full_name, subject=user, values=values, user_types=UserType.choices,
        records=user.verification_records.all()[:20], face_ready=face_login.has_usable_template(user),
        scans_left=face_login.attempts_left(user), max_scans=settings.FACE_MAX_FAILED_SCANS,
    ))


@staff_member_required(login_url="login")
def user_delete(request, user_id):
    if request.method != "POST": return redirect("staff_user_detail", user_id)
    user = get_object_or_404(User, pk=user_id, is_superuser=False)
    if _may_manage(request, user):
        name = user.full_name
        try:
            accounts.delete_account(user, request.user)
        except ServiceError as exc:
            messages.error(request, exc.message)
        else:
            messages.success(request, f"{name} deleted.")
            return redirect("staff_users")
    return redirect("staff_user_detail", user_id)


@staff_member_required(login_url="login")
def user_face_reset(request, user_id):
    """Forget the person's face template. They add their school ID again the next time they log in."""
    if request.method == "POST":
        user = get_object_or_404(User, pk=user_id, is_superuser=False)
        if not _may_manage(request, user):
            return redirect("staff_user_detail", user_id)
        accounts.reset_face(user, request.user)
        messages.success(request, f"{user.full_name} will be asked for their school ID at their next login.")
    return redirect("staff_user_detail", user_id)


@staff_member_required(login_url="login")
def user_toggle(request, user_id):
    if request.method == "POST":
        user = get_object_or_404(User, pk=user_id, is_superuser=False)
        if not _may_manage(request, user):
            pass
        elif user.pk == request.user.pk:
            messages.error(request, "You cannot deactivate your own account here.")
        elif user.is_active:
            canceled, released = accounts.deactivate_account(user, request.user)
            closed = f" {canceled} pending request(s) canceled, {released} reservation(s) released." if canceled or released else ""
            messages.success(request, f"{user.full_name} deactivated.{closed}")
        else:
            user.is_active = True
            user.save(update_fields=["is_active"])
            audit(request.user, "account_activated", user)
            messages.success(request, f"{user.full_name} activated.")
    if request.POST.get("return_to") == "detail":
        return redirect("staff_user_detail", user_id)
    return _back(request, "staff_users")


@staff_member_required(login_url="login")
def notifications(request):
    now = timezone.now()
    items = alerts.rows(request.user, now)
    alerts.mark_seen(request.user, now)  # before _ctx, so this page's own number already reads 0
    return render(request, "admin/notifications.html", _ctx(request, "Notifications", alerts=items))


@staff_member_required(login_url="login")
def logout_staff(request):
    if request.method == "POST":
        from django.contrib.auth import logout
        logout(request)
        return redirect("login")
    return redirect("staff_dashboard")
