import hashlib
import logging
import os
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

import anyio
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import RedirectResponse
from psycopg.errors import UniqueViolation
from psycopg.rows import dict_row


from config import PASSWORD_MIN_LENGTH, PASSWORD_MAX_LENGTH, SESSION_COOKIE, CSRF_COOKIE, database_url, secure_cookies
from db import connect
from security import get_python_session, consume_auth_attempt, clear_auth_attempts, verify_password, hash_password, create_python_session, set_session_cookies, current_origin_url, send_password_reset_email
from templating import render_page, auth_page
from validation import normalize_email

router = APIRouter()

async def request_object(request: Request) -> dict[str, Any]:
    try:
        value = await request.json()
    except Exception as error:
        raise HTTPException(status_code=400, detail="Geçerli bir JSON isteği gönderin.") from error
    if not isinstance(value, dict):
        raise HTTPException(status_code=400, detail="Geçersiz istek bilgisi.")
    return value


@router.get("/")
def home(request: Request):
    if not get_python_session(request):
        notice = "Şifreniz güncellendi. Yeni şifrenizle giriş yapabilirsiniz." if request.query_params.get("notice") == "password-reset" else ""
        return auth_page(request, notice=notice)
    from routers.customers import customers_page
    return customers_page(request)


@router.get("/login")
def login_page(request: Request):
    mode = request.query_params.get("mode", "signin")
    if get_python_session(request):
        return RedirectResponse("/", status_code=303)
    return auth_page(request, mode=mode)


@router.post("/login")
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

    with connect(database_url(), row_factory=dict_row) as connection:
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


@router.post("/signup")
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
        with connect(database_url()) as connection:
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


@router.post("/forgot-password")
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

    with connect(database_url(), row_factory=dict_row) as connection:
        user = connection.execute(
            'SELECT id, name, email FROM "user" WHERE lower(email) = %s',
            (email,),
        ).fetchone()
    if user:
        token = secrets.token_urlsafe(24)
        identifier = f"reset-password:{token}"
        expires_at = datetime.now(timezone.utc) + timedelta(hours=1)
        with connect(database_url()) as connection:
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
            with connect(database_url()) as connection:
                connection.execute("DELETE FROM verification WHERE identifier = %s", (identifier,))
            return auth_page(request, mode="forgot", error="Şifre sıfırlama e-postası gönderilemedi. Lütfen daha sonra tekrar deneyin.", status_code=502)
    return auth_page(
        request,
        mode="forgot",
        notice="E-posta adresiniz sistemimizde kayıtlıysa şifre sıfırlama bağlantısı gönderildi. Gelen kutunuzu kontrol edin.",
    )


@router.get("/reset-password")
def reset_password_page(request: Request, token: str = ""):
    if not token or len(token) > 128:
        return render_page(request, "reset_password.html", {"token": "", "invalid": True, "user": None}, status_code=400)
    with connect(database_url(), row_factory=dict_row) as connection:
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


@router.post("/reset-password")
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
    with connect(database_url(), row_factory=dict_row) as connection:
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


@router.post("/logout")
def logout(request: Request):
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        with connect(database_url()) as connection:
            connection.execute(
                "DELETE FROM python_auth_sessions WHERE token_hash = %s",
                (hashlib.sha256(token.encode()).hexdigest(),),
            )
    response = RedirectResponse("/login", status_code=303)
    response.delete_cookie(SESSION_COOKIE, path="/", httponly=True, secure=secure_cookies(), samesite="lax")
    response.delete_cookie(CSRF_COOKIE, path="/", secure=secure_cookies(), samesite="lax")
    return response


@router.get("/health")
def health():
    return {"ok": True}
