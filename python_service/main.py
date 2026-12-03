import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from config import SERVICE_ROOT, validate_runtime_config
from security import browser_error, protect_browser_requests
from routers import auth, customers, orders, reports, cron


@asynccontextmanager
async def lifespan(_: FastAPI):
    validate_runtime_config()
    yield


app = FastAPI(title="Müşteri360", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)

app.mount("/static", StaticFiles(directory=str(SERVICE_ROOT / "static")), name="static")


@app.exception_handler(StarletteHTTPException)
async def http_error_response(request: Request, error: StarletteHTTPException):
    detail = error.detail if isinstance(error.detail, str) else "İstek tamamlanamadı."
    browser_detail = "Sayfa bulunamadı." if error.status_code == 404 and detail == "Not Found" else detail
    if error.status_code >= 500:
        browser_detail = "İşlem tamamlanamadı."
    if not request.url.path.startswith("/api/") and "text/html" in request.headers.get("accept", ""):
        return browser_error(request, error.status_code, browser_detail)
    return browser_error(request, error.status_code, detail)


@app.exception_handler(Exception)
async def unexpected_error_response(request: Request, error: Exception):
    logging.getLogger("python-service").error("Unhandled Python API error: %s", type(error).__name__)
    return browser_error(request, 500, "İşlem tamamlanamadı.")


app.middleware("http")(protect_browser_requests)
app.include_router(auth.router)
app.include_router(customers.api_router)
app.include_router(orders.list_router)
app.include_router(reports.api_router)
app.include_router(cron.internal_router)
app.include_router(orders.api_router)
app.include_router(orders.messages_router)
app.include_router(customers.pages_router)
app.include_router(orders.pages_router)
app.include_router(reports.pages_router)
app.include_router(customers.forms_router)
app.include_router(orders.forms_router)
app.include_router(cron.router)
