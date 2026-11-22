---
name: verify
description: Run REUSE on a throwaway database and drive changes over HTTP, without sending real email or SMS.
---

# Verify REUSE in the running app

## Isolate first (.env holds live EmailJS, TextBee and AWS keys)
settings.py loads .env with setdefault, so variables exported before launch win.

```bash
export DB_ENGINE=sqlite EMAILJS_SERVICE_ID= TEXTBEE_API_KEY= ID_BUCKET= AWS_ACCESS_KEY_ID= AWS_SECRET_ACCESS_KEY=
export DJANGO_ALLOWED_HOSTS=127.0.0.1,localhost PYTHONUNBUFFERED=1
DJANGO_DEBUG=1 .venv/Scripts/python.exe manage.py migrate -v 0   # creates db.sqlite3 (gitignored); delete it afterwards
DJANGO_DEBUG=1 .venv/Scripts/python.exe manage.py runserver 127.0.0.1:8765 --noreload > server.log 2>&1   # background
```
Emails print in server.log (console backend); read sign-in and reset codes from there.

## Driving
- Use `.venv/Scripts/python.exe` with `requests`. GET /login/ first, then send the `csrftoken` cookie back as `X-CSRFToken`.
- With DJANGO_DEBUG=0 the CSRF cookie is HTTPS-only: set `csrftoken=<32 chars>` yourself and send the same value in the header.
- Admin pages need face login (no camera here). As setup, create a logged-in session in `manage.py shell`
  (SessionStore with SESSION_KEY, BACKEND_SESSION_KEY, HASH_SESSION_KEY), then send it as the `sessionid` cookie.
- Fake visitors behind ngrok: `DJANGO_BEHIND_PROXY=1` and an `X-Forwarded-For` header per client.
- Slow or hung email: `EMAIL_HOST=127.0.0.1 EMAIL_PORT=2525 EMAIL_USE_TLS=0` plus a socket that accepts and never replies.
- Scheduled jobs: `manage.py process_due_notifications` (the console emails appear in its own output).

## Not reachable without extra setup
ID upload/extract (needs the S3 stand-in and real face models) and face scans (need a camera and the models).
