"""Demo history for the admin Analytics tab:  python manage.py seed_demo_analytics [--reset]

Writes rows straight to the tables (no notifications, no SMS or email). Demo rows are the
requests and borrowings of the five demoN@ borrowers, so --reset never touches real data.
"""
import random
from datetime import timedelta

from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from core.logic.analytics import HISTORY_WEEKS, week_start
from core.models import Borrowing, BorrowingStatus, BorrowRequest, Item, RequestStatus, User, next_public_id

PASSWORD = "Demo@1234"
EMAILS = [f"demo{n}@g.batstate-u.edu.ph" for n in range(1, 6)]
LATE_PROB = [0.05, 0.1, 0.2, 0.8, 0.4]  # chance a borrower returns late; demo4 is the habitual one
FIRST_LATE_DAYS = [0, 1, 2, 5, 9]       # the five oldest loans, so every return bucket has data
# (item, units per loan, loan lengths in days); the Projector is handled on its own below.
OTHERS = [
    ("Extension Cord", (1,), (3, 5)),
    ("HDMI Cable (3 m)", (1, 2), (3, 5)),
    ("Monobloc Chair", (10, 20, 30), (2, 3)),
    ("Basketball", (1, 2, 3), (3, 7)),
    ("Whiteboard Markers (box)", (1, 2), (5, 7)),
    ("Volleyball Net", (1,), (7,)),
]
# Loans still out: (item, borrower index, units, picked this many days ago, due in this many days)
ACTIVE = [
    ("HDMI Cable (3 m)", 3, 1, 10, -3),         # overdue
    ("Basketball", 4, 1, 9, -2),                # overdue
    ("Whiteboard Markers (box)", 3, 1, 1, 3),   # due soon, habitual-late borrower: flagged high risk
    ("Projector", 2, 2, 2, 5),
    ("Extension Cord", 0, 1, 1, 3),             # reliable borrower: not flagged
]


def _loan(user, item, qty, picked, due, returned=None):
    req = BorrowRequest.objects.create(
        request_id=next_public_id("R"), user=user, item=item, quantity=qty, borrow_at=picked, return_at=due,
        reason="class_activity", status=RequestStatus.FULFILLED, approved_at=picked - timedelta(days=1),
    )
    BorrowRequest.objects.filter(pk=req.pk).update(created_at=picked - timedelta(days=2))
    Borrowing.objects.create(
        borrowing_id=next_public_id("B"), request=req, user=user, item=item, quantity=qty,
        picked_up_at=picked, due_at=due, returned_at=returned,
        status=BorrowingStatus.RETURNED if returned else BorrowingStatus.ACTIVE,
    )


class Command(BaseCommand):
    help = "Seeds 12 weeks of borrowing history so every Analytics panel has data."

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true", help="Remove the demo history first, then re-seed.")

    @transaction.atomic
    def handle(self, *args, **options):
        call_command("seed_demo", verbosity=0)
        if options["reset"]:
            Borrowing.objects.filter(user__email__in=EMAILS).delete()
            BorrowRequest.objects.filter(user__email__in=EMAILS).delete()
        elif BorrowRequest.objects.filter(user__email__in=EMAILS).exists():
            self.stdout.write("Analytics demo history already seeded (use --reset to rebuild).")
            return

        names = {"Projector"} | {o[0] for o in OTHERS}
        items = {i.name: i for i in Item.objects.filter(name__in=names)}
        users = [
            User.objects.filter(email=email).first() or User.objects.create_user(
                email=email, password=PASSWORD, first_name=f"Demo{n}", last_name="Borrower",
                mobile=f"+63917555{n:04d}", user_type="student", is_email_verified=True,
            )
            for n, email in enumerate(EMAILS, 1)
        ]

        rng = random.Random(42)
        now = timezone.now()
        current = week_start(now)
        done = others = 0
        for w in range(HISTORY_WEEKS, 0, -1):
            pickups = 3 + round((HISTORY_WEEKS - w) * 0.55)  # demand rises from 3 to 9 a week
            plan = [("Projector", (2, 1)[k % 2], 6) for k in range(2)]  # never more than the 2 units that exist
            for _ in range(pickups - 2):
                name, qtys, days = OTHERS[others % len(OTHERS)]
                others += 1
                plan.append((name, rng.choice(qtys), rng.choice(days)))
            for name, qty, loan_days in plan:
                who = rng.choices(range(5), weights=[3, 3, 2, 2, 2])[0]
                picked = current - timedelta(weeks=w, days=-rng.randrange(5), hours=-rng.randrange(8, 17))
                due = picked + timedelta(days=loan_days)
                late = FIRST_LATE_DAYS[done] if done < 5 else (rng.choice([1, 1, 2, 3, 5, 6, 9]) if rng.random() < LATE_PROB[who] else 0)
                returned = due + timedelta(days=late) - timedelta(hours=3)
                returned = min(returned, now - timedelta(hours=1))  # a return can never be in the future
                _loan(users[who], items[name], qty, picked, due, returned)
                done += 1

        for name, who, qty, picked_ago, due_in in ACTIVE:
            _loan(users[who], items[name], qty, now - timedelta(days=picked_ago), now + timedelta(days=due_in))

        # Keep each item's counters in step with the loans just written.
        for item in Item.objects.filter(name__in=names):
            out = Borrowing.objects.filter(item=item, status=BorrowingStatus.ACTIVE).aggregate(n=Sum("quantity"))["n"] or 0
            Item.objects.filter(pk=item.pk).update(
                borrowed_qty=out, total_qty=max(item.total_qty, out + item.reserved_qty + item.repair_qty),
                times_borrowed=Borrowing.objects.filter(item=item).count(),
            )
        self.stdout.write(self.style.SUCCESS(
            f"Seeded {done + len(ACTIVE)} borrowings across {len(users)} borrowers (password {PASSWORD})."
        ))
