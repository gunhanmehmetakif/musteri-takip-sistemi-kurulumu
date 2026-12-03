# Python application service

The whole application — browser UI, form actions, authentication, customer/order APIs, reports and the scheduled delivery check — is a FastAPI app deployed on Vercel as a single Python function. There is no separate Python host (Render) and no Next.js proxy. PostgreSQL (Neon) is the source of truth.

## Layout

- `index.py` (repository root): Vercel entrypoint; adds `python_service/` to the import path and exposes `app`.
- `requirements.txt` (root): Python dependencies.
- `python_service/main.py`: builds the FastAPI app and includes the routers.
- `python_service/config.py`, `db.py`, `security.py`, `validation.py`, `templating.py`: settings, database access and migrations, sessions/CSRF/passwords, input validation, template helpers.
- `python_service/services/`: business logic, called by both HTML form handlers and JSON API routes.
- `python_service/routers/`: HTTP handlers.
- `python_service/migrate.py`, `python_service/migrations/`: schema command and ordered, idempotent SQL files.

## Environment

| Variable | Required | Description |
| --- | --- | --- |
| `DATABASE_URL` | Yes | PostgreSQL URL. With Neon, prefer the pooled (`-pooler`) host. Added automatically when a Neon store is connected to the Vercel project. |
| `APP_BASE_URL` | Yes | Public origin(s), comma-separated, e.g. `https://musteri-takip-sistemi-kurulumu.vercel.app`. Used for CSRF origin checks and password-reset links. |
| `COOKIE_SECURE` | Yes in production | `true`, so session/CSRF cookies are HTTPS-only. Also enables the HSTS header. |
| `CRON_SECRET` | Yes for the daily job | Strong random token. Vercel Cron sends it as `Authorization: Bearer ...` to `/api/cron/delivery-check`. |
| `GMAIL_USER`, `GMAIL_APP_PASSWORD` | For password reset | Gmail sender and App Password (no spaces). |
| `SMTP_HOST`, `SMTP_PORT` | Optional | Defaults `smtp.gmail.com`, `465`. |
| `PYTHON_API_SECRET` | Legacy only | Shared secret for the old internal `/api/v1` routes (`X-Internal-Token`). Not needed by the UI or cron. |

Generate secrets with `python -c "import secrets; print(secrets.token_urlsafe(48))"`. Never commit them.

## Deploy

1. Back up the production database.
2. Import the repository in Vercel (framework preset: Other). Vercel detects the FastAPI `app` in `index.py` and installs `requirements.txt`.
3. Connect the database and set the variables above for Production (and Preview if used).
4. The schema is applied during every build: `vercel.json` sets `buildCommand` to `python3 python_service/migrate.py` (Vercel exposes the project's environment variables, including `DATABASE_URL`, to the build). Migrations no longer run at application startup, because every cold start would run them. A failing migration fails the build, so a broken version is never promoted. You can also run it by hand: `DATABASE_URL=... python python_service/migrate.py`.
5. Deploy and open `/health` (`{"ok": true}`).

The daily cron (`vercel.json`) runs once a day between 05:00 and 05:59 UTC on the Hobby plan. It creates at most one demo overdue alert per order and estimated-delivery date, and deletes expired sessions and auth-attempt rows older than a day. Cron runs only on the production deployment.

## Local development

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
$env:DATABASE_URL = "postgresql://..."
$env:APP_BASE_URL = "http://127.0.0.1:8000"
$env:COOKIE_SECURE = "false"
python python_service/migrate.py
uvicorn index:app --host 127.0.0.1 --port 8000
```

Open the same origin as `APP_BASE_URL`. Tests: `cd python_service && python -m unittest` (no database needed).

## Authentication and account compatibility

Sessions are random tokens stored as SHA-256 hashes in PostgreSQL, sent in HTTP-only `SameSite=Lax` cookies, with CSRF tokens, origin checks and per-email rate limits. The `Referrer-Policy` is `strict-origin-when-cross-origin`: with `no-referrer` browsers send `Origin: null` on form posts and the origin check rejects them. Passwords use Better Auth-compatible scrypt, so accounts created by the earlier Next.js/Better Auth version keep working. Password reset tokens are single-use and expire after one hour.

## Product behavior

Customer management includes search, filters, sorting, pagination (50 per page), detail/edit/delete (delete requires a confirmation checkbox), purchase/return/exchange history and CSV import (up to 500 rows). Orders support an optional estimated delivery of 0–365 days. Status notifications are recorded only when the status changes.

Messages are demo-only: the service never sends SMS or WhatsApp. SMS and WhatsApp links open the user's own messaging app; the demo action requires explicit consent and only records a simulated result.
