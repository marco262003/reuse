# User-Side Improvements Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the borrower side safe to put in front of real students: read their school ID the way it is really printed, work on a phone, send fewer and clearer emails, stop impossible or unbounded bookings, and fix the small traps found in the 2026-11-30 review.

**Architecture:** Small, independent changes to the existing layers (`core/logic`, `core/api`, `core/idscan`, templates, vanilla JS, one stylesheet). No new dependencies, no new pages except a notification-settings block on the profile page. Settings live in `reuse_project/settings.py` like every other tunable.

**Tech Stack:** Django 5.2 / Python 3.14 (existing `.venv`), PostgreSQL, vanilla JS, `node --test` for pure JS, Playwright (browser tool) for click-through.

**Spec:** None written. Source is the conversation of 2026-11-30 (review of the user side, then the ID-card answers). Decisions are copied into "Decisions" below. The admin side has its own plan: `docs/superpowers/plans/2026-11-30-admin-side-improvements.md`.

## Decisions

**Stated by you**
- The ID number is printed as `ID No. 24-xxxxx`. Cards do **not** say "SR-Code".
- The name is printed as `JUAN MIGUEL DELA CRUZ`: given names first, surname last, no comma, no initials.
- Order of work: operations fixes, then the ID change, then phone layout and email load, then booking rules. The face-login pilot runs alongside. The admin side comes after.

**My calls (change any you disagree with)**
- **C1, middle name.** You have not answered this yet. Default: the last word before the surname is the middle name, so `JUAN MIGUEL DELA CRUZ` becomes first `Juan`, middle initial `M`, last `Dela Cruz`; `ANA MARIE SANTOS REYES` becomes `Ana Marie` / `S` / `Reyes`. The student always confirms on the form.
- **C2.** The form label "School ID number" becomes "ID No." (the words printed on the card).
- **C3 (updated after your answer).** The ID number is taken exactly as printed after the "ID No." label: no repair, no shape check, no reformatting. Only the existing clean-up stays (upper case, spaces removed when saved). With no "ID No." label on the card, the old number-shaped fallback still applies (my call). For the duplicate check only, hyphens and spaces are ignored, so `2412345` and `24-12345` count as the same person (my default; you have not answered yet).
- **C4, channels per notification.** Web only: account verified, return confirmed. Web and email: request rejected, reservation canceled, sign-in alert. Web, email and SMS: everything else. This saves about 1 of the 4 emails a borrowing costs. The real quota fix is O2.
- **C5, booking limits.** 14 days ahead, 7-day loans, Sundays closed, no holidays listed.
- **C6.** On phones the sidebar rail is replaced by a menu button.

**Open (answer before the part that needs it)**
- **Q1 (Task 10):** are 14 days / 7 days / Sunday closed right for your office? Any holidays to list now?
- **Q2 (O2):** which email plan or provider?
- **Q3 (Task 7):** should SMS be on by default? Texts go out through your own phone's SIM (TextBee).
- **Q4:** when do real students start, and about how many? That sets how urgent O2 is.

## Operations checklist (you do these; not code)

- **O1, reminders are not running.** The Windows task `REUSE process_due_notifications` exists but is **Disabled** (last ran 28 Nov 2026). While off: no due-soon or overdue notices, no auto-closing of stale requests (reserved stock stays locked), no retry of failed email or SMS, no cleanup of unfinished sign-ups. Enable it and confirm:
  - `schtasks /Change /TN "REUSE process_due_notifications" /ENABLE`
  - `schtasks /Query /TN "REUSE process_due_notifications" /FO LIST /V` shows `Scheduled Task State: Enabled` and a repeat interval of 10 to 15 minutes.
  - The task only acts while `SITE_URL` answers (see `site_is_up` in the command), so the ngrok tunnel and server must be running.
- **O2, email quota.** Third-party listings put the EmailJS free plan at 200 requests a month (confirm at emailjs.com/pricing). One borrowing costs 4 emails, so about 50 borrowings a month before registration, sign-in-code and reset emails. Upgrade the plan or switch to SMTP; both are `.env` changes only (`EMAILJS_*` or `EMAIL_HOST*`; the code already supports both).
- **O3, stray test texts.** Before Task 1, `manage.py test` did not block the SMS sender and your `.env` has a live TextBee key. A full test run on 2026-11-30 may have sent texts from your phone to fake test numbers (they all start `+63917`). Check TextBee's message history for that time. Task 1 stops this from happening again.
- **O4, real card check.** After Task 4, run `.venv\Scripts\python.exe manage.py check_id_template "C:\path\to\your-id-photo.jpg"` on a photo of your own ID. It reads locally and uploads nothing. Confirm the name and ID No. come out right. If another printed line is mistaken for the name, add its words to `ID_TEMPLATES["batstateu"]["ignore"]` or `["noise"]` in `reuse_project/registration_config.py`.

## Global Constraints

- Run every command from `reuse/` in Git Bash with live keys blanked. Define `RUN` as: `env TEXTBEE_API_KEY= EMAILJS_SERVICE_ID= AWS_ACCESS_KEY_ID= AWS_SECRET_ACCESS_KEY= .venv/Scripts/python.exe`. PowerShell cannot do this. **Do not run the full test suite un-blanked before Task 1 is done.**
- Baseline on 2026-11-30: `RUN manage.py test` reports `Ran 273 tests ... OK`. Every task ends with the full suite green, and `node --test jstests/` green when JS changed.
- No new dependencies.
- Click-through checks use a throwaway database, never `reuse` (see "Verification recipe" at the end).
- The branch `admin-dashboard-fixes` currently has uncommitted work (12 modified files, 5 untracked). Commit or stash it first. Tasks 5 and 6 edit `static/css/style.css` and `static/js/shared/shell.js`, which are in that list.
- Messages shown to people are plain English and exactly as written in the tasks (tests assert them).
- OCR and face engines are not changed.

## Review Focus

1. An ID is saved exactly as read or typed (`24-I2345` stays `24-I2345`), but `2412345` is refused as a duplicate of an account that holds `24-12345`. (Task 3)
2. A faculty or staff ID in another format (`EMP-2041`) is saved unchanged. (Task 3)
3. A name line with a suffix (`JUAN MIGUEL DELA CRUZ JR.`) gives suffix `Jr` and last name `Dela Cruz`. (Task 4)
4. On a 390 px screen no table needs sideways scrolling, every row's action button is visible, and the "No requests found" row is not given a label. (Task 5)
5. A request on a closed weekday or listed holiday, too far ahead, or kept too long is refused with the exact messages, and the form offers no times for a closed day. (Task 10)

## File Structure

- Modify: `reuse_project/settings.py` (test-run SMS guard; booking limits)
- Modify: `reuse_project/registration_config.py` (name layout)
- Modify: `core/idscan/mapping.py` (read the ID number exactly as printed)
- Modify: `core/logic/registration.py`, `core/logic/registration_fields.py` (duplicate check, label)
- Modify: `core/logic/notifications.py` (subjects, channels per type)
- Modify: `core/logic/borrowing.py` (`validate_request_payload` limits)
- Modify: `core/api/auth.py`, `core/api/serializers.py`, `core/api/data.py`, `core/logic/accounts.py`, `core/urls.py`, `core/pages/user.py`
- Modify: `static/css/style.css`, `static/js/shared/{shell,common,slots,items-ui}.js`, `static/js/user/{browse,profile}.js`, `static/js/auth/auth.js`
- Modify: `templates/user/{base_app,profile}.html`, `templates/admin/{base_admin,user_detail}.html`
- Create: `core/management/commands/face_pilot_report.py`, `core/tests/test_test_safety.py`, `core/tests/test_face_pilot_report.py`, `docs/FACE_LOGIN_PILOT.md`
- Modify tests: `core/tests/{test_idscan,test_registration,test_core}.py`, `jstests/slots.test.js`

---

## Part 0: Safety

### Task 1: Test runs can never text a real number

**Files:**
- Modify: `reuse_project/settings.py` (immediately after the `TEXTBEE_*` lines, about line 253)
- Create: `core/tests/test_test_safety.py`

**Interfaces:**
- Produces: while `manage.py test` runs, `settings.TEXTBEE_API_KEY == ""`, so `send_sms` raises `SMSNotConfigured` instead of calling TextBee.

- [ ] **Step 1: Write the failing tests** in `core/tests/test_test_safety.py` (class `TestRunSafetyTests(SimpleTestCase)`):
  - `test_the_sms_key_is_blank_while_tests_run`: `self.assertEqual(settings.TEXTBEE_API_KEY, "")`.
  - `test_send_sms_never_reaches_the_network_in_tests`: inside `patch("core.integrations.sms_textbee.urllib.request.urlopen") as opener`, `with self.assertRaises(SMSNotConfigured): send_sms("+639171111111", "test")`, then `opener.assert_not_called()`. (The patch makes this test safe even when the key is set.)
- [ ] **Step 2: Run them un-blanked, only these two tests, to see them fail:** `.venv/Scripts/python.exe manage.py test core.tests.test_test_safety -v 2`. Expected: both FAIL (the key from `.env` is non-empty). Nothing is sent: test 1 sends nothing and test 2 patches `urlopen`.
- [ ] **Step 3: Implement** in `settings.py`, directly after the `TEXTBEE_BASE_URL` line: `if "test" in sys.argv: TEXTBEE_API_KEY = ""` with the one-line comment "a test run must never text a real number". (`sys` is already imported; the file already uses `"test" in sys.argv` twice.)
- [ ] **Step 4: Run** `RUN manage.py test core.tests.test_test_safety`. Expected: 2 tests OK. Then the full suite `RUN manage.py test`. Expected: 275 tests OK.
- [ ] **Step 5: Commit**
  ```bash
  git add reuse_project/settings.py core/tests/test_test_safety.py
  git commit -m "test(safety): a test run can never send a real SMS"
  ```

---

## Part 1: Reading the school ID

### Task 2: Read the ID number exactly as printed

**Files:**
- Modify: `core/idscan/mapping.py` (`map_fields`, the "School ID number" block at about line 108)
- Test: `core/tests/test_idscan.py` (class `MappingTests`)

**Interfaces:**
- `map_fields` keeps its signature. Behavior: when a line starts with an ID label (`id no`, `id number`, `sr-code` and the other existing label words), the value is the whole text after the label, trimmed, with no pattern check and no repair. If that value is longer than 20 characters (the form's limit) only its first word is kept. Confidence stays the label's own (`line.confidence`). With no labelled line, the existing number-shaped scan of all lines stays unchanged.

- [ ] **Step 1: Write the tests** in `MappingTests` (every input also has the name line `"DELA CRUZ, JUAN M."` first):
  - `test_id_no_is_taken_as_printed`: for `["ID No. 24-12345"]`, `["ID No.: 24-12345"]`, `["ID NO 24-12345"]`, `["ID No.", "24-12345"]` and `["ID No.24-12345"]` the field is `"24-12345"`.
  - `test_nothing_after_the_label_is_repaired`: `["ID No. 24-I2345"]` gives `"24-I2345"`; `["ID No. 24 12345"]` gives `"24 12345"`; `["ID No. EMP-2041"]` gives `"EMP-2041"`.
  - `test_labelled_id_keeps_the_line_confidence`: confidence `0.95`.
  - `test_unlabelled_number_still_found_by_its_look`: `["24-12345"]` gives `"24-12345"` with confidence `0.76`.
  - `test_overlong_value_keeps_only_its_first_word`: `["ID No. 24-12345 VALID UNTIL JULY 2027"]` gives `"24-12345"`.
- [ ] **Step 2: Run** `RUN manage.py test core.tests.test_idscan.MappingTests`. Expected: `ID No. 24 12345` FAILS (today only `24` is kept); the others document current behavior.
- [ ] **Step 3: Implement** in the labelled branch: `value = value.strip()`; save `value` when `len(value) <= 20`, else `value.split()[0]`; remove the template-pattern narrowing from that branch only.
- [ ] **Step 4: Run** the tests, then the full suite. Expected: OK.
- [ ] **Step 5: Commit**
  ```bash
  git add core/idscan/mapping.py core/tests/test_idscan.py
  git commit -m "feat(id): take the ID number exactly as printed after ID No."
  ```

### Task 3: Duplicate check ignores hyphens and spaces; label becomes "ID No."

**Files:**
- Modify: `core/logic/registration.py` (the duplicate check at about line 315; the saved value stays `_text(...).upper().replace(" ", "")`)
- Modify: `core/logic/registration_fields.py:39` (label), `templates/admin/user_detail.html:19` (label)
- Test: `core/tests/test_registration.py` (copy the `self.register(...)` pattern used at about lines 331 to 357)

**Interfaces:**
- Produces `_id_number_taken(value: str) -> bool` in `registration.py`: true when any user's `student_id_number`, with `-` removed (`Replace("student_id_number", Value("-"), Value(""))`), equals `value` with `-` and spaces removed. The saved value itself is not changed.

- [ ] **Step 1: Write the failing tests:**
  - `test_the_same_id_number_typed_another_way_is_a_duplicate`: one account holds `21-12345`; registering another with `"2112345"` returns exactly `["student_id_number"]` in `errors`.
  - `test_an_id_number_is_saved_as_typed`: `"24-I2345"` is stored as `"24-I2345"`; `"EMP-2041"` as `"EMP-2041"`.
  - `test_the_form_calls_the_field_id_no`: `rf.BY_NAME["student_id_number"].label == "ID No."`.
- [ ] **Step 2: Run** `RUN manage.py test core.tests.test_registration`. Expected: the duplicate test and the label test FAIL.
- [ ] **Step 3: Implement** `_id_number_taken`, use it in place of the exact `filter(student_id_number=...)` check, and change the label to `"ID No."` in both places. Keep `ID_NUMBER_RE` and its message.
- [ ] **Step 4: Run** the full suite. Expected: OK. `grep -rn "School ID number" --include=*.py --include=*.html --include=*.js .` (skip `.venv`) prints nothing.
- [ ] **Step 5: Commit**
  ```bash
  git add core/logic/registration.py core/logic/registration_fields.py templates/admin/user_detail.html core/tests/test_registration.py
  git commit -m "feat(id): duplicate check ignores hyphens; label is ID No."
  ```

### Task 4: Names printed given-names-first

**Files:**
- Modify: `reuse_project/registration_config.py` (the `ID_TEMPLATES["batstateu"]["name_format"]` line, about line 85, and its comments at lines 77 to 81 and 85)
- Test: `core/tests/test_idscan.py` (`MappingTests`)

**Interfaces:**
- Consumes: existing `names.parse_name(raw, name_format, ocr_confidence)`. With `"no_comma"` and no comma in the text it already splits given-names-first (`_split_given_first`). A printed comma still wins.

- [ ] **Step 1: Write the failing tests** in `MappingTests`:
  - `test_given_names_first_card`: `lines("BATANGAS STATE UNIVERSITY", "JUAN MIGUEL DELA CRUZ", "ID No. 24-12345")` gives `values == {"first_name": "Juan", "middle_name": "M", "last_name": "Dela Cruz", "student_id_number": "24-12345"}`, `extraction.name_low_confidence is True`, `extraction.name_format == "no_comma"`.
  - `test_two_first_names_and_a_middle_name`: `"ANA MARIE SANTOS REYES"` gives `Ana Marie` / `S` / `Reyes`.
  - `test_no_middle_name_printed`: `"JUAN DELA CRUZ"` gives `{"first_name": "Juan", "last_name": "Dela Cruz"}` (no `middle_name` key).
  - `test_suffix_is_taken_out`: `"JUAN MIGUEL DELA CRUZ JR."` gives suffix `"Jr"` and last name `"Dela Cruz"`.
  - `test_a_printed_comma_still_wins`: `"DELA CRUZ, JUAN M."` gives `extraction.name_format == "comma"` and last name `"Dela Cruz"`.
  - Rename and change two existing tests that assume surname-first without a comma: `test_lost_comma_keeps_surname_first_but_is_marked` becomes `test_without_a_comma_the_card_is_read_given_names_first`, using `"JUAN SANTOS DELA CRUZ"` and expecting `first Juan / middle S / last Dela Cruz` with `name_low_confidence` true; in `test_header_text_and_web_addresses_are_dropped_even_when_split` change the name line `"DELA CRUZ JUAN SANTOS"` to `"JUAN SANTOS DELA CRUZ"` with the same expected dict.
- [ ] **Step 2: Run** `RUN manage.py test core.tests.test_idscan.MappingTests`. Expected: the new and changed tests FAIL (current setting reads surname-first).
- [ ] **Step 3: Implement.** Set `"name_format": "no_comma"` and rewrite the comment to `# Juan Miguel Dela Cruz: given names first, surname last. A printed comma still wins.` Update the block comment at lines 77 to 81 to say "ID number" instead of "SR-code". Keep the `"sr-code"` label words in `labels["student_id_number"]` (harmless for other cards).
- [ ] **Step 4: Run** the full suite. If another test fails only because its input was a surname-first name without a comma, change the input to given-first (or add the comma); do not change the setting. Expected: OK.
- [ ] **Step 5: Commit**
  ```bash
  git add reuse_project/registration_config.py core/tests/test_idscan.py
  git commit -m "feat(id): read names printed given-names-first"
  ```
- [ ] **Step 6: Do O4** (real card check) and note the result in the final report.

---

## Part 2: Phone layout

### Task 5: Tables become stacked cards on phones

**Files:**
- Modify: `static/css/style.css` (inside the existing `@media (max-width: 650px)` block, about line 540)
- Modify: `static/js/shared/shell.js` (add `window.reuseLabelTables`)
- Modify: `static/js/shared/common.js:302` (`R.labelTables` delegates)

**Interfaces:**
- Produces: `window.reuseLabelTables(root = document) -> void`. Sets `td.dataset.label` (the column heading text) on every cell of every `table` inside `.tablewrap`, skipping rows whose only cell has `colspan`.
- Consumes: `R.labelTables()` is already called after the user tables render (`dashboard.js`, `requests.js`, `borrowed.js`); admin tables are server-rendered, so `shell.js` labels them once on load.

- [ ] **Step 1: Record the failing baseline** (Verification recipe, 390 px wide, user session). Open `/requests/` (with at least one request), `/borrowed/?tab=history`, `/dashboard/`, and as admin `/admin-dashboard/requests/`, `/borrowings/`, `/items/`, `/users/`. On each run via `browser_evaluate`:
  `() => ({ sideways: document.documentElement.scrollWidth > innerWidth, hiddenActions: [...document.querySelectorAll('.tablewrap td .btn, .tablewrap td button')].filter(b => b.getBoundingClientRect().right > innerWidth).length })`
  Expected before the change: `hiddenActions > 0` on `/requests/` (the View button is off-screen).
- [ ] **Step 2: Implement the labelling.** In `shell.js`, define `window.reuseLabelTables` and call it once on `DOMContentLoaded`. In `common.js`, change `R.labelTables` to `() => window.reuseLabelTables && window.reuseLabelTables()`.
- [ ] **Step 3: Implement the CSS** (all inside `@media (max-width: 650px)`):
  - `.tablewrap table, .tablewrap tbody { display: block; min-width: 0; }`
  - `.tablewrap thead` visually hidden (`position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0);`)
  - `.tablewrap tr { display: block; padding: 10px 0; border-top: 1px solid #f0edef; }`
  - `.tablewrap td { display: flex; justify-content: space-between; align-items: center; gap: 12px; border: 0; padding: 5px 13px; text-align: right; }`
  - `.tablewrap td::before { content: attr(data-label); flex-shrink: 0; text-align: left; font-size: 9px; text-transform: uppercase; letter-spacing: .45px; color: #948c93; }`
  - `.tablewrap td.empty { display: block; text-align: center; } .tablewrap td.empty::before { display: none; }`
  - `.rowactions { justify-content: flex-end; } .inline-reject input[type=text] { width: 100%; }`
- [ ] **Step 4: Re-run the Step 1 checks at 390 px.** Expected on every page: `{ sideways: false, hiddenActions: 0 }`. At 1280 px the tables look as before (header row visible). The empty row ("No requests found.") shows no label.
- [ ] **Step 5: Run** `RUN manage.py test` and `node --test jstests/`. Expected: OK.
- [ ] **Step 6: Commit**
  ```bash
  git add static/css/style.css static/js/shared/shell.js static/js/shared/common.js
  git commit -m "feat(ui): tables turn into stacked cards on phones"
  ```

### Task 6: A menu button replaces the sidebar rail on phones (decision C6)

**Files:**
- Modify: `templates/user/base_app.html` and `templates/admin/base_admin.html` (the `<header class="topbar">`, admin line 47)
- Modify: `static/css/style.css` (the `@media (max-width: 650px)` block), `static/js/shared/shell.js`

**Interfaces:**
- Consumes: the existing `setCollapsed(on)` in `shell.js` and the `#sidebar` / `#collapse` ids. `sidebar_state.js` and `jstests/sidebar.test.js` are unchanged (narrow windows already start collapsed).

- [ ] **Step 1: Record the baseline** at 390 px: the 76 px rail is visible and `.main` has `margin-left: 76px`.
- [ ] **Step 2: Add the button** as the first child of `.topbar` in both templates: `<button type="button" class="iconbutton menu-btn" id="menu" aria-controls="sidebar" aria-label="Open menu"><span class="menu-bars" aria-hidden="true"></span></button>`.
- [ ] **Step 3: CSS.** `.menu-btn { display: none; }`. Inside the 650 px block: `.menu-btn { display: inline-grid; }`, `.main { margin-left: 0; }`, `.collapsed .sidebar { transform: translateX(-100%); }` (keep the existing `position: fixed; z-index: 50`), and draw `.menu-bars` as three 16 px bars with a pseudo-element and box-shadow.
- [ ] **Step 4: JS.** In `shell.js`: clicking `#menu` calls `setCollapsed(false)`; a document click outside `#sidebar` and `#menu` while the window is narrow and the sidebar is open calls `setCollapsed(true)`.
- [ ] **Step 5: Verify at 390 px.** Sidebar not visible at load (`getBoundingClientRect().right <= 0`); `#menu` visible; clicking it shows the sidebar over the page; clicking outside or on a nav link hides it. At 1280 px: `#menu` hidden and the sidebar behaves as before. Run `node --test jstests/`. Expected: OK.
- [ ] **Step 6: Commit**
  ```bash
  git add templates/user/base_app.html templates/admin/base_admin.html static/css/style.css static/js/shared/shell.js
  git commit -m "feat(ui): menu button instead of the sidebar rail on phones"
  ```

---

## Part 3: Fewer, clearer notifications

### Task 7: Email subjects and channels per notification type

**Files:**
- Modify: `core/logic/notifications.py` (`create_notification` at line 24, `deliver_one` at line 90)
- Test: `core/tests/test_core.py` (new class `NotificationChannelTests`)

**Interfaces:**
- Produces: `CHANNELS_BY_TYPE: dict[str, tuple[str, ...]]` (module level) and `create_notification(..., channels=None)`: when `channels` is `None` use `CHANNELS_BY_TYPE.get(ntype, ALL_CHANNELS)`. Callers that pass `channels` explicitly (`accounts.py:69`, `face_login.py:265`) are unchanged. Email subject becomes `f"REUSE: {note.get_type_display()}"`.
- Policy (decision C4): `ACCOUNT_VERIFIED` and `RETURN_CONFIRMED` → `("web",)`; `REQUEST_REJECTED`, `RESERVATION_CANCELED`, `SIGN_IN_ALERT` → `("web", "email")`; every other type → all three.

- [ ] **Step 1: Write the failing tests** in `NotificationChannelTests(TestCase)`:
  - `test_return_confirmation_is_web_only`: `create_notification(user, NotificationType.RETURN_CONFIRMED, "x")` leaves exactly the channels `{"web"}` in `Delivery`.
  - `test_rejection_goes_to_web_and_email_only`: channels `{"web", "email"}`.
  - `test_approval_keeps_all_three_channels`.
  - `test_email_subject_names_the_notification`: create a `REQUEST_APPROVED` notification inside `self.captureOnCommitCallbacks(execute=True)`; `mail.outbox[-1].subject == "REUSE: Request approved"`.
- [ ] **Step 2: Run** `RUN manage.py test core.tests.test_core.NotificationChannelTests`. Expected: FAIL.
- [ ] **Step 3: Implement** as specified. Then `grep -rn "REUSE notification" core/tests` and update any test that expects the old subject.
- [ ] **Step 4: Run** the full suite. Existing tests that count three deliveries for a rejection or return must be updated to the policy above. Expected: OK.
- [ ] **Step 5: Commit**
  ```bash
  git add core/logic/notifications.py core/tests/test_core.py
  git commit -m "feat(notify): one subject per notification type; fewer channels where they add nothing"
  ```

### Task 8: Notification settings on the profile page

**Files:**
- Modify: `core/api/auth.py` (add `preferences`), `core/urls.py` (next to `api/me/`), `core/api/serializers.py` (`user_dict`)
- Modify: `templates/user/profile.html`, `static/js/user/profile.js`
- Test: `core/tests/test_core.py`

**Interfaces:**
- Produces: `PATCH /api/me/preferences/` with body `{"notify_email": bool, "notify_sms": bool}`. Success: `200 {"ok": true, "user": {...}}`. Either value missing or not a real boolean: `400` with message `"Choose on or off for each notification type."`. `user_dict` gains `notify_email` and `notify_sms`. The model fields already exist; `deliver_one` already skips channels that are off.

- [ ] **Step 1: Write the failing tests:**
  - `test_user_can_turn_email_and_sms_off`: PATCH both `false`; `User` row updated; response `user["notify_email"] is False`.
  - `test_preferences_reject_non_booleans`: `{"notify_email": "no", "notify_sms": true}` gives 400 and the exact message.
  - `test_preferences_need_login`: anonymous PATCH gives 401.
  - `test_turned_off_channels_are_skipped`: after turning both off, approving a request inside `self.captureOnCommitCallbacks(execute=True)` records the email and SMS `Delivery` rows as `skipped`, and the web notification still exists.
- [ ] **Step 2: Run** them. Expected: FAIL (404 route).
- [ ] **Step 3: Implement** `preferences` with `@api_view(["PATCH"])`, route `path("api/me/preferences/", api_auth.preferences)`, and the two serializer keys.
- [ ] **Step 4: UI.** In `profile.html` add a "Notifications" `formcard` with two checkboxes: "Email me about my requests and returns" and "Text me about approvals, due dates and overdue items". In `profile.js`, on change send both current values with `R.api.patch("/api/me/preferences/", ...)`, then `R.toast("Saved.", "success")`, or `R.toast(res.message, "error")` and revert the checkbox. Note under the boxes: "Notifications on the website are always kept."
- [ ] **Step 5: Verify in the browser** (390 px and 1280 px): both boxes reflect saved values after a reload.
- [ ] **Step 6: Run** the full suite. Expected: OK.
- [ ] **Step 7: Commit**
  ```bash
  git add core/api/auth.py core/urls.py core/api/serializers.py templates/user/profile.html static/js/user/profile.js core/tests/test_core.py
  git commit -m "feat(profile): choose email and SMS notifications"
  ```

### Task 9: Plain wording fixes

**Files:**
- Modify: `core/api/auth.py:24` (`INVALID_CODE`), `core/logic/accounts.py:92`, `static/js/auth/auth.js:42`, `static/js/shared/items-ui.js:88`
- Test: `core/tests/test_core.py` (the assertions at about lines 137, 157 and 180)

**Interfaces:** none new; message text changes only.

- [ ] **Step 1: Change the three expected strings** at lines 137, 157 and 180 to the new `INVALID_CODE` text and add `test_find_user_error_names_both_ways_to_sign_in`: `accounts.find_user("abc")[2] == "Enter your school email, or your mobile number in +63 format."`.
- [ ] **Step 2: Run** `RUN manage.py test core.tests.test_core`. Expected: FAIL.
- [ ] **Step 3: Implement the text.**
  - `INVALID_CODE = "That code isn't right, or it has expired."` (used for both the sign-in code and the reset code).
  - Identifier error (server and `auth.js:42`): `"Enter your school email, or your mobile number in +63 format."`
  - "Notification Enabled" pop-up in `items-ui.js`: `"We'll let you know when this item becomes available."` (drop the promise of email, mobile and web channels).
- [ ] **Step 4: Run** the full suite. Expected: OK.
- [ ] **Step 5: Commit**
  ```bash
  git add core/api/auth.py core/logic/accounts.py static/js/auth/auth.js static/js/shared/items-ui.js core/tests/test_core.py
  git commit -m "fix(copy): code and identifier messages say what they mean"
  ```

---

## Part 4: Booking rules (do not start before Q1 is answered)

### Task 10: Limits on how far ahead, how long, and closed days

**Files:**
- Modify: `reuse_project/settings.py` (booking rules near `OFFICE_OPENS`, about line 281)
- Modify: `core/logic/borrowing.py` (`validate_request_payload`, line 87)
- Modify: `core/pages/user.py` (`_app_page`, the `borrow_rules` dict at line 62)
- Modify: `static/js/shared/slots.js`, `static/js/shared/items-ui.js` (`openRequestForm`, lines 98 to 173)
- Test: `core/tests/test_core.py`, `jstests/slots.test.js`

**Interfaces:**
- Produces settings: `MAX_ADVANCE_DAYS = 14`, `MAX_BORROW_DAYS = 7`, `CLOSED_WEEKDAYS = (6,)` (Python weekday numbers, Monday is 0, so 6 is Sunday), `CLOSED_DATES = ()` (ISO strings such as `"2026-12-25"`). Right after these definitions add `if "test" in sys.argv: CLOSED_WEEKDAYS = ()` so older tests do not depend on the weekday they run on (the helper `schedule()` starts tomorrow at 09:00).
- Produces in the page JSON `borrow-rules`: `max_advance_days`, `max_borrow_days`, `closed_weekdays` (converted with `(d + 1) % 7` because JavaScript counts Sunday as 0), `closed_dates`.
- Produces `REUSE.slots.isClosed(rules, day) -> bool`; `REUSE.slots.list` returns `[]` for a closed day.
- Exact messages (set with `errors.setdefault`, so an earlier hours error is not overwritten): closed weekday `"We're closed on {Weekday}s."` (for example `We're closed on Sundays.`), listed holiday `"We're closed on that date."` (both on `borrow_date` and `return_date` as that date applies); too far ahead on `borrow_date`: `f"Pickups can be booked up to {MAX_ADVANCE_DAYS} days ahead."`; too long on `return_date`: `f"Items can be kept for at most {MAX_BORROW_DAYS} days."`. The local date of `borrow_at` may be at most today plus `MAX_ADVANCE_DAYS`; the loan `return_at - borrow_at` may be at most `MAX_BORROW_DAYS` days.

- [ ] **Step 1: Write the failing Python tests** (`@override_settings(CLOSED_WEEKDAYS=(6,), CLOSED_DATES=(), MAX_ADVANCE_DAYS=14, MAX_BORROW_DAYS=7)` unless stated; add a helper `schedule_on(day, hours=3)` beside `schedule()`):
  - `test_closed_weekday_is_refused_for_pickup_and_return`: pickup on the next Sunday gives 400 with `errors["borrow_date"] == "We're closed on Sundays."`; Saturday pickup with a Sunday return gives `errors["return_date"]`.
  - `test_listed_holiday_is_refused`: `CLOSED_DATES=(<a weekday>,)` gives `"We're closed on that date."`.
  - `test_pickup_beyond_the_advance_window_is_refused` (15 days ahead) and `test_pickup_on_the_last_allowed_day_is_accepted` (14 days ahead, `CLOSED_WEEKDAYS=()`).
  - `test_loan_longer_than_the_limit_is_refused` (8 days) and `test_loan_of_exactly_the_limit_is_accepted` (7 days).
- [ ] **Step 2: Write the failing JS tests** in `jstests/slots.test.js`: `a closed weekday has no slots` (rules with `closed_weekdays: [0]`, day `"2026-12-06"`, a Sunday, gives `[]`); `a listed holiday has no slots` (`closed_dates: ["2026-12-25"]`); `rules without closed days behave as before`.
- [ ] **Step 3: Run** `RUN manage.py test core.tests.test_core` and `node --test jstests/`. Expected: new tests FAIL.
- [ ] **Step 4: Implement** the settings, the `validate_request_payload` checks (use `timezone.localtime(borrow_at).date()` and `weekday()`; place them after the existing office-hours checks and before the reason checks, because the existing checks assign `errors[...]` directly and would overwrite them), the `borrow_rules` additions, and `slots.js`: `isClosed` (`new Date(`${day}T00:00`).getDay()` against `closed_weekdays`, plus `closed_dates` membership), and `list` returning `[]` when closed.
- [ ] **Step 5: Implement the form** in `items-ui.js`: set `max` on the borrow date input to today plus `max_advance_days` and on the return date input to the chosen borrow date plus `max_borrow_days` (inside `refresh`); in `fill`, when a day is chosen but there are no slots, render a single disabled option `"Closed that day"`.
- [ ] **Step 6: Run** the full suite and `node --test jstests/`. Expected: OK.
- [ ] **Step 7: Verify in the browser** (Verification recipe): the date picker stops at day 14; picking a Sunday shows "Closed that day" in both time lists; submitting a hand-edited request is refused with the messages above.
- [ ] **Step 8: Commit**
  ```bash
  git add reuse_project/settings.py core/logic/borrowing.py core/pages/user.py static/js/shared/slots.js static/js/shared/items-ui.js core/tests/test_core.py jstests/slots.test.js
  git commit -m "feat(booking): limits on how far ahead, how long, and closed days"
  ```

### Task 11: "Notify me" can be turned off; the card shows "Pending"; waiting notice

**Files:**
- Modify: `core/api/data.py:79` (`item_subscribe`)
- Modify: `static/js/user/browse.js` (`primaryAction`, lines 25 to 34, and the click handler), `static/js/shared/items-ui.js` (`openItem` actions, lines 44 to 53 and 77 to 93; `openRequestDetails`)
- Test: `core/tests/test_core.py` (next to `AvailabilityNotificationTests`, about line 371)

**Interfaces:**
- Produces: `DELETE /api/items/<id>/subscribe/` returns `200 {"ok": true, "message": "Notification turned off."}`. It is idempotent and returns 404 `"Item not found."` for an unknown or archived item, like POST. The decorator becomes `@api_view(["POST", "DELETE"])`. Only an un-notified subscription is removed.

- [ ] **Step 1: Write the failing tests:**
  - `test_subscriber_can_turn_the_alert_off`: item under repair, POST subscribe, DELETE gives 200, `GET /api/items/<id>/` shows `subscribed` false; a second DELETE also gives 200.
  - `test_turned_off_alert_is_not_sent_when_the_item_returns`: subscribe, delete, then repair quantity to 0 using the same call sequence as the existing `test_only_subscribers_are_notified_once`; the user gets no `ITEM_AVAILABLE` notification.
- [ ] **Step 2: Run** them. Expected: FAIL (405).
- [ ] **Step 3: Implement the endpoint.**
- [ ] **Step 4: Implement the UI, exact behavior.**
  - Browse card main button: if `i.pending_request_id` then "Pending" (also when the item is unavailable); else if available "Request"; else if `i.subscribed` a secondary button "Turn off alert" (`data-act="unnotify"`, sends DELETE then reloads the list); else "Notify me".
  - Item pop-up: when subscribed show "Turn Off Notification" instead of the disabled "Notification On".
  - Request details pop-up: for a pending request whose item is not available show a `notice notice-info`: `"Waiting for a free unit. Every unit of this item is reserved or out right now, so an administrator can approve this once one comes back."`
- [ ] **Step 5: Verify in the browser:** subscribing then turning off flips the button back; a pending request on an item that becomes unavailable still shows "Pending".
- [ ] **Step 6: Run** the full suite. Expected: OK.
- [ ] **Step 7: Commit**
  ```bash
  git add core/api/data.py static/js/user/browse.js static/js/shared/items-ui.js core/tests/test_core.py
  git commit -m "feat(items): turn off Notify me; Pending stays visible; waiting notice"
  ```

---

## Part 5: Face-login pilot support

### Task 12: `face_pilot_report` and the pilot protocol

**Files:**
- Create: `core/management/commands/face_pilot_report.py`, `core/tests/test_face_pilot_report.py`, `docs/FACE_LOGIN_PILOT.md`

**Interfaces:**
- Produces: `python manage.py face_pilot_report [--days N]` (default 14). Output lines, in this order: `Window: last {N} days`, `Face scans: {n}`, `Matched: {k} ({pct}%)`, then one line `{outcome}: {n}` for each non-success outcome that occurred, `People who scanned: {n}`, `People who needed the email code: {n}`, `Median similarity (matched): {x.xx}` and `Median similarity (no match): {x.xx}` (each line omitted when there is no data). Reads `VerificationRecord` (kinds `face_login` and `email_code`, outcome `success` and the rest); writes nothing.

- [ ] **Step 1: Write the failing test** `test_report_counts_scans_outcomes_and_fallback`: create two users and records (user 1: 3 `face_login` successes with similarities 0.5, 0.6, 0.7; user 2: 1 `face_login` `no_match` at 0.2 and 1 `email_code` success; plus one record older than the window). Run the command with `stdout=StringIO()` and assert the output contains `Face scans: 4`, `Matched: 3 (75%)`, `no_match: 1`, `People who scanned: 2`, `People who needed the email code: 1`, `Median similarity (matched): 0.60`, and that the old record is not counted.
- [ ] **Step 2: Run** `RUN manage.py test core.tests.test_face_pilot_report`. Expected: FAIL (command missing).
- [ ] **Step 3: Implement the command** (`BaseCommand`, `--days` integer argument, medians with `statistics.median`).
- [ ] **Step 4: Write `docs/FACE_LOGIN_PILOT.md`** with these headings and content: Who (20 to 30 volunteers on their own phones; mix of lighting, glasses, camera quality), What each person does (register with their own ID, log in 5 times on different days), What we record (`face_pilot_report`), Targets (proposals, change freely: at least 90% of volunteers pass within two scans; at least 5 deliberate wrong-person attempts, none accepted), What to do with the results (if too many right people are rejected, review the ID photo quality and the camera prompts before touching `FACE_MATCH_THRESHOLD`; never lower it without repeating the wrong-person attempts), and a warning that the email-code fallback only works while email has quota (O2).
- [ ] **Step 5: Run** the new test, then the full suite. Expected: OK.
- [ ] **Step 6: Commit**
  ```bash
  git add core/management/commands/face_pilot_report.py core/tests/test_face_pilot_report.py docs/FACE_LOGIN_PILOT.md
  git commit -m "feat(pilot): report for the face-login pilot, and the protocol"
  ```

---

## Part 6: Docs and final check

### Task 13: Docs, README and a full walk-through

**Files:**
- Modify: `README.md` (test count at "Tests", the ID and notification descriptions, a "Booking rules" paragraph), `docs/REGISTRATION_AND_FACE_LOGIN.md` (decision 10 and the ID-reading section), comment in `core/idscan/mapping.py` docstring (say "ID number", not "SR-code")

- [ ] **Step 1: Update the docs.**
  - README "Tests": replace "142 tests" with the real count from `RUN manage.py test`, and the jstests count from `node --test jstests/`.
  - Add a short "Booking rules" paragraph naming the four settings from Task 10 and their defaults.
  - In `REGISTRATION_AND_FACE_LOGIN.md` decision 10 replace "On a comma-format card where OCR loses the comma, the surname is still taken from the front" with "Cards print given names first (template `no_comma`); a printed comma still wins." Add one paragraph saying the ID number is taken exactly as printed after "ID No." (C3).
- [ ] **Step 2: Run the final checks:** `RUN manage.py check`, `RUN manage.py makemigrations --check` (expected: no changes), `RUN manage.py test` (expected: OK), `node --test jstests/` (expected: OK).
- [ ] **Step 3: Click through the whole user flow** on the throwaway database at 1280 px and 390 px: log in, browse, request (including a closed day and an over-long loan), view the request, turn Notify me on and off, change notification settings, view the history. The browser console shows no errors and no failed `/static/` request.
- [ ] **Step 4: Clean up** the throwaway database and the server (see the recipe), and confirm `git status` shows only intended files.
- [ ] **Step 5: Commit**
  ```bash
  git add README.md docs/REGISTRATION_AND_FACE_LOGIN.md core/idscan/mapping.py
  git commit -m "docs: ID reading, booking rules, test counts"
  ```

---

## Verification recipe (throwaway database)

Based on the final task of `docs/superpowers/plans/2026-11-25-layered-folder-structure.md`. Use `RUN` as defined above and never touch the `reuse` database.

1. Create the database: `RUN manage.py shell -c "from django.db import connection; connection.cursor().execute('CREATE DATABASE reuse_userside_check')"`.
2. Set `export DB_NAME=reuse_userside_check ID_BUCKET= DJANGO_DEBUG=1 DJANGO_ALLOWED_HOSTS=127.0.0.1,localhost PYTHONUNBUFFERED=1`, then `RUN manage.py migrate -v 0`, `RUN manage.py seed_demo`, and `REUSE_ADMIN_PASSWORD=Check@12345 RUN manage.py create_reuse_admin` (creates `admin@reuse.com`; log in at `/login/` with `Check@12345`, no face scan, to see the admin pages).
3. Start `RUN manage.py runserver 127.0.0.1:8765 --noreload` in the background, logging to a file in the scratchpad. Wait for `Starting development server`.
4. A logged-in user session without the camera: in `RUN manage.py shell`, build a `SessionStore` with `_auth_user_id`, `_auth_user_backend="django.contrib.auth.backends.ModelBackend"` and `_auth_user_hash=user.get_session_auth_hash()` for `demo@g.batstate-u.edu.ph`, save it, and set the printed key as the `sessionid` cookie in the browser.
5. Use the browser tool at 1280 px and 390 px. Do not upload any photo.
6. Read the server log: `grep -nE "Traceback| 500 | 404 " <log>` prints nothing.
7. Stop the server, then drop the database with the Step 2 variables unset: `RUN manage.py shell -c "from django.db import connection; connection.cursor().execute('DROP DATABASE reuse_userside_check')"`. Delete any `.playwright-mcp/` folder the browser tool left in the project.

## Not planned (on purpose)

- Booking by date (checking stock per date instead of "right now"): needs a redesign of how stock is held. Task 10's limits reduce the damage of long approvals; revisit with real usage.
- Renewals or extensions, a QR or pickup code, a damage-report form, a help page, mobile-number verification, paging of long lists: real gaps from the review, but each is its own project and none blocks a first pilot. Mobile numbers are not verified, so texts can reach a wrong number; Q3 lets you switch SMS off by default.
- Automatically declining the other pending requests when the last unit is approved: it would wrongly decline requests that could be approved if that reservation is canceled. Task 11's waiting notice is used instead.
- The dashboard counting "items to return" and "active borrowings" twice, and returns being allowed until 5:00 PM while pickups stop at 4:30 PM (the code treats this as intended): left as is.
- "This item could not be found." when editing a request: only reachable in a race, because archiving an item already declines its pending requests.
