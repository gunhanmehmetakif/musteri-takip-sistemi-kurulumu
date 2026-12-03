import os
import re
from pathlib import Path
from urllib.parse import urlsplit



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

NOTIFICATION_MESSAGES = {
    "order_received": "siparişiniz alınmıştır.",
    "preparing": "siparişiniz hazırlanmaktadır.",
    "shipped": "siparişiniz kargoya verilmiştir.",
    "delivered": "siparişiniz teslim edilmiştir. Mutlu günlerde kullanın.",
}


def database_url() -> str:
    value = os.getenv("DATABASE_URL")
    if not value:
        raise RuntimeError("DATABASE_URL is not configured.")
    return value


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
