import logging
from typing import Any
from urllib.parse import quote

from fastapi import HTTPException, Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates


from config import SERVICE_ROOT
from security import csrf_token_for, set_csrf_cookie

templates = Jinja2Templates(directory=str(SERVICE_ROOT / "templates"))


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
