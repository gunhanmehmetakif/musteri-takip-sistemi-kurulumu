import csv
import hashlib
import hmac
import io
import json
import logging
import os
import re
import secrets
import smtplib
import unicodedata
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from email.message import EmailMessage
from html import escape
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlsplit
from uuid import UUID

import anyio
import psycopg
from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from psycopg.errors import UniqueViolation
from psycopg.rows import dict_row
from starlette.types import Message, Receive


UUID_PATTERN = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$",
    re.IGNORECASE,
)
ORDER_STATUSES = ("order_received", "preparing", "shipped", "delivered")
DELAY_APOLOGY = "Yaşanan gecikme için özür dileriz."
DELAY_PROMISE = "Siparişiniz 1-3 iş günü içinde teslim edilecektir."
SESSION_COOKIE = "musteri360_session"
CSRF_COOKIE = "musteri360_csrf"
SESSION_MAX_AGE = 60 * 60 * 24 * 7
PASSWORD_MIN_LENGTH = 8
PASSWORD_MAX_LENGTH = 128
PASSWORD_SCRYPT = {"n": 16384, "r": 16, "p": 1, "dklen": 64, "maxmem": 128 * 16384 * 16 * 2}
SERVICE_ROOT = Path(__file__).parent
templates = Jinja2Templates(directory=str(SERVICE_ROOT / "templates"))
NOTIFICATION_MESSAGES = {
    "order_received": "siparişiniz alınmıştır.",
    "preparing": "siparişiniz hazırlanmaktadır.",
    "shipped": "siparişiniz kargoya verilmiştir.",
    "delivered": "siparişiniz teslim edilmiştir. Mutlu günlerde kullanın.",
}
ORDER_SELECT = """
SELECT o.id, o.customer_id AS "customerId", c.name AS "customerName",
       c.phone AS "customerPhone", o.item_name AS "itemName", o.amount,
       o.delivery_code AS "deliveryCode", o.status,
       o.estimated_delivery_days AS "estimatedDeliveryDays",
       o.estimated_delivery AS "estimatedDelivery",
       (o.status <> 'delivered' AND o.estimated_delivery < CURRENT_DATE) AS "isOverdue",
       o.created_at AS "createdAt", o.updated_at AS "updatedAt"
FROM orders o
JOIN customers c ON c.id = o.customer_id AND c.user_id = o.user_id
"""


def database_url() -> str:
    value = os.getenv("DATABASE_URL")
    if not value:
        raise RuntimeError("DATABASE_URL is not configured.")
    return value


def apply_migrations() -> None:
    migration_paths = sorted((Path(__file__).parent / "migrations").glob("*.sql"))
    with psycopg.connect(database_url()) as connection:
        with connection.transaction():
            for migration_path in migration_paths:
                migration = migration_path.read_text(encoding="utf-8")
                for statement in migration.split(";"):
                    if statement.strip():
                        connection.execute(statement)


@asynccontextmanager
async def lifespan(_: FastAPI):
    validate_runtime_config()
    apply_migrations()
    yield


app = FastAPI(title="Müşteri360", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
app.mount("/static", StaticFiles(directory=str(SERVICE_ROOT / "static")), name="static")


@app.exception_handler(HTTPException)
async def http_error_response(_: Request, error: HTTPException):
    detail = error.detail if isinstance(error.detail, str) else "İstek tamamlanamadı."
    return JSONResponse(status_code=error.status_code, content={"error": detail})


@app.exception_handler(Exception)
async def unexpected_error_response(_: Request, error: Exception):
    logging.getLogger("python-service").error("Unhandled Python API error: %s", type(error).__name__)
    return JSONResponse(status_code=500, content={"error": "İşlem tamamlanamadı."})


def trusted_origins() -> set[str]:
    configured = os.getenv("APP_BASE_URL", "")
    origins = {
        part.strip().rstrip("/")
        for part in configured.split(",")
        if part.strip()
    }
    if not origins and os.getenv("NODE_ENV") != "production":
        origins.update({"http://localhost:8000", "http://127.0.0.1:8000", "http://localhost:3000"})
    return origins


def request_origin(request: Request) -> str | None:
    origin = request.headers.get("origin")
    if origin:
        return origin.rstrip("/")
    referer = request.headers.get("referer")
    if not referer:
        return None
    parsed = urlsplit(referer)
    if not parsed.scheme or not parsed.netloc:
        return None
    return f"{parsed.scheme}://{parsed.netloc}"


def replay_request_body(body: bytes) -> Receive:
    delivered = False

    async def receive() -> Message:
        nonlocal delivered
        if delivered:
            return {"type": "http.disconnect"}
        delivered = True
        return {"type": "http.request", "body": body, "more_body": False}

    return receive


def get_python_session(request: Request) -> dict[str, Any] | None:
    if hasattr(request.state, "python_session"):
        return request.state.python_session
    raw_token = request.cookies.get(SESSION_COOKIE)
    if not raw_token:
        request.state.python_session = None
        return None
    token_hash = hashlib.sha256(raw_token.encode()).hexdigest()
    with psycopg.connect(database_url(), row_factory=dict_row) as connection:
        session = connection.execute(
            """SELECT s.user_id AS id, s.csrf_token, u.name, u.email
               FROM python_auth_sessions s
               JOIN "user" u ON u.id = s.user_id
               WHERE s.token_hash = %s AND s.expires_at > now()""",
            (token_hash,),
        ).fetchone()
    request.state.python_session = session
    return session


def require_python_user(request: Request) -> str:
    session = get_python_session(request)
    if not session:
        raise HTTPException(status_code=401, detail="Oturum açmanız gerekiyor.")
    return session["id"]


def require_authenticated_user(
    request: Request,
    internal_token: str | None = Header(default=None, alias="X-Internal-Token"),
    user_id: str | None = Header(default=None, alias="X-User-Id"),
) -> str:
    if internal_token is not None or user_id is not None:
        return require_internal_user(internal_token, user_id)
    return require_python_user(request)


def csrf_token_for(request: Request) -> str:
    session = get_python_session(request)
    if session:
        return session["csrf_token"]
    return request.cookies.get(CSRF_COOKIE) or secrets.token_urlsafe(32)


def secure_cookies() -> bool:
    configured = os.getenv("COOKIE_SECURE")
    if configured is not None:
        return configured.lower() == "true"
    public_url = os.getenv("APP_BASE_URL", "").split(",")[0].strip().lower()
    return os.getenv("NODE_ENV") == "production" or public_url.startswith("https://")


def validate_runtime_config() -> None:
    configured = os.getenv("APP_BASE_URL", "")
    if not configured.strip():
        raise RuntimeError("APP_BASE_URL must be configured with the public application origin.")
    parsed_origins = [urlsplit(part.strip()) for part in configured.split(",") if part.strip()]
    if not parsed_origins or any(
        parsed.scheme not in {"https", "http"}
        or not parsed.netloc
        or parsed.path not in {"", "/"}
        or parsed.query
        or parsed.fragment
        or parsed.username
        or parsed.password
        for parsed in parsed_origins
    ):
        raise RuntimeError("APP_BASE_URL must contain one or more absolute HTTP(S) origins.")
    if any(origin.scheme == "https" for origin in parsed_origins) and not secure_cookies():
        raise RuntimeError("COOKIE_SECURE must be true when APP_BASE_URL uses HTTPS.")


def set_csrf_cookie(response: Response, request: Request, token: str) -> None:
    response.set_cookie(
        CSRF_COOKIE,
        token,
        max_age=SESSION_MAX_AGE,
        httponly=False,
        secure=secure_cookies(),
        samesite="lax",
        path="/",
    )


def render_page(request: Request, name: str, context: dict[str, Any], status_code: int = 200):
    csrf_token = csrf_token_for(request)
    response = templates.TemplateResponse(
        request=request,
        name=name,
        context={**context, "request": request, "csrf_token": csrf_token},
        status_code=status_code,
    )
    set_csrf_cookie(response, request, csrf_token)
    return response


@app.middleware("http")
async def protect_browser_requests(request: Request, call_next):
    if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
        expected_internal_token = os.getenv("PYTHON_API_SECRET", "")
        supplied_internal_token = request.headers.get("x-internal-token", "")
        trusted_internal_request = bool(
            expected_internal_token
            and supplied_internal_token
            and hmac.compare_digest(supplied_internal_token.encode(), expected_internal_token.encode())
        )
        protected_by_secret = request.url.path in {
            "/api/v1/internal/delivery-check",
            "/api/cron/delivery-check",
        } or trusted_internal_request
        if not protected_by_secret:
            form_body = None
            origin = request_origin(request)
            if not origin or origin not in trusted_origins():
                return JSONResponse({"error": "Güvenilmeyen istek kaynağı."}, status_code=403)
            content_type = request.headers.get("content-type", "")
            if content_type.startswith(("application/x-www-form-urlencoded", "multipart/form-data")):
                form_body = await request.body()
                form = await request.form()
                supplied = str(form.get("_csrf", ""))
            else:
                supplied = request.headers.get("x-csrf-token", "")
            session = get_python_session(request)
            expected = session["csrf_token"] if session else request.cookies.get(CSRF_COOKIE, "")
            if not expected or not supplied or not hmac.compare_digest(expected, supplied):
                return JSONResponse({"error": "Güvenlik doğrulaması başarısız. Sayfayı yenileyip tekrar deneyin."}, status_code=403)
            if form_body is not None:
                request._receive = replay_request_body(form_body)

    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    response.headers.setdefault("Content-Security-Policy", "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; form-action 'self'; frame-ancestors 'self'; base-uri 'self'")
    return response


def require_internal_token(internal_token: str | None = Header(default=None, alias="X-Internal-Token")) -> None:
    expected = os.getenv("PYTHON_API_SECRET", "")
    if not expected:
        raise HTTPException(status_code=503, detail="Python API kimlik doğrulaması yapılandırılmamış.")
    if not internal_token or not hmac.compare_digest(internal_token.encode(), expected.encode()):
        raise HTTPException(status_code=401, detail="Yetkisiz istek.")


def require_internal_user(
    internal_token: str | None = Header(default=None, alias="X-Internal-Token"),
    user_id: str | None = Header(default=None, alias="X-User-Id"),
) -> str:
    require_internal_token(internal_token)
    if not user_id or len(user_id) > 128 or any(ord(char) < 32 for char in user_id):
        raise HTTPException(status_code=401, detail="Yetkisiz istek.")
    return user_id


async def request_object(request: Request) -> dict[str, Any]:
    try:
        value = await request.json()
    except Exception as error:
        raise HTTPException(status_code=400, detail="Geçerli bir JSON isteği gönderin.") from error
    if not isinstance(value, dict):
        raise HTTPException(status_code=400, detail="Geçersiz istek bilgisi.")
    return value


def validate_uuid(value: Any, message: str) -> str:
    if not isinstance(value, str) or not UUID_PATTERN.fullmatch(value):
        raise HTTPException(status_code=400, detail=message)
    return str(UUID(value))


def text_value(value: Any, field: str, maximum: int, required: bool = False) -> str:
    result = value.strip() if isinstance(value, str) else ""
    if required and not result:
        raise HTTPException(status_code=400, detail=f"{field} zorunludur.")
    if len(result) > maximum:
        raise HTTPException(status_code=400, detail=f"{field} {maximum} karakteri aşamaz.")
    return result


def decimal_value(value: Any, field: str, maximum: Decimal) -> Decimal:
    if isinstance(value, bool):
        raise HTTPException(status_code=400, detail=f"{field} geçerli olmalıdır.")
    try:
        parsed = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError) as error:
        raise HTTPException(status_code=400, detail=f"{field} geçerli olmalıdır.") from error
    if not parsed.is_finite() or parsed < 0 or parsed > maximum:
        raise HTTPException(status_code=400, detail=f"{field} geçerli bir sayı olmalıdır.")
    return parsed


def normalize_customer(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise HTTPException(status_code=400, detail="Geçersiz müşteri bilgisi.")
    name = text_value(value.get("name"), "Ad soyad", 120, required=True)
    email = text_value(value.get("email"), "E-posta", 254).lower()
    if email and not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
        raise HTTPException(status_code=400, detail="Geçerli bir e-posta adresi girin.")
    phone = text_value(value.get("phone"), "Telefon", 40)
    company = text_value(value.get("company"), "Şirket", 160)
    total_purchase = decimal_value(value.get("totalPurchase", 0), "Alışveriş tutarı", Decimal("1000000000"))
    return {
        "name": name,
        "email": email or None,
        "phone": phone or None,
        "company": company or None,
        "totalPurchase": total_purchase,
    }


def customer_json(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(row["id"]),
        "name": row["name"],
        "email": row["email"],
        "phone": row["phone"],
        "company": row["company"],
        "totalPurchase": float(row["total_purchase"]),
        "createdAt": row["created_at"].isoformat(),
    }


def transaction_json(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(row["id"]),
        "customerId": str(row["customer_id"]),
        "type": row["type"],
        "itemName": row["item_name"],
        "amount": float(row["amount"]),
        "note": row["note"],
        "createdAt": row["created_at"].isoformat(),
    }


def order_json(row: dict[str, Any]) -> dict[str, Any]:
    estimated_delivery = row["estimatedDelivery"]
    return {
        "id": str(row["id"]),
        "customerId": str(row["customerId"]),
        "customerName": row["customerName"],
        "customerPhone": row["customerPhone"],
        "itemName": row["itemName"],
        "amount": float(row["amount"]),
        "deliveryCode": row["deliveryCode"],
        "status": row["status"],
        "estimatedDeliveryDays": row["estimatedDeliveryDays"],
        "estimatedDelivery": estimated_delivery.isoformat() if estimated_delivery else None,
        "createdAt": row["createdAt"].isoformat(),
        "updatedAt": row["updatedAt"].isoformat(),
    }


def get_order(connection: psycopg.Connection, user_id: str, order_id: str) -> dict[str, Any] | None:
    return connection.execute(
        ORDER_SELECT + " WHERE o.id = %s AND o.user_id = %s",
        (order_id, user_id),
    ).fetchone()


def delivery_delay_message(customer_name: str) -> str:
    return (
        f"Sayın {customer_name}, siparişinizin tahmini teslim tarihi geçmiştir. "
        f"{DELAY_APOLOGY} {DELAY_PROMISE}"
    )


def normalize_email(value: Any) -> str:
    email = value.strip().lower() if isinstance(value, str) else ""
    if len(email) > 254 or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
        raise HTTPException(status_code=400, detail="Geçerli bir e-posta adresi girin.")
    return email


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16).hex()
    key = hashlib.scrypt(
        unicodedata.normalize("NFKC", password).encode(),
        salt=salt.encode(),
        n=PASSWORD_SCRYPT["n"],
        r=PASSWORD_SCRYPT["r"],
        p=PASSWORD_SCRYPT["p"],
        dklen=PASSWORD_SCRYPT["dklen"],
        maxmem=PASSWORD_SCRYPT["maxmem"],
    )
    return f"{salt}:{key.hex()}"


def verify_password(password: str, stored_hash: str | None) -> bool:
    if not stored_hash:
        return False
    salt, separator, expected_hex = stored_hash.partition(":")
    if not separator or not re.fullmatch(r"[0-9a-f]{32}", salt) or not re.fullmatch(r"[0-9a-f]{128}", expected_hex):
        return False
    actual = hashlib.scrypt(
        unicodedata.normalize("NFKC", password).encode(),
        salt=salt.encode(),
        n=PASSWORD_SCRYPT["n"],
        r=PASSWORD_SCRYPT["r"],
        p=PASSWORD_SCRYPT["p"],
        dklen=PASSWORD_SCRYPT["dklen"],
        maxmem=PASSWORD_SCRYPT["maxmem"],
    )
    return hmac.compare_digest(actual.hex(), expected_hex)


def auth_attempt_key(action: str, email: str) -> str:
    return hashlib.sha256(f"{action}:{email}".encode()).hexdigest()


def consume_auth_attempt(action: str, email: str, limit: int = 10) -> bool:
    key_hash = auth_attempt_key(action, email)
    with psycopg.connect(database_url(), row_factory=dict_row) as connection:
        row = connection.execute(
            """INSERT INTO python_auth_attempts (action, key_hash)
               VALUES (%s, %s)
               ON CONFLICT (action, key_hash) DO UPDATE SET
                 attempt_count = CASE
                   WHEN python_auth_attempts.window_started_at < now() - interval '15 minutes' THEN 1
                   ELSE python_auth_attempts.attempt_count + 1
                 END,
                 window_started_at = CASE
                   WHEN python_auth_attempts.window_started_at < now() - interval '15 minutes' THEN now()
                   ELSE python_auth_attempts.window_started_at
                 END
               RETURNING attempt_count""",
            (action, key_hash),
        ).fetchone()
    return row["attempt_count"] <= limit


def clear_auth_attempts(action: str, email: str) -> None:
    with psycopg.connect(database_url()) as connection:
        connection.execute(
            "DELETE FROM python_auth_attempts WHERE action = %s AND key_hash = %s",
            (action, auth_attempt_key(action, email)),
        )


def create_python_session(user_id: str) -> tuple[str, str]:
    token = secrets.token_urlsafe(32)
    csrf_token = secrets.token_urlsafe(32)
    expires_at = datetime.now(timezone.utc) + timedelta(seconds=SESSION_MAX_AGE)
    with psycopg.connect(database_url()) as connection:
        connection.execute(
            """INSERT INTO python_auth_sessions (token_hash, user_id, csrf_token, expires_at)
               VALUES (%s, %s, %s, %s)""",
            (hashlib.sha256(token.encode()).hexdigest(), user_id, csrf_token, expires_at),
        )
    return token, csrf_token


def set_session_cookies(response: Response, request: Request, token: str, csrf_token: str) -> None:
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=SESSION_MAX_AGE,
        httponly=True,
        secure=secure_cookies(),
        samesite="lax",
        path="/",
    )
    set_csrf_cookie(response, request, csrf_token)


def auth_page(request: Request, mode: str = "signin", error: str = "", notice: str = "", status_code: int = 200):
    allowed_modes = {"signin", "signup", "forgot"}
    return render_page(
        request,
        "auth.html",
        {
            "mode": mode if mode in allowed_modes else "signin",
            "error": error,
            "notice": notice,
            "user": None,
        },
        status_code=status_code,
    )


def current_origin_url(request: Request) -> str:
    configured = os.getenv("APP_BASE_URL", "").split(",")[0].strip().rstrip("/")
    if configured:
        parsed = urlsplit(configured)
        if parsed.scheme not in {"https", "http"} or not parsed.netloc:
            raise RuntimeError("APP_BASE_URL must be an absolute HTTP(S) URL.")
        return configured
    if os.getenv("NODE_ENV") == "production":
        raise RuntimeError("APP_BASE_URL is required in production.")
    return str(request.base_url).rstrip("/")


def send_password_reset_email(email: str, name: str, reset_url: str) -> None:
    sender = os.getenv("GMAIL_USER")
    app_password = os.getenv("GMAIL_APP_PASSWORD", "").replace(" ", "")
    if not sender or not app_password:
        raise RuntimeError("Password reset email is not configured.")
    message = EmailMessage()
    message["Subject"] = "Şifre sıfırlama bağlantınız"
    message["From"] = f"Müşteri360 <{sender}>"
    message["To"] = email
    message.set_content(
        f"{name or 'Merhaba'},\n\n"
        f"Şifrenizi yenilemek için bu bağlantıyı açın: {reset_url}\n\n"
        "Bu isteği siz yapmadıysanız e-postayı yok sayabilirsiniz. "
        "Bağlantı 1 saat içinde geçersiz olur."
    )
    safe_name = escape(name or "Merhaba")
    safe_url = escape(reset_url, quote=True)
    message.add_alternative(
        f"""<div style="font-family:Arial,sans-serif;max-width:520px;margin:32px auto;padding:28px;border:1px solid #e5e9f0;border-radius:12px;color:#26344a">
        <p>{safe_name},</p><h1 style="font-size:22px">Şifrenizi yenileyin</h1>
        <p>Hesabınız için yeni bir şifre belirlemek üzere aşağıdaki bağlantıyı kullanın. Bağlantı 1 saat içinde geçersiz olur.</p>
        <p style="margin:28px 0"><a href="{safe_url}" style="background:#3569e8;color:#fff;text-decoration:none;padding:12px 18px;border-radius:7px">Yeni şifre belirle</a></p>
        <p>Bu isteği siz yapmadıysanız e-postayı yok sayabilirsiniz.</p></div>""",
        subtype="html",
    )
    with smtplib.SMTP_SSL(os.getenv("SMTP_HOST", "smtp.gmail.com"), int(os.getenv("SMTP_PORT", "465")), timeout=20) as smtp:
        smtp.login(sender, app_password)
        smtp.send_message(message)


@app.get("/")
def home(request: Request):
    if not get_python_session(request):
        notice = "Şifreniz güncellendi. Yeni şifrenizle giriş yapabilirsiniz." if request.query_params.get("notice") == "password-reset" else ""
        return auth_page(request, notice=notice)
    return customers_page(request)


@app.get("/login")
def login_page(request: Request):
    mode = request.query_params.get("mode", "signin")
    if get_python_session(request):
        return RedirectResponse("/", status_code=303)
    return auth_page(request, mode=mode)


@app.post("/login")
async def login(request: Request):
    form = await request.form()
    try:
        email = normalize_email(form.get("email"))
    except HTTPException as error:
        return auth_page(request, error=str(error.detail), status_code=error.status_code)
    password = str(form.get("password", ""))
    if len(password) > PASSWORD_MAX_LENGTH:
        return auth_page(request, error="Giriş yapılamadı. E-posta ve şifrenizi kontrol edin.", status_code=401)
    if not consume_auth_attempt("login", email):
        return auth_page(request, error="Çok fazla giriş denemesi yapıldı. 15 dakika sonra tekrar deneyin.", status_code=429)

    with psycopg.connect(database_url(), row_factory=dict_row) as connection:
        user = connection.execute(
            """SELECT u.id, u.name, u.email, a.password
               FROM "user" u
               LEFT JOIN account a ON a."userId" = u.id AND a."providerId" = 'credential'
               WHERE lower(u.email) = %s
               ORDER BY a."createdAt" NULLS LAST
               LIMIT 1""",
            (email,),
        ).fetchone()

    stored_hash = user["password"] if user else "0" * 32 + ":" + "0" * 128
    valid = await anyio.to_thread.run_sync(verify_password, password, stored_hash)
    if not user or not valid:
        return auth_page(request, error="Giriş yapılamadı. E-posta ve şifrenizi kontrol edin.", status_code=401)

    clear_auth_attempts("login", email)
    token, csrf_token = create_python_session(user["id"])
    response = RedirectResponse("/", status_code=303)
    set_session_cookies(response, request, token, csrf_token)
    return response


@app.post("/signup")
async def signup(request: Request):
    form = await request.form()
    name = str(form.get("name", "")).strip()
    try:
        email = normalize_email(form.get("email"))
        if not name or len(name) > 120:
            raise HTTPException(status_code=400, detail="Ad soyad 1-120 karakter arasında olmalıdır.")
        password = str(form.get("password", ""))
        if len(password) < PASSWORD_MIN_LENGTH or len(password) > PASSWORD_MAX_LENGTH:
            raise HTTPException(status_code=400, detail="Şifreniz 8-128 karakter arasında olmalıdır.")
        if not consume_auth_attempt("signup", email, limit=5):
            return auth_page(request, mode="signup", error="Çok fazla hesap oluşturma denemesi yapıldı. Daha sonra tekrar deneyin.", status_code=429)
        password_hash_value = await anyio.to_thread.run_sync(hash_password, password)
        user_id = secrets.token_urlsafe(18)
        now = datetime.now(timezone.utc)
        with psycopg.connect(database_url()) as connection:
            with connection.transaction():
                connection.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (email,))
                existing_user = connection.execute(
                    'SELECT id FROM "user" WHERE lower(email) = %s LIMIT 1',
                    (email,),
                ).fetchone()
                if existing_user:
                    raise HTTPException(status_code=409, detail="Bu e-posta adresiyle zaten hesap var. Giriş yapmayı deneyin.")
                connection.execute(
                    """INSERT INTO "user" (id, name, email, "emailVerified", "createdAt", "updatedAt")
                       VALUES (%s, %s, %s, false, %s, %s)""",
                    (user_id, name, email, now, now),
                )
                connection.execute(
                    """INSERT INTO account (id, "accountId", "providerId", "userId", password, "createdAt", "updatedAt")
                       VALUES (%s, %s, 'credential', %s, %s, %s, %s)""",
                    (secrets.token_urlsafe(18), user_id, user_id, password_hash_value, now, now),
                )
    except UniqueViolation:
        return auth_page(request, mode="signup", error="Bu e-posta adresiyle zaten hesap var. Giriş yapmayı deneyin.", status_code=409)
    except HTTPException as error:
        return auth_page(request, mode="signup", error=str(error.detail), status_code=error.status_code)

    clear_auth_attempts("signup", email)
    token, csrf_token = create_python_session(user_id)
    response = RedirectResponse("/", status_code=303)
    set_session_cookies(response, request, token, csrf_token)
    return response


@app.post("/forgot-password")
async def forgot_password(request: Request):
    form = await request.form()
    try:
        email = normalize_email(form.get("email"))
    except HTTPException as error:
        return auth_page(request, mode="forgot", error=str(error.detail), status_code=error.status_code)
    if not os.getenv("GMAIL_USER") or not os.getenv("GMAIL_APP_PASSWORD"):
        return auth_page(request, mode="forgot", error="Şifre sıfırlama e-postası yapılandırılmamış. Lütfen yöneticinizle iletişime geçin.", status_code=503)
    if not consume_auth_attempt("reset", email, limit=3):
        return auth_page(request, mode="forgot", error="Çok fazla sıfırlama isteği yapıldı. 15 dakika sonra tekrar deneyin.", status_code=429)

    with psycopg.connect(database_url(), row_factory=dict_row) as connection:
        user = connection.execute(
            'SELECT id, name, email FROM "user" WHERE lower(email) = %s',
            (email,),
        ).fetchone()
    if user:
        token = secrets.token_urlsafe(24)
        identifier = f"reset-password:{token}"
        expires_at = datetime.now(timezone.utc) + timedelta(hours=1)
        with psycopg.connect(database_url()) as connection:
            with connection.transaction():
                connection.execute(
                    "DELETE FROM verification WHERE identifier LIKE 'reset-password:%' AND value = %s",
                    (user["id"],),
                )
                connection.execute(
                    """INSERT INTO verification (id, identifier, value, "expiresAt")
                       VALUES (%s, %s, %s, %s)""",
                    (secrets.token_urlsafe(18), identifier, user["id"], expires_at),
                )
        reset_url = f"{current_origin_url(request)}/reset-password?token={token}"
        try:
            await anyio.to_thread.run_sync(send_password_reset_email, user["email"], user["name"], reset_url)
        except Exception as error:
            logging.getLogger("python-service").error("Password reset email delivery failed: %s", type(error).__name__)
            with psycopg.connect(database_url()) as connection:
                connection.execute("DELETE FROM verification WHERE identifier = %s", (identifier,))
            return auth_page(request, mode="forgot", error="Şifre sıfırlama e-postası gönderilemedi. Lütfen daha sonra tekrar deneyin.", status_code=502)
    return auth_page(
        request,
        mode="forgot",
        notice="E-posta adresiniz sistemimizde kayıtlıysa şifre sıfırlama bağlantısı gönderildi. Gelen kutunuzu kontrol edin.",
    )


@app.get("/reset-password")
def reset_password_page(request: Request, token: str = ""):
    if not token or len(token) > 128:
        return render_page(request, "reset_password.html", {"token": "", "invalid": True, "user": None}, status_code=400)
    with psycopg.connect(database_url(), row_factory=dict_row) as connection:
        verification = connection.execute(
            """SELECT value FROM verification
               WHERE identifier = %s AND "expiresAt" > now()""",
            (f"reset-password:{token}",),
        ).fetchone()
    return render_page(
        request,
        "reset_password.html",
        {"token": token if verification else "", "invalid": not verification, "user": None},
        status_code=200 if verification else 400,
    )


@app.post("/reset-password")
async def reset_password(request: Request):
    form = await request.form()
    token = str(form.get("token", ""))
    password = str(form.get("password", ""))
    confirmation = str(form.get("confirm_password", ""))
    if not token or len(token) > 128:
        return render_page(request, "reset_password.html", {"token": "", "invalid": True, "error": "", "user": None}, status_code=400)
    if password != confirmation:
        return render_page(request, "reset_password.html", {"token": token, "invalid": False, "error": "Girdiğiniz şifreler eşleşmiyor.", "user": None}, status_code=400)
    if len(password) < PASSWORD_MIN_LENGTH or len(password) > PASSWORD_MAX_LENGTH:
        return render_page(request, "reset_password.html", {"token": token, "invalid": False, "error": "Şifreniz 8-128 karakter arasında olmalıdır.", "user": None}, status_code=400)
    new_password_hash = await anyio.to_thread.run_sync(hash_password, password)
    identifier = f"reset-password:{token}"
    with psycopg.connect(database_url(), row_factory=dict_row) as connection:
        with connection.transaction():
            verification = connection.execute(
                """DELETE FROM verification
                   WHERE identifier = %s AND "expiresAt" > now()
                   RETURNING value""",
                (identifier,),
            ).fetchone()
            if not verification:
                return render_page(request, "reset_password.html", {"token": "", "invalid": True, "error": "", "user": None}, status_code=400)
            user_id = verification["value"]
            account = connection.execute(
                """UPDATE account SET password = %s, "updatedAt" = now()
                   WHERE "userId" = %s AND "providerId" = 'credential'
                   RETURNING id""",
                (new_password_hash, user_id),
            ).fetchone()
            if not account:
                connection.execute(
                    """INSERT INTO account (id, "accountId", "providerId", "userId", password)
                       VALUES (%s, %s, 'credential', %s, %s)""",
                    (secrets.token_urlsafe(18), user_id, user_id, new_password_hash),
                )
            connection.execute("DELETE FROM python_auth_sessions WHERE user_id = %s", (user_id,))
            connection.execute('DELETE FROM "session" WHERE "userId" = %s', (user_id,))
    return RedirectResponse("/?notice=password-reset", status_code=303)


@app.post("/logout")
def logout(request: Request):
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        with psycopg.connect(database_url()) as connection:
            connection.execute(
                "DELETE FROM python_auth_sessions WHERE token_hash = %s",
                (hashlib.sha256(token.encode()).hexdigest(),),
            )
    response = RedirectResponse("/login", status_code=303)
    response.delete_cookie(SESSION_COOKIE, path="/", httponly=True, secure=secure_cookies(), samesite="lax")
    response.delete_cookie(CSRF_COOKIE, path="/", secure=secure_cookies(), samesite="lax")
    return response


@app.get("/health")
def health():
    return {"ok": True}


@app.get("/api/v1/customers")
@app.get("/api/customers")
def list_customers(user_id: str = Depends(require_authenticated_user)):
    with psycopg.connect(database_url(), row_factory=dict_row) as connection:
        rows = connection.execute(
            """SELECT id, name, email, phone, company, total_purchase, created_at
               FROM customers WHERE user_id = %s
               ORDER BY total_purchase DESC, created_at DESC""",
            (user_id,),
        ).fetchall()
    return {"customers": [customer_json(row) for row in rows]}


@app.post("/api/v1/customers", status_code=201)
@app.post("/api/customers", status_code=201)
async def create_customer(request: Request, user_id: str = Depends(require_authenticated_user)):
    customer = normalize_customer(await request_object(request))
    try:
        with psycopg.connect(database_url(), row_factory=dict_row) as connection:
            row = connection.execute(
                """INSERT INTO customers (user_id, name, email, phone, company, total_purchase)
                   VALUES (%s, %s, %s, %s, %s, %s)
                   ON CONFLICT (user_id, lower(email)) WHERE email IS NOT NULL AND email <> ''
                   DO NOTHING
                   RETURNING id, name, email, phone, company, total_purchase, created_at""",
                (user_id, customer["name"], customer["email"], customer["phone"],
                 customer["company"], customer["totalPurchase"]),
            ).fetchone()
    except UniqueViolation as error:
        raise HTTPException(status_code=409, detail="Bu e-posta adresi listenizde zaten kayıtlı.") from error
    if not row:
        raise HTTPException(status_code=409, detail="Bu e-posta adresi listenizde zaten kayıtlı.")
    return {"customer": customer_json(row)}


@app.post("/api/v1/customers/import")
@app.post("/api/customers/import")
async def import_customers(request: Request, user_id: str = Depends(require_authenticated_user)):
    body = await request_object(request)
    raw_customers = body.get("customers")
    if not isinstance(raw_customers, list) or not raw_customers:
        raise HTTPException(status_code=400, detail="Aktarılacak müşteri listesi boş.")
    if len(raw_customers) > 500:
        raise HTTPException(status_code=400, detail="Tek seferde en fazla 500 müşteri aktarabilirsiniz.")
    customers = [normalize_customer(customer) for customer in raw_customers]
    imported = []
    with psycopg.connect(database_url(), row_factory=dict_row) as connection:
        with connection.transaction():
            for customer in customers:
                row = connection.execute(
                    """INSERT INTO customers (user_id, name, email, phone, company, total_purchase)
                       VALUES (%s, %s, %s, %s, %s, %s)
                       ON CONFLICT (user_id, lower(email)) WHERE email IS NOT NULL AND email <> ''
                       DO NOTHING
                       RETURNING id, name, email, phone, company, total_purchase, created_at""",
                    (user_id, customer["name"], customer["email"], customer["phone"],
                     customer["company"], customer["totalPurchase"]),
                ).fetchone()
                if row:
                    imported.append(customer_json(row))
    return {"customers": imported, "imported": len(imported), "skipped": len(customers) - len(imported)}


@app.patch("/api/v1/customers/{customer_id}")
@app.patch("/api/customers/{customer_id}")
async def update_customer(customer_id: str, request: Request, user_id: str = Depends(require_authenticated_user)):
    customer_id = validate_uuid(customer_id, "Geçersiz müşteri kaydı.")
    customer = normalize_customer(await request_object(request))
    try:
        with psycopg.connect(database_url(), row_factory=dict_row) as connection:
            row = connection.execute(
                """UPDATE customers
                   SET name = %s, email = %s, phone = %s, company = %s, total_purchase = %s
                   WHERE id = %s AND user_id = %s
                   RETURNING id, name, email, phone, company, total_purchase, created_at""",
                (customer["name"], customer["email"], customer["phone"], customer["company"],
                 customer["totalPurchase"], customer_id, user_id),
            ).fetchone()
    except UniqueViolation as error:
        raise HTTPException(status_code=409, detail="Bu e-posta adresi başka bir müşterinizde zaten kayıtlı.") from error
    if not row:
        raise HTTPException(status_code=404, detail="Müşteri bulunamadı.")
    return {"customer": customer_json(row)}


@app.delete("/api/v1/customers/{customer_id}")
@app.delete("/api/customers/{customer_id}")
def delete_customer(customer_id: str, user_id: str = Depends(require_authenticated_user)):
    customer_id = validate_uuid(customer_id, "Geçersiz müşteri kaydı.")
    with psycopg.connect(database_url()) as connection:
        result = connection.execute(
            "DELETE FROM customers WHERE id = %s AND user_id = %s",
            (customer_id, user_id),
        )
    if result.rowcount == 0:
        raise HTTPException(status_code=404, detail="Müşteri bulunamadı.")
    return {"deleted": True}


@app.get("/api/v1/customers/{customer_id}/transactions")
@app.get("/api/customers/{customer_id}/transactions")
def list_transactions(customer_id: str, user_id: str = Depends(require_authenticated_user)):
    customer_id = validate_uuid(customer_id, "Geçersiz müşteri kaydı.")
    with psycopg.connect(database_url(), row_factory=dict_row) as connection:
        rows = connection.execute(
            """SELECT id, customer_id, type, item_name, amount, note, created_at
               FROM customer_transactions
               WHERE user_id = %s AND customer_id = %s
               ORDER BY created_at DESC LIMIT 100""",
            (user_id, customer_id),
        ).fetchall()
    return {"transactions": [transaction_json(row) for row in rows]}


@app.post("/api/v1/customers/{customer_id}/transactions", status_code=201)
@app.post("/api/customers/{customer_id}/transactions", status_code=201)
async def create_transaction(customer_id: str, request: Request, user_id: str = Depends(require_authenticated_user)):
    customer_id = validate_uuid(customer_id, "Geçersiz müşteri kaydı.")
    body = await request_object(request)
    transaction_type = body.get("type")
    if not isinstance(transaction_type, str) or transaction_type not in {"purchase", "return", "exchange"}:
        raise HTTPException(status_code=400, detail='İşlem türü "purchase", "return" veya "exchange" olmalıdır.')
    item_name = text_value(body.get("itemName"), "Ürün veya işlem açıklaması", 200, required=True)
    amount = decimal_value(body.get("amount", 0), "Tutar", Decimal("1000000000"))
    note = text_value(body.get("note"), "Not", 500)
    with psycopg.connect(database_url(), row_factory=dict_row) as connection:
        with connection.transaction():
            customer = connection.execute(
                """SELECT id, total_purchase FROM customers
                   WHERE id = %s AND user_id = %s FOR UPDATE""",
                (customer_id, user_id),
            ).fetchone()
            if not customer:
                raise HTTPException(status_code=404, detail="Müşteri bulunamadı.")
            current_total = Decimal(customer["total_purchase"])
            if transaction_type == "purchase":
                next_total = current_total + amount
            elif transaction_type == "return":
                next_total = max(Decimal(0), current_total - amount)
            else:
                next_total = max(Decimal(0), current_total + amount)
            transaction = connection.execute(
                """INSERT INTO customer_transactions (user_id, customer_id, type, item_name, amount, note)
                   VALUES (%s, %s, %s, %s, %s, %s)
                   RETURNING id, customer_id, type, item_name, amount, note, created_at""",
                (user_id, customer_id, transaction_type, item_name, amount, note or None),
            ).fetchone()
            updated_customer = connection.execute(
                """UPDATE customers SET total_purchase = %s
                   WHERE id = %s AND user_id = %s
                   RETURNING id, name, email, phone, company, total_purchase, created_at""",
                (next_total, customer_id, user_id),
            ).fetchone()
    return {"transaction": transaction_json(transaction), "customer": customer_json(updated_customer)}


@app.get("/api/v1/orders")
@app.get("/api/orders")
def list_orders(user_id: str = Depends(require_authenticated_user)):
    with psycopg.connect(database_url(), row_factory=dict_row) as connection:
        rows = connection.execute(ORDER_SELECT + " WHERE o.user_id = %s ORDER BY o.created_at DESC", (user_id,)).fetchall()
    return {"orders": [order_json(row) for row in rows]}


@app.get("/api/v1/reports")
@app.get("/api/reports")
def get_reports(user_id: str = Depends(require_authenticated_user)):
    with psycopg.connect(database_url(), row_factory=dict_row) as connection:
        overview = connection.execute(
            """SELECT
                 (SELECT count(*) FROM customers WHERE user_id = %s) AS customer_count,
                 count(*) AS order_count,
                 COALESCE(sum(amount), 0) AS order_value,
                 COALESCE(avg(amount), 0) AS average_order_value,
                 count(*) FILTER (
                   WHERE status <> 'delivered'
                     AND estimated_delivery < CURRENT_DATE
                 ) AS overdue_count,
                 count(*) FILTER (WHERE status = 'delivered') AS delivered_count
               FROM orders WHERE user_id = %s""",
            (user_id, user_id),
        ).fetchone()
        monthly_sales = connection.execute(
            """SELECT to_char(month_start, 'YYYY-MM') AS month,
                      COALESCE(sum(o.amount), 0) AS order_value,
                      count(o.id) AS order_count
               FROM generate_series(
                 date_trunc('month', CURRENT_DATE) - interval '11 months',
                 date_trunc('month', CURRENT_DATE),
                 interval '1 month'
               ) AS months(month_start)
               LEFT JOIN orders o
                 ON o.user_id = %s
                AND o.created_at >= month_start
                AND o.created_at < month_start + interval '1 month'
               GROUP BY month_start
               ORDER BY month_start""",
            (user_id,),
        ).fetchall()
        statuses = connection.execute(
            """SELECT status, count(*) AS order_count
               FROM orders WHERE user_id = %s GROUP BY status""",
            (user_id,),
        ).fetchall()
        segments = connection.execute(
            """WITH order_activity AS (
                 SELECT customer_id, user_id, count(*) AS order_count, max(created_at) AS last_order_at
                 FROM orders WHERE user_id = %s GROUP BY customer_id, user_id
               ), transaction_activity AS (
                 SELECT customer_id, user_id, count(*) AS transaction_count, max(created_at) AS last_transaction_at
                 FROM customer_transactions WHERE user_id = %s GROUP BY customer_id, user_id
               ), customer_segments AS (
                 SELECT c.id, c.name, c.total_purchase,
                        COALESCE(oa.order_count, 0) + COALESCE(ta.transaction_count, 0) AS activity_count,
                        GREATEST(
                          c.created_at,
                          COALESCE(oa.last_order_at, c.created_at),
                          COALESCE(ta.last_transaction_at, c.created_at)
                        ) AS last_activity,
                        CASE
                          WHEN c.total_purchase >= 10000
                               AND (COALESCE(oa.order_count, 0) + COALESCE(ta.transaction_count, 0)) > 0
                               AND GREATEST(
                                 COALESCE(oa.last_order_at, c.created_at),
                                 COALESCE(ta.last_transaction_at, c.created_at)
                               ) >= now() - interval '90 days' THEN 'vip'
                          WHEN (COALESCE(oa.order_count, 0) + COALESCE(ta.transaction_count, 0)) > 0
                               AND GREATEST(
                                 COALESCE(oa.last_order_at, c.created_at),
                                 COALESCE(ta.last_transaction_at, c.created_at)
                               ) < now() - interval '90 days' THEN 'at_risk'
                          WHEN (COALESCE(oa.order_count, 0) + COALESCE(ta.transaction_count, 0)) > 0 THEN 'active'
                          ELSE 'new'
                        END AS segment
                 FROM customers c
                 LEFT JOIN order_activity oa ON oa.customer_id = c.id AND oa.user_id = c.user_id
                 LEFT JOIN transaction_activity ta ON ta.customer_id = c.id AND ta.user_id = c.user_id
                 WHERE c.user_id = %s
               )
               SELECT id, name, total_purchase, activity_count, last_activity, segment
               FROM customer_segments
               ORDER BY total_purchase DESC, activity_count DESC, name
               LIMIT 10""",
            (user_id, user_id, user_id),
        ).fetchall()
        segment_counts = connection.execute(
            """WITH activity AS (
                 SELECT c.id, c.total_purchase,
                        COALESCE(oa.activity_count, 0) + COALESCE(ta.activity_count, 0) AS activity_count,
                        GREATEST(
                          COALESCE(oa.last_activity, c.created_at),
                          COALESCE(ta.last_activity, c.created_at)
                        ) AS last_activity
                 FROM customers c
                 LEFT JOIN (
                   SELECT customer_id, user_id, count(*) AS activity_count, max(created_at) AS last_activity
                   FROM orders WHERE user_id = %s GROUP BY customer_id, user_id
                 ) oa ON oa.customer_id = c.id AND oa.user_id = c.user_id
                 LEFT JOIN (
                   SELECT customer_id, user_id, count(*) AS activity_count, max(created_at) AS last_activity
                   FROM customer_transactions WHERE user_id = %s GROUP BY customer_id, user_id
                 ) ta ON ta.customer_id = c.id AND ta.user_id = c.user_id
                 WHERE c.user_id = %s
               )
               SELECT CASE
                        WHEN total_purchase >= 10000
                             AND activity_count > 0
                             AND last_activity >= now() - interval '90 days' THEN 'vip'
                        WHEN (activity_count > 0) AND last_activity < now() - interval '90 days' THEN 'at_risk'
                        WHEN activity_count > 0 THEN 'active'
                        ELSE 'new'
                      END AS segment,
                      count(*) AS customer_count
               FROM activity GROUP BY segment""",
            (user_id, user_id, user_id),
        ).fetchall()
        delivery_alerts = connection.execute(
            """SELECT a.id, a.message, a.estimated_delivery AS "estimatedDelivery",
                      a.created_at AS "createdAt", c.name AS "customerName", o.item_name AS "itemName"
               FROM order_delivery_alerts a
               JOIN orders o ON o.id = a.order_id AND o.user_id = a.user_id
               JOIN customers c ON c.id = o.customer_id AND c.user_id = o.user_id
               WHERE a.user_id = %s
               ORDER BY a.created_at DESC
               LIMIT 10""",
            (user_id,),
        ).fetchall()

    status_counts = {status: 0 for status in ORDER_STATUSES}
    for row in statuses:
        status_counts[row["status"]] = row["order_count"]
    segment_totals = {"vip": 0, "active": 0, "at_risk": 0, "new": 0}
    for row in segment_counts:
        segment_totals[row["segment"]] = row["customer_count"]

    order_count = overview["order_count"]
    delivered_count = overview["delivered_count"]
    return {
        "overview": {
            "customerCount": overview["customer_count"],
            "orderCount": order_count,
            "orderValue": float(overview["order_value"]),
            "averageOrderValue": float(overview["average_order_value"]),
            "overdueCount": overview["overdue_count"],
            "deliveryRate": round(delivered_count / order_count * 100, 1) if order_count else 0,
        },
        "monthlySales": [
            {"month": row["month"], "orderValue": float(row["order_value"]), "orderCount": row["order_count"]}
            for row in monthly_sales
        ],
        "orderStatuses": status_counts,
        "customerSegments": segment_totals,
        "topCustomers": [
            {
                "id": str(row["id"]),
                "name": row["name"],
                "totalPurchase": float(row["total_purchase"]),
                "activityCount": row["activity_count"],
                "lastActivity": row["last_activity"].isoformat(),
                "segment": row["segment"],
            }
            for row in segments
        ],
        "deliveryAlerts": [
            {
                "id": str(row["id"]),
                "customerName": row["customerName"],
                "itemName": row["itemName"],
                "message": row["message"],
                "estimatedDelivery": row["estimatedDelivery"].isoformat(),
                "createdAt": row["createdAt"].isoformat(),
            }
            for row in delivery_alerts
        ],
    }


@app.post("/api/v1/internal/delivery-check")
def daily_delivery_check(_: None = Depends(require_internal_token)):
    return create_delivery_alerts()


@app.post("/api/v1/orders", status_code=201)
@app.post("/api/orders", status_code=201)
async def create_order(request: Request, user_id: str = Depends(require_authenticated_user)):
    body = await request_object(request)
    customer_id = validate_uuid(body.get("customerId"), "Lütfen geçerli bir müşteri seçin.")
    item_name = text_value(body.get("itemName"), "Sipariş açıklaması", 200, required=True)
    amount = decimal_value(body.get("amount"), "Sipariş tutarı", Decimal("9999999999.99"))
    delivery_code = text_value(body.get("deliveryCode"), "Teslimat kodu", 80) or "*****"
    raw_days = body.get("estimatedDeliveryDays")
    if raw_days in (None, ""):
        estimated_days = None
    elif isinstance(raw_days, bool) or not isinstance(raw_days, int) or not 0 <= raw_days <= 365:
        raise HTTPException(status_code=400, detail="Tahmini teslim süresi 0 ile 365 gün arasında tam sayı olmalıdır.")
    else:
        estimated_days = raw_days
    with psycopg.connect(database_url(), row_factory=dict_row) as connection:
        with connection.transaction():
            customer = connection.execute(
                "SELECT id FROM customers WHERE id = %s AND user_id = %s",
                (customer_id, user_id),
            ).fetchone()
            if not customer:
                raise HTTPException(status_code=404, detail="Seçilen müşteri bulunamadı.")
            inserted = connection.execute(
                """INSERT INTO orders
                     (user_id, customer_id, item_name, amount, delivery_code,
                      estimated_delivery_days, estimated_delivery)
                   VALUES (%s, %s, %s, %s, %s, %s,
                     CASE WHEN %s::integer IS NULL THEN NULL ELSE CURRENT_DATE + %s END)
                   RETURNING id""",
                (user_id, customer_id, item_name, amount, delivery_code,
                 estimated_days, estimated_days, estimated_days),
            ).fetchone()
            row = get_order(connection, user_id, str(inserted["id"]))
    return JSONResponse(status_code=201, content=jsonable_encoder({"order": order_json(row)}))


@app.patch("/api/v1/orders/{order_id}")
@app.patch("/api/orders/{order_id}")
async def update_order(order_id: str, request: Request, user_id: str = Depends(require_authenticated_user)):
    order_id = validate_uuid(order_id, "Geçersiz sipariş numarası.")
    body = await request_object(request)
    status = body.get("status")
    if not isinstance(status, str) or status not in ORDER_STATUSES:
        raise HTTPException(status_code=400, detail="Geçerli bir sipariş durumu seçin.")
    if "deliveryCode" in body and not isinstance(body["deliveryCode"], str):
        raise HTTPException(status_code=400, detail="Teslimat kodu metin biçiminde olmalıdır.")
    delivery_code = text_value(body.get("deliveryCode"), "Teslimat kodu", 80) if "deliveryCode" in body else None
    if delivery_code == "":
        delivery_code = None
    notification = None
    with psycopg.connect(database_url(), row_factory=dict_row) as connection:
        with connection.transaction():
            previous = connection.execute(
                """SELECT o.status, o.delivery_code, c.name AS customer_name
                   FROM orders o
                   JOIN customers c ON c.id = o.customer_id AND c.user_id = o.user_id
                   WHERE o.id = %s AND o.user_id = %s
                   FOR UPDATE OF o""",
                (order_id, user_id),
            ).fetchone()
            if not previous:
                raise HTTPException(status_code=404, detail="Sipariş bulunamadı.")
            status_changed = previous["status"] != status
            connection.execute(
                """UPDATE orders SET status = %s,
                     delivery_code = COALESCE(%s, delivery_code),
                     updated_at = now()
                   WHERE id = %s AND user_id = %s""",
                (status, delivery_code, order_id, user_id),
            )
            if status_changed:
                message = f"Sayın {previous['customer_name']}, {NOTIFICATION_MESSAGES[status]}"
                if status == "shipped":
                    message = (
                        f"Sayın {previous['customer_name']}, siparişiniz kargoya verilmiştir. "
                        f"Siparişinizi {delivery_code or previous['delivery_code'] or '*****'} kodu ile gün içinde teslim alabilirsiniz."
                    )
                connection.execute(
                    """INSERT INTO order_status_notifications
                         (user_id, order_id, previous_status, new_status, message, channel)
                       VALUES (%s, %s, %s, %s, %s, 'demo')""",
                    (user_id, order_id, previous["status"], status, message),
                )
                notification = {"logged": True, "simulation": True}
            row = get_order(connection, user_id, order_id)
    return {"order": order_json(row), "notification": notification}


@app.post("/api/v1/demo-messages")
@app.post("/api/sms")
async def simulate_messages(request: Request, user_id: str = Depends(require_authenticated_user)):
    body = await request_object(request)
    raw_ids = body.get("customerIds")
    message = text_value(body.get("message"), "Mesaj", 1000, required=True)
    if any(ord(char) < 32 and char not in "\t\n" for char in message):
        raise HTTPException(status_code=400, detail="Mesaj geçersiz karakterler içeremez.")
    if body.get("consentConfirmed") is not True:
        raise HTTPException(status_code=400, detail="SMS göndermeden önce alıcı izinlerini doğrulayın.")
    if not isinstance(raw_ids, list) or not raw_ids or len(raw_ids) > 500:
        raise HTTPException(status_code=400, detail="1 ile 500 arasında geçerli müşteri seçin.")
    customer_ids = list(dict.fromkeys(validate_uuid(value, "Geçersiz müşteri numarası.") for value in raw_ids))
    with psycopg.connect(database_url(), row_factory=dict_row) as connection:
        rows = connection.execute(
            "SELECT id, phone FROM customers WHERE user_id = %s AND id = ANY(%s::uuid[])",
            (user_id, customer_ids),
        ).fetchall()
    if len(rows) != len(customer_ids):
        raise HTTPException(status_code=404, detail="Seçilen müşteriler bulunamadı.")
    for row in rows:
        digits = re.sub(r"\D", "", row["phone"] or "")
        if digits.startswith("0090"):
            digits = digits[4:]
        elif digits.startswith("90") and len(digits) == 12:
            digits = digits[2:]
        if digits.startswith("0") and len(digits) == 11:
            digits = digits[1:]
        if not re.fullmatch(r"5\d{9}", digits):
            raise HTTPException(
                status_code=400,
                detail="Seçilen müşterilerden birinin telefonu geçersiz. Türkiye cep numaralarını 05xx xxx xx xx biçiminde kontrol edin.",
            )
    return {
        "sent": len(customer_ids),
        "simulation": True,
        "jobId": f"DEMO-{secrets.randbelow(900000) + 100000}",
        "message": "Demo modunda simüle edildi; gerçek SMS gönderilmedi.",
    }


def json_request(body: dict[str, Any], path: str = "/", method: str = "POST") -> Request:
    payload = json.dumps(body).encode()
    consumed = False

    async def receive():
        nonlocal consumed
        if consumed:
            return {"type": "http.request", "body": b"", "more_body": False}
        consumed = True
        return {"type": "http.request", "body": payload, "more_body": False}

    scope = {
        "type": "http",
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "query_string": b"",
        "headers": [(b"content-type", b"application/json")],
        "client": ("127.0.0.1", 0),
        "server": ("localhost", 8000),
        "root_path": "",
    }
    return Request(scope, receive)


def redirect_with_flash(path: str, notice: str | None = None, error: str | None = None):
    values = []
    if notice:
        values.append(f"notice={quote(notice)}")
    if error:
        values.append(f"error={quote(error)}")
    suffix = f"?{'&'.join(values)}" if values else ""
    return RedirectResponse(f"{path}{suffix}", status_code=303)


def form_error_redirect(path: str, error: Exception):
    if isinstance(error, HTTPException):
        message = str(error.detail)
    else:
        logging.getLogger("python-service").exception("Browser form action failed")
        message = "İşlem tamamlanamadı. Lütfen tekrar deneyin."
    return redirect_with_flash(path, error=message)


def customer_form_values(form: Any) -> dict[str, Any]:
    return {
        "name": form.get("name", ""),
        "email": form.get("email", ""),
        "phone": form.get("phone", ""),
        "company": form.get("company", ""),
        "totalPurchase": form.get("totalPurchase", "0"),
    }


@app.get("/customers")
def customers_page(request: Request):
    session = get_python_session(request)
    if not session:
        return RedirectResponse("/login", status_code=303)
    user_id = session["id"]
    search = request.query_params.get("q", "").strip()[:100]
    customer_filter = request.query_params.get("filter", "all")
    sort = request.query_params.get("sort", "created")
    direction = request.query_params.get("direction", "desc")
    sort_columns = {"created": "created_at", "name": "lower(name)", "value": "total_purchase"}
    if sort not in sort_columns:
        sort = "created"
    if direction not in {"asc", "desc"}:
        direction = "desc"
    where = ["user_id = %s"]
    parameters: list[Any] = [user_id]
    if search:
        where.append("(name ILIKE %s OR email ILIKE %s OR phone ILIKE %s OR company ILIKE %s)")
        search_pattern = f"%{search}%"
        parameters.extend([search_pattern] * 4)
    if customer_filter == "vip":
        where.append("total_purchase >= 10000")
    elif customer_filter == "new":
        where.append("created_at >= now() - interval '30 days'")
    query = " AND ".join(where)
    with psycopg.connect(database_url(), row_factory=dict_row) as connection:
        customers = connection.execute(
            f"""SELECT id, name, email, phone, company, total_purchase, created_at
                FROM customers WHERE {query}
                ORDER BY {sort_columns[sort]} {direction.upper()}, created_at DESC
                LIMIT 500""",
            parameters,
        ).fetchall()
        stats = connection.execute(
            """SELECT count(*) AS total,
                      COALESCE(sum(total_purchase), 0) AS value,
                      count(*) FILTER (
                        WHERE regexp_replace(phone, '[^0-9]', '', 'g') ~ '^(0090|90)?0?5[0-9]{9}$'
                      ) AS sms_count
               FROM customers WHERE user_id = %s""",
            (user_id,),
        ).fetchone()
    rows = [customer_json(row) for row in customers]
    context = {
        "user": session,
        "active": "customers",
        "customers": rows,
        "total_customers": stats["total"],
        "total_value": float(stats["value"]),
        "sms_count": stats["sms_count"],
        "search": search,
        "customer_filter": customer_filter,
        "sort": sort,
        "direction": direction,
        "notice": request.query_params.get("notice", ""),
        "error": request.query_params.get("error", ""),
    }
    return render_page(request, "customers.html", context)


@app.get("/customers/{customer_id}")
def customer_detail_page(request: Request, customer_id: str):
    session = get_python_session(request)
    if not session:
        return RedirectResponse("/login", status_code=303)
    customer_id = validate_uuid(customer_id, "Geçersiz müşteri kaydı.")
    with psycopg.connect(database_url(), row_factory=dict_row) as connection:
        customer = connection.execute(
            """SELECT id, name, email, phone, company, total_purchase, created_at
               FROM customers WHERE id = %s AND user_id = %s""",
            (customer_id, session["id"]),
        ).fetchone()
        if not customer:
            raise HTTPException(status_code=404, detail="Müşteri bulunamadı.")
        transactions = connection.execute(
            """SELECT id, customer_id, type, item_name, amount, note, created_at
               FROM customer_transactions
               WHERE customer_id = %s AND user_id = %s
               ORDER BY created_at DESC LIMIT 100""",
            (customer_id, session["id"]),
        ).fetchall()
    return render_page(
        request,
        "customer_detail.html",
        {
            "user": session,
            "active": "customers",
            "customer": customer_json(customer),
            "transactions": [transaction_json(row) for row in transactions],
            "notice": request.query_params.get("notice", ""),
            "error": request.query_params.get("error", ""),
        },
    )


@app.get("/orders")
def orders_page(request: Request):
    session = get_python_session(request)
    if not session:
        return RedirectResponse("/login", status_code=303)
    with psycopg.connect(database_url(), row_factory=dict_row) as connection:
        customer_rows = connection.execute(
            "SELECT id, name FROM customers WHERE user_id = %s ORDER BY name",
            (session["id"],),
        ).fetchall()
        order_rows = connection.execute(
            ORDER_SELECT + " WHERE o.user_id = %s ORDER BY o.created_at DESC LIMIT 500",
            (session["id"],),
        ).fetchall()
    orders = []
    for row in order_rows:
        order = order_json(row)
        order["overdue"] = row["isOverdue"]
        order["message"] = f"Sayın {order['customerName']}, {NOTIFICATION_MESSAGES.get(order['status'], 'Siparişiniz güncellendi.')}"
        digits = re.sub(r"\D", "", order.get("customerPhone") or "")
        if digits.startswith("0090"):
            digits = digits[4:]
        elif digits.startswith("90") and len(digits) == 12:
            digits = digits[2:]
        if digits.startswith("0") and len(digits) == 11:
            digits = digits[1:]
        if re.fullmatch(r"5\d{9}", digits):
            order["sms_url"] = f"sms:0{digits}?body={quote(order['message'])}"
            order["whatsapp_url"] = f"https://wa.me/90{digits}?text={quote(order['message'])}"
        else:
            order["sms_url"] = ""
            order["whatsapp_url"] = ""
        orders.append(order)
    return render_page(
        request,
        "orders.html",
        {
            "user": session,
            "active": "orders",
            "orders": orders,
            "customers": [{"id": str(row["id"]), "name": row["name"]} for row in customer_rows],
            "statuses": ORDER_STATUSES,
            "status_labels": {
                "order_received": "Sipariş alındı",
                "preparing": "Hazırlanıyor",
                "shipped": "Kargoda",
                "delivered": "Teslim edildi",
            },
            "notice": request.query_params.get("notice", ""),
            "error": request.query_params.get("error", ""),
        },
    )


@app.get("/reports")
def reports_page(request: Request):
    session = get_python_session(request)
    if not session:
        return RedirectResponse("/login", status_code=303)
    reports = get_reports(session["id"])
    return render_page(
        request,
        "reports.html",
        {
            "user": session,
            "active": "reports",
            "reports": reports,
            "notice": request.query_params.get("notice", ""),
            "error": request.query_params.get("error", ""),
        },
    )


@app.post("/customers/create")
async def customer_create_form(request: Request):
    session = get_python_session(request)
    if not session:
        return RedirectResponse("/login", status_code=303)
    form = await request.form()
    try:
        await create_customer(json_request(customer_form_values(form)), session["id"])
    except Exception as error:
        return form_error_redirect("/", error)
    return redirect_with_flash("/", notice="Müşteri kaydedildi.")


@app.post("/customers/{customer_id}/update")
async def customer_update_form(request: Request, customer_id: str):
    session = get_python_session(request)
    if not session:
        return RedirectResponse("/login", status_code=303)
    form = await request.form()
    try:
        await update_customer(customer_id, json_request(customer_form_values(form), method="PATCH"), session["id"])
    except Exception as error:
        return form_error_redirect(f"/customers/{quote(customer_id)}", error)
    return redirect_with_flash(f"/customers/{quote(customer_id)}", notice="Müşteri bilgileri güncellendi.")


@app.post("/customers/{customer_id}/delete")
def customer_delete_form(request: Request, customer_id: str):
    session = get_python_session(request)
    if not session:
        return RedirectResponse("/login", status_code=303)
    try:
        delete_customer(customer_id, session["id"])
    except Exception as error:
        return form_error_redirect(f"/customers/{quote(customer_id)}", error)
    return redirect_with_flash("/", notice="Müşteri silindi.")


@app.post("/customers/{customer_id}/transactions/create")
async def transaction_create_form(request: Request, customer_id: str):
    session = get_python_session(request)
    if not session:
        return RedirectResponse("/login", status_code=303)
    form = await request.form()
    body = {
        "type": form.get("type"),
        "itemName": form.get("itemName"),
        "amount": form.get("amount"),
        "note": form.get("note", ""),
    }
    try:
        await create_transaction(
            customer_id,
            json_request(body, method="POST"),
            session["id"],
        )
    except Exception as error:
        return form_error_redirect(f"/customers/{quote(customer_id)}", error)
    return redirect_with_flash(f"/customers/{quote(customer_id)}", notice="İşlem kaydedildi.")


@app.post("/customers/import")
async def customer_import_form(request: Request):
    session = get_python_session(request)
    if not session:
        return RedirectResponse("/login", status_code=303)
    form = await request.form()
    upload = form.get("file")
    if not upload or not hasattr(upload, "read"):
        return redirect_with_flash("/", error="İçe aktarılacak CSV dosyasını seçin.")
    content = await upload.read(2_000_001)
    if len(content) > 2_000_000:
        return redirect_with_flash("/", error="CSV dosyası en fazla 2 MB olabilir.")
    try:
        text = content.decode("utf-8-sig")
        reader = csv.DictReader(io.StringIO(text))
        if not reader.fieldnames:
            raise HTTPException(status_code=400, detail="CSV dosyasında sütun başlıkları bulunamadı.")
        normalized_headers = {
            re.sub(r"[\s_-]+", "", header.strip().lower()): header
            for header in reader.fieldnames
            if header
        }
        aliases = {
            "name": ("name", "ad", "adsoyad", "müşteri", "customer"),
            "email": ("email", "eposta", "e-posta"),
            "phone": ("phone", "telefon", "tel"),
            "company": ("company", "şirket", "sirket", "firma"),
            "totalPurchase": ("totalpurchase", "toplamalışveriş", "toplamharcama", "purchase"),
        }
        columns = {
            key: next((normalized_headers[name] for name in names if name in normalized_headers), None)
            for key, names in aliases.items()
        }
        if not columns["name"]:
            raise HTTPException(status_code=400, detail="CSV dosyasında ad veya name sütunu bulunmalıdır.")
        raw_customers = []
        for row in reader:
            if not any((value or "").strip() for value in row.values()):
                continue
            customer = {
                key: (row.get(column, "") if column else "")
                for key, column in columns.items()
            }
            amount = str(customer["totalPurchase"]).strip()
            if "," in amount:
                if "." in amount:
                    if amount.rfind(",") > amount.rfind("."):
                        amount = amount.replace(".", "").replace(",", ".")
                    else:
                        amount = amount.replace(",", "")
                else:
                    amount = amount.replace(",", ".")
            customer["totalPurchase"] = amount or "0"
            raw_customers.append(customer)
            if len(raw_customers) > 500:
                raise HTTPException(status_code=400, detail="Tek seferde en fazla 500 müşteri aktarabilirsiniz.")
        result = await import_customers(
            json_request({"customers": raw_customers}),
            session["id"],
        )
    except (UnicodeDecodeError, csv.Error) as error:
        return form_error_redirect("/", error)
    except Exception as error:
        return form_error_redirect("/", error)
    return redirect_with_flash(
        "/",
        notice=f"{result['imported']} müşteri aktarıldı; {result['skipped']} kayıt atlandı.",
    )


@app.post("/demo-messages")
async def customer_demo_message_form(request: Request):
    session = get_python_session(request)
    if not session:
        return RedirectResponse("/login", status_code=303)
    form = await request.form()
    try:
        await simulate_messages(
            json_request({
                "customerIds": form.getlist("customerIds"),
                "message": form.get("message", ""),
                "consentConfirmed": form.get("consentConfirmed") == "on",
            }),
            session["id"],
        )
    except Exception as error:
        return form_error_redirect("/customers", error)
    return redirect_with_flash("/customers", notice="Demo gönderimi simüle edildi; gerçek SMS gönderilmedi.")


@app.post("/orders/create")
async def order_create_form(request: Request):
    session = get_python_session(request)
    if not session:
        return RedirectResponse("/login", status_code=303)
    form = await request.form()
    raw_days = str(form.get("estimatedDeliveryDays", "")).strip()
    try:
        days = int(raw_days) if raw_days else None
    except ValueError:
        return redirect_with_flash("/orders", error="Tahmini teslim süresini gün cinsinden tam sayı girin.")
    body = {
        "customerId": form.get("customerId"),
        "itemName": form.get("itemName"),
        "amount": form.get("amount"),
        "deliveryCode": form.get("deliveryCode", ""),
        "estimatedDeliveryDays": days,
    }
    try:
        await create_order(json_request(body), session["id"])
    except Exception as error:
        return form_error_redirect("/orders", error)
    return redirect_with_flash("/orders", notice="Sipariş oluşturuldu.")


@app.post("/orders/{order_id}/status")
async def order_status_form(request: Request, order_id: str):
    session = get_python_session(request)
    if not session:
        return RedirectResponse("/login", status_code=303)
    form = await request.form()
    body = {"status": form.get("status"), "deliveryCode": form.get("deliveryCode", "")}
    try:
        await update_order(order_id, json_request(body, method="PATCH"), session["id"])
    except Exception as error:
        return form_error_redirect("/orders", error)
    return redirect_with_flash("/orders", notice="Sipariş durumu güncellendi.")


@app.post("/orders/{order_id}/message")
async def order_message_form(request: Request, order_id: str):
    session = get_python_session(request)
    if not session:
        return RedirectResponse("/login", status_code=303)
    form = await request.form()
    message = str(form.get("message", "")).strip()
    try:
        await simulate_messages(
            json_request({
                "customerIds": [form.get("customerId")],
                "message": message,
                "consentConfirmed": form.get("consentConfirmed") == "on",
            }),
            session["id"],
        )
    except Exception as error:
        return form_error_redirect("/orders", error)
    return redirect_with_flash("/orders", notice="Demo bildirimi kaydedildi; gerçek SMS gönderilmedi.")


def require_cron_secret(request: Request) -> None:
    expected = os.getenv("CRON_SECRET", "")
    authorization = request.headers.get("authorization", "")
    supplied = authorization[7:] if authorization.startswith("Bearer ") else ""
    if not expected or not supplied or not hmac.compare_digest(supplied, expected):
        raise HTTPException(status_code=401, detail="Yetkisiz cron isteği.")


def create_delivery_alerts() -> dict[str, Any]:
    with psycopg.connect(database_url(), row_factory=dict_row) as connection:
        created = connection.execute(
            """INSERT INTO order_delivery_alerts
                 (user_id, order_id, estimated_delivery, message, channel)
               SELECT o.user_id, o.id, o.estimated_delivery,
                      'Sayın ' || c.name || ', siparişinizin tahmini teslim tarihi geçmiştir. '
                      || %s || ' ' || %s,
                      'demo'
               FROM orders o
               JOIN customers c ON c.id = o.customer_id AND c.user_id = o.user_id
               WHERE o.status <> 'delivered'
                 AND o.estimated_delivery < CURRENT_DATE
               ON CONFLICT (order_id, estimated_delivery) DO NOTHING
               RETURNING id""",
            (DELAY_APOLOGY, DELAY_PROMISE),
        ).fetchall()
    return {"created": len(created), "simulation": True}


@app.get("/api/cron/delivery-check")
def vercel_delivery_check(request: Request):
    require_cron_secret(request)
    return create_delivery_alerts()
