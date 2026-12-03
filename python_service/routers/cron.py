import hmac
import os

from fastapi import APIRouter, Depends, HTTPException, Request


from security import require_internal_token
from services import alerts as alert_services

internal_router = APIRouter()
router = APIRouter()


def require_cron_secret(request: Request) -> None:
    expected = os.getenv("CRON_SECRET", "")
    authorization = request.headers.get("authorization", "")
    supplied = authorization[7:] if authorization.startswith("Bearer ") else ""
    if not expected or not supplied or not hmac.compare_digest(supplied, expected):
        raise HTTPException(status_code=401, detail="Yetkisiz cron isteği.")


@internal_router.post("/api/v1/internal/delivery-check")
def daily_delivery_check(_: None = Depends(require_internal_token)):
    return alert_services.create_delivery_alerts()

@router.get("/api/cron/delivery-check")
def vercel_delivery_check(request: Request):
    require_cron_secret(request)
    return alert_services.create_delivery_alerts()
