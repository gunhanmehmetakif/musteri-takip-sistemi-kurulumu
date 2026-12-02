# Python application service

The browser UI, form actions, authentication, customer/order APIs, reports, and scheduled delivery checks are served by FastAPI. Vercel continues to host the public domain and forwards requests to the separately hosted Python service using the Next.js external rewrite. PostgreSQL remains the source of truth; no customer, order, or account records are copied to a new database.

## Production environment

Configure the Python service:

| Variable | Required | Description |
| --- | --- | --- |
| `DATABASE_URL` | Yes | Existing PostgreSQL database URL. Use the same database that contains the Better Auth `user` and `account` records and CRM data. |
| `APP_BASE_URL` | Yes | Public application origin, e.g. `https://musteri-takip-sistemi-kurulumu.vercel.app`. This is used for CSRF origin validation and password-reset links. |
| `COOKIE_SECURE` | Yes in production | Set to `true` so session and CSRF cookies are sent only over HTTPS. |
| `CRON_SECRET` | Yes for scheduled checks | Strong random bearer token configured identically in Vercel. |
| `GMAIL_USER` | For password reset | Gmail address used as the SMTP sender. |
| `GMAIL_APP_PASSWORD` | For password reset | Gmail App Password; remove spaces before saving. Never use the account's normal password. |
| `SMTP_HOST` | Optional | SMTP host; defaults to `smtp.gmail.com`. |
| `SMTP_PORT` | Optional | TLS SMTP port; defaults to `465`. |
| `PYTHON_API_SECRET` | Legacy proxy only | Shared server-only secret retained for the existing `/api/v1` internal API routes. The public UI and cron flow do not require it. |

Configure Vercel:

| Variable | Description |
| --- | --- |
| `PYTHON_API_URL` | HTTPS base URL of the deployed Python service, with no trailing slash or `/health`. |
| `CRON_SECRET` | Same strong token as on Python; used by Vercel Cron to authenticate the daily check. |

Generate secrets outside the repository, for example with `python -c "import secrets; print(secrets.token_urlsafe(48))"`. Do not commit credentials or expose secrets through `NEXT_PUBLIC_` variables. Keep the Python database connection and SMTP credentials only on the Python host.

## Deploy

Deploy `python_service` as a Python 3.11+ web service:

- **Root directory:** `python_service`
- **Build command:** `pip install -r requirements.txt`
- **Start command:** `uvicorn main:app --host 0.0.0.0 --port $PORT`
- **Health check:** `/health`

Set the Python environment variables before the first deployment. The service runs the idempotent SQL migrations in `migrations/` in filename order at startup:

- `000_auth_schema.sql` ensures the Better Auth-compatible PostgreSQL tables exist and adds Python session/rate-limit storage without replacing existing account rows.
- `001_order_delivery_and_notifications.sql` creates/extends the customer, order, transaction, and demo notification schema.
- `002_reports_and_delivery_alerts.sql` stores idempotent demo overdue-order alerts and report indexes.

Back up the production database before deployment. Review migration SQL before applying it to production. The existing Better Auth users, IDs, credential hashes, and CRM data remain in place. Python verifies existing credential hashes using Better Auth-compatible scrypt parameters. Users will need to sign in again after cutover because the Python session cookie is separate; existing password-reset or OAuth session state is not migrated.

After the Python health check passes, set `PYTHON_API_URL` and `CRON_SECRET` in Vercel and redeploy. The Next.js app is then a thin public reverse proxy; all user-facing pages and browser actions are handled by Python. The Vercel cron route `/api/cron/delivery-check` is rewritten to Python and runs daily at 05:00 UTC (08:00 Türkiye time).

## Local development

Start Python in one terminal:

```powershell
cd python_service
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
$env:DATABASE_URL = "postgresql://..."
$env:APP_BASE_URL = "http://localhost:3000"
$env:COOKIE_SECURE = "false"
uvicorn main:app --host 127.0.0.1 --port 8000
```

In another terminal, run the Vercel/Next.js proxy:

```powershell
$env:PYTHON_API_URL = "http://127.0.0.1:8000"
pnpm install
pnpm dev
```

Open `http://localhost:3000`. To work directly against FastAPI, set `APP_BASE_URL` to `http://127.0.0.1:8000` and open that origin instead. For local password reset testing, configure Gmail SMTP variables or mock the mail sender in tests.

## Authentication and account compatibility

Authentication is implemented in Python with signed-by-randomness server-side session tokens stored as SHA-256 hashes in PostgreSQL, HTTP-only `SameSite=Lax` session cookies, CSRF tokens, origin checks, and per-email rate limits. Passwords are never stored in plaintext. Password reset tokens are single-use, expire after one hour, and are sent using SMTP only when Gmail credentials are configured.

Existing Better Auth credential accounts remain readable; password verification uses the existing Better Auth-compatible scrypt format. The existing Better Auth tables are not dropped. Old Next.js sessions are not accepted after the cutover, so users sign in again. All customer, transaction, order, report, and demo-notification queries remain scoped to the authenticated database user ID.

## Product behavior

Customer management includes search, sorting, filters, customer detail/edit/delete, purchase/return/exchange history, and the existing CSV import (up to 500 records per upload). Order creation supports an optional estimated delivery duration of 0–365 whole days and calculates its date from PostgreSQL's current date. Status notifications are recorded only when status changes.

Messages remain demo-only. The service never sends SMS or WhatsApp messages. SMS and WhatsApp links open the user's own messaging app; the separate demo action requires an explicit consent confirmation and only records a simulated result. The scheduled job creates at most one demo overdue alert for each order and estimated-delivery date.
