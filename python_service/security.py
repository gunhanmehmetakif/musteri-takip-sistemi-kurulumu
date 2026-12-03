import hashlib
import hmac
import os
import re
import secrets
import smtplib
import unicodedata
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from html import escape
from typing import Any
from urllib.parse import urlsplit

from fastapi import Header, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from fastapi.templating import Jinja2Templates
from psycopg.rows import dict_row
from starlette.types import Message, Receive


from db import connect
from config import CSRF_COOKIE, SESSION_COOKIE, SESSION_MAX_AGE, PASSWORD_SCRYPT, SERVICE_ROOT, database_url, secure_cookies, trusted_origins

error_templates = Jinja2Templates(directory=str(SERVICE_ROOT / "templates"))


def browser_error(request: Request, status_code: int, detail: str):
    if not request.url.path.startswith("/api/") and "text/html" in request.headers.get("accept", ""):
        return error_templates.TemplateResponse(
            request=request,
            name="error.html",
            context={"message": detail, "status_code": status_code},
            status_code=status_code,
        )
    return JSONResponse(status_code=status_code, content={"error": detail})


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
    with connect(database_url(), row_factory=dict_row) as connection:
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
                return browser_error(request, 403, "Güvenilmeyen istek kaynağı.")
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
                return browser_error(request, 403, "Güvenlik doğrulaması başarısız. Sayfayı yenileyip tekrar deneyin.")
            if form_body is not None:
                request._receive = replay_request_body(form_body)

    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    if secure_cookies():
        response.headers.setdefault("Strict-Transport-Security", "max-age=63072000")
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
    with connect(database_url(), row_factory=dict_row) as connection:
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
    with connect(database_url()) as connection:
        connection.execute(
            "DELETE FROM python_auth_attempts WHERE action = %s AND key_hash = %s",
            (action, auth_attempt_key(action, email)),
        )


def create_python_session(user_id: str) -> tuple[str, str]:
    token = secrets.token_urlsafe(32)
    csrf_token = secrets.token_urlsafe(32)
    expires_at = datetime.now(timezone.utc) + timedelta(seconds=SESSION_MAX_AGE)
    with connect(database_url()) as connection:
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
