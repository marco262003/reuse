"""Create demo data for local testing:  python manage.py seed_demo"""
from datetime import timedelta

from django.core.management.base import BaseCommand
from django.db.models import F
from django.utils import timezone

from core.models import BorrowRequest, Category, Item, RequestStatus, User, next_public_id


ITEMS = [
    ("Monobloc Chair", Category.TOOLS, 90, "Stackable plastic chair for events.", "good"),
    ("Projector", Category.AV, 4, "HD projector with HDMI and VGA input.", "good"),
    ("HDMI Cable (3 m)", Category.AV, 10, "3-meter HDMI cable.", "fair"),
    ("Extension Cord", Category.TOOLS, 8, "5-outlet extension cord.", "good"),
    ("Basketball", Category.SPORTS, 6, "Size 7 indoor/outdoor basketball.", "fair"),
    ("Volleyball Net", Category.SPORTS, 2, "Standard volleyball net with posts.", "good"),
    ("Whiteboard Markers (box)", Category.SUPPLIES, 12, "Box of 12 assorted markers.", "new"),
    ("Reference: Database Systems", Category.BOOKS, 3, "Textbook for IT classes.", "good"),
]


class Command(BaseCommand):
    help = "Creates sample items and a verified demo account."

    def handle(self, *args, **options):
        for name, category, qty, description, condition in ITEMS:
            Item.objects.get_or_create(
                name=name,
                defaults=dict(category=category, total_qty=qty, description=description, condition=condition),
            )
        # One item that is "under repair" so you can see the unavailable state + Notify When Available.
        Item.objects.get_or_create(
            name="Wireless Presenter", defaults=dict(
                category=Category.AV, total_qty=2, repair_qty=2, condition="fair",
                description="Presentation clicker with laser pointer.",
            ),
        )
        if not User.objects.filter(email="demo@g.batstate-u.edu.ph").exists():
            User.objects.create_user(
                email="demo@g.batstate-u.edu.ph", password="Demo@1234", first_name="Juan", last_name="Dela Cruz",
                mobile="+639171234567", user_type="student", is_email_verified=True,
            )
        faculty, _ = User.objects.get_or_create(
            email="faculty@g.batstate-u.edu.ph", defaults=dict(
                first_name="Maria", last_name="Santos", mobile="+639171234568", user_type="faculty", is_email_verified=True,
            ),
        )
        if not faculty.has_usable_password():
            faculty.set_password("Demo@1234")
            faculty.save(update_fields=["password"])
        self._seed_requests(User.objects.get(email="demo@g.batstate-u.edu.ph"), faculty)
        self.stdout.write(self.style.SUCCESS(
            "Seeded items and requests. Logins (password Demo@1234): "
            "demo@g.batstate-u.edu.ph (student), faculty@g.batstate-u.edu.ph (faculty)"
        ))

    def _seed_requests(self, student, faculty):
        """One request per open state so the admin queue and the user's history are not empty."""
        if BorrowRequest.objects.filter(user__in=[student, faculty]).exists():
            return
        now = timezone.now()
        # (user, item, qty, days until pickup, loan days, status, reason, rejection reason)
        rows = [
            (student, "Projector", 1, 2, 1, RequestStatus.PENDING, "class_activity", ""),
            (faculty, "Monobloc Chair", 40, 5, 2, RequestStatus.PENDING, "org_event", ""),
            (student, "Volleyball Net", 1, 1, 3, RequestStatus.APPROVED, "school_project", ""),
            (faculty, "Basketball", 2, 3, 2, RequestStatus.REJECTED, "faculty_staff", "Needed for the intramurals that week."),
            (student, "HDMI Cable (3 m)", 1, 4, 1, RequestStatus.CANCELED, "other", ""),
        ]
        for user, name, qty, start, days, status, reason, rejection in rows:
            item = Item.objects.get(name=name)
            approved = status == RequestStatus.APPROVED
            BorrowRequest.objects.create(
                request_id=next_public_id("R"), approval_id=next_public_id("A") if approved else None,
                user=user, item=item, quantity=qty, borrow_at=now + timedelta(days=start),
                return_at=now + timedelta(days=start + days), reason=reason,
                reason_other="Club meeting" if reason == "other" else "",
                status=status, rejection_reason=rejection,
                approved_at=now if approved else None,
                canceled_at=now if status == RequestStatus.CANCELED else None,
            )
            if approved:  # an approved request holds its units
                Item.objects.filter(pk=item.pk).update(reserved_qty=F("reserved_qty") + qty)
