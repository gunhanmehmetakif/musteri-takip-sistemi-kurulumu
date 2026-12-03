import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from config import SERVICE_ROOT, validate_runtime_config
from db import apply_migrations
from security import protect_browser_requests
from routers import auth, customers, orders, reports, cron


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
