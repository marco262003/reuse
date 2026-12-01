# REUSE – user side (Django + HTML/CSS/JS)

Frontend pages are plain HTML templates + CSS + vanilla JavaScript. The JavaScript talks to a
JSON API built with Django views. The same `core/logic/borrowing.py` rules power the user pages **and**
the Django admin site, so there is only one inventory and one set of transaction statuses.

## Run it

```bash
python3 -m venv .venv               # Windows: python -m venv .venv
source .venv/bin/activate           # Windows (PowerShell): .\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt # on a production server: requirements.txt
cp .env.example .env               # Windows: copy .env.example .env
                                   # then set DB_PASSWORD and DJANGO_SECRET_KEY in .env

python manage.py check
python manage.py migrate            # creates application tables
python manage.py fetch_face_models  # downloads the two face model files (about 39 MB), once
python manage.py test
python manage.py create_reuse_admin # set REUSE_ADMIN_PASSWORD in .env first; creates admin@reuse.com only if absent
python manage.py runserver
```

Open http://127.0.0.1:8000/ . The custom staff dashboard is at `/admin-dashboard/`; the Django built-in admin is also available at `/admin/` (it uses the same REUSE login, password and face scan).
Without email configuration (see [Sending email](#sending-email)), verification links, reset codes and sign-in codes print in the terminal running `runserver`. For PostgreSQL setup commands, follow `docs/POSTGRES_SETUP.md`. Demo sample records are optional and can be created with `python manage.py seed_demo`.

`runserver` is the only command you need. During development it also holds uploaded ID photos itself, in memory, so there is no second server to start.

### Sharing it through ngrok

Turn debug mode off whenever the site is reachable from the internet, so a server error never shows a debug page to a visitor. Add your ngrok address to `DJANGO_ALLOWED_HOSTS`, `DJANGO_CSRF_TRUSTED_ORIGINS` and `SITE_URL` in `.env`, then run:

```bash
DJANGO_DEBUG=0 DJANGO_SERVE_MEDIA=1 DJANGO_BEHIND_PROXY=1 python manage.py runserver --insecure 127.0.0.1:8000
ngrok http --url=<your-ngrok-address> 8000
```

`--insecure` lets `runserver` serve the CSS and JavaScript with debug off, and `DJANGO_SERVE_MEDIA=1` serves the uploaded item and profile photos. `DJANGO_BEHIND_PROXY=1` takes each visitor's real address from ngrok, so a stranger's failed logins lock out only the stranger; leave it off when there is no proxy in front. With debug off the session cookie is sent over HTTPS only, so open the site through the `https://` ngrok address, not `http://127.0.0.1:8000`. Errors still print in the terminal. This is for demos only; a real server serves static and media files from the web server.

## Try the whole flow

1. Register a community user: upload a photo of a school ID, check the details read from it, fill in the rest, review, and create the account. Then open the verification link printed in the development terminal (or delivered through configured SMTP). Alternatively, run `python manage.py seed_demo` to add sample data; the first time the demo account logs in, it is sent a sign-in code by email (printed in the development terminal), and after the code it is asked for a school ID. An account with no face on file always gets the code first, so a password alone can never add a face.
2. Log in as the community user: email and password, then the face scan (look straight, turn your head as asked). Then Browse Items → request an item (the "Wireless Presenter" is under repair: try **Notify When Available**).
3. Log in as the administrator → the app opens the custom `/admin-dashboard/` dashboard. Open **Borrowing Requests** and approve the request.
   The user now sees *Approved / Reserved*, the available quantity drops, and a notification appears.
4. On the approved request, choose **Confirm Pickup** → a Borrowing ID is created; it shows under the *Active* tab of *Borrowed Items*.
5. Open **Return Management** → choose the returned item's condition → **Confirm**. Stock is restored and the user is notified.
6. On **Manage Items**, adjust the units under repair to 0 → subscribed users receive one availability notification. Pending requests can be rejected by entering a rejection reason.

## Folder map

```
manage.py
docs/                 POSTGRES_SETUP.md, DESIGN_INTEGRATION.md, REGISTRATION_AND_FACE_LOGIN.md
reuse_project/        FRAMEWORK SETTINGS: settings.py, urls.py, wsgi.py,
                      registration_config.py (every tunable value for ID sign-up and face login)
templates/            DESIGN: auth/ (login, sign-up, password reset), user/ (borrower pages),
                      admin/ (staff dashboard), partials/
static/               DESIGN: css/style.css, img/, fonts/,
                      js/shared/ js/auth/ js/user/ js/admin/
core/
  apps.py, admin.py, urls.py   FRAMEWORK: Django setup, Django admin actions, every route
  storage.py                   FRAMEWORK: CSS/JS URLs that change when the file changes
  migrations/                  DATABASE: history of table changes
  models/                      DATABASE: accounts, inventory, borrowing, notifications, registration, audit
  logic/                       LOGIC: every rule; both the user and staff sides call these
    borrowing.py               requests, approvals, pickups, returns, stock
    accounts.py                email verification, password reset/change, staff actions on accounts
    registration.py, registration_fields.py   ID-first sign-up
    face_login.py              pending sign-in, face scan, email-code fallback
    notifications.py           web + email + SMS delivery, tracked per channel
    analytics.py, names.py, validators.py, security.py
  api/                         API: the JSON endpoints the JavaScript calls
                               (responses, auth, data, registration, serializers)
  pages/                       WEB PAGES: user.py (borrower pages), staff.py (staff dashboard)
  integrations/                OUTSIDE SERVICES: aws_s3.py (+ aws_s3_local.py stand-in), email_emailjs.py, sms_textbee.py
  idscan/                      ID READING AND FACE MATCHING: preprocess, ocr, mapping, faces, liveness
  management/commands/         SCHEDULED JOBS AND ADMIN COMMANDS
  tests/                       all tests, plus the stand-ins in testing.py
jstests/              tests for static/js/auth/autofill.js and static/js/shared/slots.js (node --test jstests)
idscan_models/        the downloaded face model files (not in git)
```

## Admin interface

Staff administrators who sign in through the main login page are sent to the custom `/admin-dashboard/` interface. Staff can also borrow: **User View** in the admin top bar opens the borrower pages and **Admin View** returns. An administrator never approves, rejects, hands over or checks in their own request; another administrator has to. Only a superuser can edit, deactivate, delete or reset the face login of a staff account. It includes the dashboard, inventory management, request approval/rejection and pickup, return confirmation, user activation/deactivation, and system alerts. `/admin/` remains available for Django's built-in admin tools.

## Registration with a school ID, and face login

**Read the known limits in `docs/REGISTRATION_AND_FACE_LOGIN.md` before relying on this.** It has not been tried on real school ID cards or with a real person in front of a camera.

### How it works

- **Sign-up** has three steps. First a photo of the school ID (JPG, PNG or PDF; the back is optional). REUSE reads the text on it, fills in only the fields that come from the ID, and makes a face template from the ID portrait. The person then types the rest (school email, mobile number, user type, password), reviews everything, and creates the account. Every field stays editable, and what the person typed always wins over what was read.
- **Log in** is email and password, then a face scan. The camera step asks the person to look straight and turn their head, which a still photo cannot do. The live face is matched against the template on the server.
- **When the face scan can't be used:** after 3 failed scans, or when the camera doesn't work, a one-time code is sent to the school email. The account owner gets a notification whenever a code was used instead of a face scan.
- **What is stored:** an encrypted face template (a list of numbers, not a photo), the details the person confirmed, and a log of checks. The ID image is deleted once the account exists. Camera pictures are never stored.

### The services, and where the files go

OCR and face matching run inside Django, so there is nothing extra to start for them. The first ID read after the server starts takes a few seconds longer while the models load.

Uploaded ID photos go straight from the browser to object storage. During development `runserver` starts an in-memory stand-in for it by itself (on port 9000, inside the same process) the first time an ID is uploaded; it forgets the files when the server stops or reloads. It never runs with `DEBUG` off or when `ID_BUCKET` is set. The browser is told to upload to `http://127.0.0.1:9000`, so the stand-in only works from a browser on the same computer: a phone or another device (for example through ngrok or a tunnel) gets "We couldn't upload the file" even though the server logs `200` for `/api/registration/upload-id/`. To test from other devices, use real storage. For real storage, set these in `.env`:

```
ID_BUCKET=your-bucket-name
S3_ENDPOINT_URL=            # empty for Amazon S3; the service's address for any other S3-compatible storage
AWS_REGION=ap-southeast-1
AWS_ACCESS_KEY_ID=...
AWS_SECRET_ACCESS_KEY=...
FACE_TEMPLATE_KEY=...       # python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Setting up the bucket (Amazon S3):

- **Region:** create the bucket in the region set in `AWS_REGION`. The browser is given the bucket's regional address (`<bucket>.s3.<region>.amazonaws.com`), set in `core/integrations/aws_s3.py`. AWS's global address answers a new bucket's uploads with a `307` redirect for hours, which the browser upload can't rely on.
- **Privacy:** keep **Block all public access** on. Files are read by the server with the access key, never through public links.
- **Cleanup:** add a lifecycle rule that expires everything under `pending/` after 1 day. It is the backstop for unfinished sign-ups.
- **Access key:** give it only this bucket. `s3:ListBucket` is needed as well as get, put and delete: without it S3 answers "access denied" instead of "not found" for a missing file, and the person sees "storage unavailable" instead of being asked to upload their ID.

```json
{
  "Version": "2012-10-17",
  "Statement": [
    { "Effect": "Allow", "Action": ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"], "Resource": "arn:aws:s3:::your-bucket-name/*" },
    { "Effect": "Allow", "Action": "s3:ListBucket", "Resource": "arn:aws:s3:::your-bucket-name" }
  ]
}
```

No CORS rule is needed: the browser sends the file in `no-cors` mode, and the server checks that it arrived.

Tested against a real Amazon S3 bucket in `ap-southeast-1`: the browser-style upload, reading the file back, moving and deleting it, a missing file reported as not found, files not publicly readable, and S3 itself refusing a changed file type, an empty file, or a different key than the one signed. Restart `runserver` after changing these values; `.env` is read only at startup.

### Sending email

REUSE uses the first email method configured in `.env`:

1. **EmailJS** (`EMAILJS_SERVICE_ID` set): sends over HTTPS with the email account connected in EmailJS, such as a Gmail account. `core/integrations/email_emailjs.py`.
2. **SMTP** (`EMAIL_HOST` set).
3. None of these: emails print in the terminal running `runserver`.

Every email (verification links, sign-in codes, reset codes, notifications, the "set your password" email from an administrator) goes through the same method.

**Setting up EmailJS:**

- **Email Services → Add New Service → Gmail**, then connect the account the emails should come from. A school Google account may refuse to connect if the school blocks third-party apps; a dedicated Gmail account works.
- **One template** for all emails: Subject `{{subject}}`, To Email `{{to_email}}`, From Name `REUSE`, From Email "Use Default Email Address", and this content (the style keeps the message's line breaks):

  ```html
  <div style="white-space: pre-line;">{{message}}</div>
  ```

- **Account → Security:** turn on "Allow EmailJS API for non-browser applications" (without it every email is refused with `403`) and "Use Private Key".
- **`.env`:**

  ```
  EMAILJS_SERVICE_ID=service_...
  EMAILJS_TEMPLATE_ID=template_...
  EMAILJS_PUBLIC_KEY=...
  EMAILJS_PRIVATE_KEY=...      # secret
  ```

Notes:

- Django calls EmailJS from the server with the private key. Never send these emails from the browser: the codes and links would be visible in the page before they are sent.
- Emails come from the connected account, so `DEFAULT_FROM_EMAIL` is not used.
- EmailJS accepts one request per second; the backend spaces its calls. The free plan has a monthly quota (see **Account → Usage**), and every test email counts.
- EmailJS sits behind Cloudflare, which answers Python's default User-Agent with `error code: 1010`; the backend sends its own.
- If the connected Google account's password changes or its access is removed, sending stops until the service is reconnected.
- Why not the others: Gmail's SMTP server refused logins from the development network. Mailjet was tried first and removed: it suspends accounts that send as a domain they can't authenticate (such as the school's `g.batstate-u.edu.ph`).

Tested with a real EmailJS service: an email sent through Django's `send_mail` was accepted by EmailJS. Restart `runserver` after changing these values.

### Borrowing housekeeping

`python manage.py process_due_notifications` (run it every 10-15 minutes) also closes stale requests: a pending request nobody reviewed expires (is declined, and the borrower is told) once its borrow time has passed, and a reservation nobody picked up is canceled `PICKUP_GRACE_HOURS` after its borrow time (24 by default, in `settings.py`) so its units go back into stock. A pending request past its borrow time can't be approved. Approval checks stock for the requested dates (overlapping reservations and loans still out), refuses borrowers with an overdue item, and enforces `MAX_BORROW_DAYS` when it is set. Deactivating an account cancels its pending requests and releases its reservations. Archived items and deactivated accounts can't be approved or picked up.

### Settings

Every tunable value is in `reuse_project/registration_config.py`: the face-match threshold, how many scans may fail, allowed file types and sizes, how long sessions and sign-ups last, the liveness thresholds, and the school ID template with its name format. REUSE uses server-side sessions in an HttpOnly cookie, so the session length there stands in for a token expiry.

### Swapping the OCR or face engine

Each engine is a small class named in the settings:

- **OCR:** a class with a `name` and `read(image)` that returns `Line(text, confidence, box)` objects, top to bottom. Point `OCR_PROVIDER` at it. See `RapidOCRProvider` in `core/idscan/ocr.py`.
- **Faces:** a class with a `name`, `detect(image)` that returns `Face` objects (largest first) and `template(image, face)` that returns a unit-length list of numbers. Point `FACE_PROVIDER` at it. See `OpenCVFaceProvider` in `core/idscan/faces.py`.

Stored templates only work with the engine that made them. After changing `FACE_PROVIDER`, each person is asked for their school ID again at their next login. A new engine needs its own `FACE_MATCH_THRESHOLD`.

To fit another school's card, add an entry to `ID_TEMPLATES` with its name format (`comma`, `no_comma` or `auto`), the pattern of its ID number, and the label words printed on it.

### Accounts that have no face on file

Accounts created before this feature, accounts an administrator adds, and the `seed_demo` account are asked for a school ID the first time they log in, then do the face scan. Superusers, such as the administrator created from the command line, sign in with their password alone: no face scan, school ID or email code. Give them a strong password, since the login page is public behind ngrok. Staff accounts that are not superusers do the face scan like everyone else. An administrator can reset someone's face login from **User Management → Manage**, which makes them add their ID again.

### Tests

```bash
python manage.py test        # 142 tests
node --test jstests/         # 8 tests for the autofill rules (needs Node.js; optional)
```

The tests replace storage, OCR and the face engine with stand-ins, so they run without the model files or a network. They show that the rules work; they don't show that real cards are read or that real faces match.

## Before real users touch it

- **Face login and ID reading:** try them on real school IDs and real cameras first. Adjust `FACE_MATCH_THRESHOLD` and the ID template in `registration_config.py` to what you see. Until then, nobody knows how often the right person is rejected.
- **Camera needs HTTPS:** browsers only allow the camera on HTTPS pages (or on `localhost`).
- **Storage and keys:** use a private bucket with the lifecycle rule described above, and set `FACE_TEMPLATE_KEY`. Changing that key, or `DJANGO_SECRET_KEY` when no key is set, makes everyone add their ID again.
- **Server size:** the OCR and face models need a server that keeps a process running with about 2 GB of memory. Reading one ID took 3 to 10 seconds on a 4-core PC.
- **Rate limiting:** the ID upload and reading endpoints are open to visitors, because nobody has an account yet when they sign up. They are limited per sign-up and per network address, but put a rate limiter or web application firewall in front for a public site.
- **Privacy:** face templates and school IDs are sensitive personal data under the Data Privacy Act of 2012 (RA 10173). Have your data protection officer review this before real users register.
- **Reminders:** schedule `python manage.py process_due_notifications` every 5 minutes
  (cron on Linux, Task Scheduler on Windows). It creates *due soon* notifications, the overdue warning 30 minutes after the due time and the borrowing-block notice at 1 hour (once each), retries failed email/SMS, and removes sign-ups that were never finished.
  The block itself is checked when a request is made, so it starts on time even if the job runs late. On Windows (replace the paths):
  `schtasks /Create /SC MINUTE /MO 5 /TN "REUSE due notifications" /RU SYSTEM /TR "C:\path\to\reuse\.venv\Scripts\python.exe C:\path\to\reuse\manage.py process_due_notifications"`
  (`/RU SYSTEM` keeps it running when nobody is logged on; run the command from an administrator prompt.)
- **Database:** use PostgreSQL (`DB_ENGINE=postgres`, plus `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`).
  The code locks inventory rows while reserving, but SQLite ignores row locks.
- **Environment variables:** `DJANGO_SECRET_KEY`, `DJANGO_DEBUG=0`, `DJANGO_ALLOWED_HOSTS`, `SITE_URL` (used in verification links),
  the `EMAILJS_*` values (or `EMAIL_HOST` / `EMAIL_HOST_USER` / `EMAIL_HOST_PASSWORD`) for real email (see [Sending email](#sending-email)), `TEXTBEE_API_KEY` for SMS.
  Without `TEXTBEE_API_KEY`, SMS deliveries are recorded as *skipped* – never as sent.
- **HTTPS:** with `DJANGO_DEBUG=0` the session and CSRF cookies become HTTPS-only.
- **Cache:** login throttling and the ID-reading limits use Django's cache. With several server processes, switch `CACHES` to Redis/Memcached.
- **Static files:** run `python manage.py collectstatic` and serve them with WhiteNoise or your web server.

## Choices I made where the mockup and requirements differ

- The request form uses the **Reason for Borrowing** dropdown from the requirements (with a required text box for *Other*) instead of the mockup's single "Purpose" box; the optional box is *Additional details*.
- The mockup's separate Items to Return page is merged into **Borrowed Items** because both listed the same items; `/returns/` redirects there.
  Active items show the time left, highlighted once the deadline is within `DUE_SOON_HOURS` (24, in `settings.py`), the same window as the *due soon* **notification**.
- The mockup's **Borrowed Items** page lists a *Canceled* card in history. Canceled reservations (approved, then canceled before pickup) appear in the *History* tab.
- The login error is the same for an unknown email and a wrong password, so it doesn't reveal whether an email is registered. The password reset message still does, as the original requirements asked.
  I added attempt limits (10 failed logins per 15 minutes, 5 code guesses, 60-second resend, 5 codes per hour) to limit abuse.
- Mobile numbers are stored as `+639XXXXXXXXX` and must be unique (needed so a reset by number finds one account).
- Names are stored as separate first, middle, last and suffix fields. First and last are required; the middle name and suffix are optional.
- Availability is checked against the **current** available quantity (as in the requirements), not against overlapping future dates.
- Profile pictures show a default avatar; uploading photos is not built.

## Verification performed during packaging

The available test suite was run against SQLite in the packaging environment. PostgreSQL was not available in that environment, so configure PostgreSQL locally using `docs/POSTGRES_SETUP.md` and run `python manage.py check` and `python manage.py test` there before using real accounts.
## PostgreSQL and image uploads

PostgreSQL is the default database backend. Set `DB_ENGINE=postgres` in `.env`; the app does not silently fall back to SQLite. `DB_ENGINE=sqlite` is only for isolated tests. Run migrations after configuring PostgreSQL.

Admins can upload item photos in **Manage Items** when creating or editing an item. Users can upload a profile photo from **My Profile**. Accepted formats are JPG, PNG, and WEBP, up to 5 MB. Development uploads are stored in `media/items/` and `media/profiles/`; Django serves these files only while `DEBUG=1`. For production, configure persistent media storage and serve media securely.
