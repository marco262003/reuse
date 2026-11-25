# Check command upright + overdue retry Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fix review findings 2 and 3: `check_id_template` reads the photo turned upright the way sign-up does, and a failed overdue reminder is still retried after a day.

**Architecture:** Two independent one-spot fixes. Task 1 reuses sign-up's `registration._find_portrait` inside the command. Task 2 excludes overdue reminders from the "too old to send" skip in `process_due_notifications`.

**Tech Stack:** Django 5.2, Python 3.14, the project's own test stand-ins in `core/testing.py`.

**Spec:** the ponytail review of 2026-11-24, findings 2 and 3 (finding 1, the admin face-scan bypass, is out of scope by the owner's choice).

## Global Constraints

- Run tests with `$env:DB_ENGINE='sqlite'; $env:DJANGO_DEBUG='1'; .\.venv\Scripts\python.exe manage.py test <label>` from `C:\Users\User\Desktop\REUSE\reuse`.
- Do not commit: the owner has not set a Git identity or asked for commits. Leave changes in the working tree.
- No new dependencies, settings or helpers.

## Review Focus

- Face model files missing (fresh machine): the command still prints what OCR read, with a one-line warning, instead of crashing. Test in Task 1.
- An old overdue reminder that has already failed 3 times is not retried forever (the existing `attempts__lt=3` cap). Assert in Task 2.
- Old non-overdue messages (approved, returned) are still skipped, not sent late. Covered by the existing `test_messages_older_than_a_day_are_skipped_not_sent_late`; it must keep passing.

---

### Task 1: `check_id_template` reads the photo upright, like sign-up

**Files:**
- Modify: `core/management/commands/check_id_template.py` (between `load_image` and the OCR read)
- Test: `core/tests_idscan.py` (class `MappingTests`, next to `test_check_id_template_command_prints_the_lines_and_the_fields`)

**Interfaces:**
- Consumes: `registration._find_portrait(image, provider) -> (image, face_or_None)` in `core/registration.py:165`; `idscan.face_provider()`; `faces.FaceEngineUnavailable`.
- Produces: nothing new.

- [ ] **Step 1: Write the failing tests** (imports needed in the test file: `FAKE_ENGINES` from `.testing`)

```python
@override_settings(**FAKE_ENGINES)
def test_check_id_template_reads_the_photo_the_way_sign_up_turns_it(self):
    # Sign-up reads the image _find_portrait hands back (turned upright); the command must too.
    FakeOCR.lines = lines("SIDEWAYS GARBAGE")
    FakeOCR.pages = {240: lines("REYES, ANA", "SR-CODE: 21-00001")}  # FakeOCR picks lines by image width
    turned = lambda image, provider: (cv2.resize(image, (240, 160)), None)
    out = io.StringIO()
    with tempfile.TemporaryDirectory() as folder, patch("core.registration._find_portrait", turned):
        photo = Path(folder) / "card.png"
        photo.write_bytes(picture(size=(200, 160)))
        call_command("check_id_template", str(photo), stdout=out)
    FakeOCR.reset()
    self.assertIn("student_id_number: 21-00001", out.getvalue())
    self.assertNotIn("SIDEWAYS GARBAGE", out.getvalue())

@override_settings(**FAKE_ENGINES)
def test_check_id_template_without_face_models_reads_the_photo_as_it_is(self):
    FakeOCR.lines = lines("REYES, ANA")
    out = io.StringIO()
    with tempfile.TemporaryDirectory() as folder, \
            patch("core.idscan.face_provider", side_effect=faces.FaceEngineUnavailable("models missing")):
        photo = Path(folder) / "card.png"
        photo.write_bytes(picture())
        call_command("check_id_template", str(photo), stdout=out)
    FakeOCR.reset()
    self.assertIn("REYES, ANA", out.getvalue())
    self.assertIn("Face models are missing", out.getvalue())
```

- [ ] **Step 2: Run them to verify they fail**

Run: `... manage.py test core.tests_idscan.MappingTests`
Expected: the first test FAILS (`SIDEWAYS GARBAGE` is printed), the second FAILS on the missing warning text.

- [ ] **Step 3: Implement in `Command.handle`**

Right after `image = preprocess.load_image(...)`: `image, _ = registration._find_portrait(image, idscan.face_provider())`, wrapped in `try/except faces.FaceEngineUnavailable`. In the `except`, write the warning `"Face models are missing, so the photo is read as it is (sign-up turns it upright first)."` with `self.style.WARNING`. Imports: `from core import idscan, registration` and add `faces` to `from core.idscan import ...`.

- [ ] **Step 4: Run to verify they pass**

Run: `... manage.py test core.tests_idscan`
Expected: all OK, including the existing command test.

---

### Task 2: an overdue reminder is still retried after a day

**Files:**
- Modify: `core/management/commands/process_due_notifications.py:59-62` (the `stale` query and its comment)
- Test: `core/tests.py` (class `EmailAndSmsDeliveryTests`)

**Interfaces:**
- Consumes: `NotificationType.OVERDUE` (already imported in the command).
- Produces: nothing new.

- [ ] **Step 1: Write the failing test**

```python
def test_an_old_overdue_reminder_is_still_retried(self):
    overdue = create_notification(self.user, NotificationType.OVERDUE, "Projector is overdue.", channels=("web", "email"))
    worn_out = create_notification(self.user, NotificationType.OVERDUE, "Speaker is overdue.", channels=("web", "email"))
    Notification.objects.filter(pk__in=[overdue.pk, worn_out.pk]).update(created_at=timezone.now() - timedelta(days=2))
    Delivery.objects.filter(notification=overdue, channel="email").update(
        status=DeliveryStatus.FAILED, attempts=1, attempted_at=timezone.now() - timedelta(hours=1))
    Delivery.objects.filter(notification=worn_out, channel="email").update(
        status=DeliveryStatus.FAILED, attempts=3, attempted_at=timezone.now() - timedelta(hours=1))

    call_command("process_due_notifications", stdout=StringIO())
    self.assertEqual(overdue.deliveries.get(channel="email").status, DeliveryStatus.SENT)
    self.assertEqual(worn_out.deliveries.get(channel="email").status, DeliveryStatus.FAILED)  # 3 tries is the cap
    self.assertEqual(len(mail.outbox), 1)
```

- [ ] **Step 2: Run it to verify it fails**

Run: `... manage.py test core.tests.EmailAndSmsDeliveryTests`
Expected: FAIL, the overdue delivery is `skipped`.

- [ ] **Step 3: Implement**

Add `.exclude(notification__type=NotificationType.OVERDUE)` to the `stale` query. Comment line above it: `# ...except an overdue reminder: it is still true, and it is created only once per borrowing.`

- [ ] **Step 4: Run the whole suite**

Run: `... manage.py test` and `node --test jstests/`
Expected: all OK (215 + 3 new Python tests, 13 JS tests).
