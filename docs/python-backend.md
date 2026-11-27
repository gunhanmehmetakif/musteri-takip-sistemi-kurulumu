# Python business API

The Next.js app remains the public web app and the only Better Auth session authority. Customer, transaction, order, and demo-message requests pass through authenticated Next.js route handlers to a separately hosted FastAPI service. The Python service uses the same PostgreSQL database as `DATABASE_URL`; it does not create a second database or accept a user ID from request JSON.

## Environment

Configure these values in the Next.js/Vercel environment:

| Variable | Description |
| --- | --- |
| `DATABASE_URL` | Existing PostgreSQL connection used by Better Auth. |
| `BETTER_AUTH_SECRET` | Existing Better Auth secret. |
| `PYTHON_API_URL` | HTTPS base URL of the separately hosted Python API (for example `https://business-api.example.com`). |
| `PYTHON_API_SECRET` | A strong random shared secret used only for Next.js-to-Python requests. |

Configure these values on the Python host:

| Variable | Description |
| --- | --- |
| `DATABASE_URL` | The same PostgreSQL database used by Next.js/Better Auth. |
| `PYTHON_API_SECRET` | The exact same shared secret as the Next.js setting. |

Generate a secret outside the repository, for example with `python -c "import secrets; print(secrets.token_urlsafe(48))"`, then set it in both hosting environments. Never put real values in source control or expose the secret with a `NEXT_PUBLIC_` prefix. Keep the Python service private to server-to-server traffic where the hosting platform supports it; the service also verifies the shared secret and requires the authenticated user ID header set by Next.js.

## Run locally

Initialize Better Auth and its PostgreSQL schema by starting the Next.js app once, then start the API in a second terminal:

```powershell
pnpm install
$env:DATABASE_URL = "postgresql://..."
$env:BETTER_AUTH_SECRET = "your-existing-better-auth-secret"
$env:PYTHON_API_URL = "http://127.0.0.1:8000"
$env:PYTHON_API_SECRET = "a-long-random-local-secret"
pnpm dev
```

```powershell
cd python_service
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
$env:DATABASE_URL = "postgresql://..."
$env:PYTHON_API_SECRET = "a-long-random-local-secret"
uvicorn main:app --host 127.0.0.1 --port 8000
```

For local development only, Next.js permits `http://localhost` as the Python API URL. Use HTTPS for a separately hosted service.

## Deploy and migrate

Deploy `python_service` as its own Python 3.11+ web service, with `python_service` as the working directory, install `requirements.txt`, and run `uvicorn main:app --host 0.0.0.0 --port $PORT` (use the host's port variable syntax). Set its database and secret variables before starting it. Set the corresponding URL and secret in Vercel. The app expects the same PostgreSQL database currently used for customer and order data.

At startup the API applies `migrations/001_order_delivery_and_notifications.sql`. The migration is idempotent and preserves existing records while adding optional estimated-delivery fields and the demo status-notification log. Back up production data and review the migration before deploying. The existing Better Auth `"user"` table must be initialized first.

Order creation accepts optional `estimatedDeliveryDays` from 0 to 365; the API stores the duration and calculates `estimatedDelivery` from the PostgreSQL current date. A demo notification is logged transactionally only when an order's status actually changes. Creating an order does not notify. Demo messages are not delivered to a phone or external SMS provider; the manual demo endpoint only returns a simulated result, while explicit SMS/WhatsApp links continue to open the user's own messaging app.

The order screen prepares status-based message templates with the estimated delivery date when available. If an order is still undelivered after its estimated date, the displayed SMS/WhatsApp template switches to an apology and says delivery is expected within 1–3 business days. This is a ready-to-send template only; it does not automatically contact the customer.
