import hmac
import logging
import os
import re
import secrets
from contextlib import asynccontextmanager
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any
from uuid import UUID

import psycopg
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from psycopg.errors import UniqueViolation
from psycopg.rows import dict_row


UUID_PATTERN = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$",
    re.IGNORECASE,
)
ORDER_STATUSES = {"order_received", "preparing", "shipped", "delivered"}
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
    migration_path = Path(__file__).parent / "migrations" / "001_order_delivery_and_notifications.sql"
    migration = migration_path.read_text(encoding="utf-8")
    with psycopg.connect(database_url()) as connection:
        with connection.transaction():
            for statement in migration.split(";"):
                if statement.strip():
                    connection.execute(statement)


@asynccontextmanager
async def lifespan(_: FastAPI):
    apply_migrations()
    yield


app = FastAPI(title="Müşteri360 business API", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)


@app.exception_handler(HTTPException)
async def http_error_response(_: Request, error: HTTPException):
    detail = error.detail if isinstance(error.detail, str) else "İstek tamamlanamadı."
    return JSONResponse(status_code=error.status_code, content={"error": detail})


@app.exception_handler(Exception)
async def unexpected_error_response(_: Request, error: Exception):
    logging.getLogger("python-service").error("Unhandled Python API error: %s", type(error).__name__)
    return JSONResponse(status_code=500, content={"error": "İşlem tamamlanamadı."})


def require_internal_user(
    internal_token: str | None = Header(default=None, alias="X-Internal-Token"),
    user_id: str | None = Header(default=None, alias="X-User-Id"),
) -> str:
    expected = os.getenv("PYTHON_API_SECRET", "")
    if not expected:
        raise HTTPException(status_code=503, detail="Python API kimlik doğrulaması yapılandırılmamış.")
    if not internal_token or not hmac.compare_digest(internal_token.encode(), expected.encode()):
        raise HTTPException(status_code=401, detail="Yetkisiz istek.")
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


@app.get("/health")
def health():
    return {"ok": True}


@app.get("/api/v1/customers")
def list_customers(user_id: str = Depends(require_internal_user)):
    with psycopg.connect(database_url(), row_factory=dict_row) as connection:
        rows = connection.execute(
            """SELECT id, name, email, phone, company, total_purchase, created_at
               FROM customers WHERE user_id = %s
               ORDER BY total_purchase DESC, created_at DESC""",
            (user_id,),
        ).fetchall()
    return {"customers": [customer_json(row) for row in rows]}


@app.post("/api/v1/customers", status_code=201)
async def create_customer(request: Request, user_id: str = Depends(require_internal_user)):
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
async def import_customers(request: Request, user_id: str = Depends(require_internal_user)):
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
async def update_customer(customer_id: str, request: Request, user_id: str = Depends(require_internal_user)):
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
def delete_customer(customer_id: str, user_id: str = Depends(require_internal_user)):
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
def list_transactions(customer_id: str, user_id: str = Depends(require_internal_user)):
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
async def create_transaction(customer_id: str, request: Request, user_id: str = Depends(require_internal_user)):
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
def list_orders(user_id: str = Depends(require_internal_user)):
    with psycopg.connect(database_url(), row_factory=dict_row) as connection:
        rows = connection.execute(ORDER_SELECT + " WHERE o.user_id = %s ORDER BY o.created_at DESC", (user_id,)).fetchall()
    return {"orders": [order_json(row) for row in rows]}


@app.post("/api/v1/orders", status_code=201)
async def create_order(request: Request, user_id: str = Depends(require_internal_user)):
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
async def update_order(order_id: str, request: Request, user_id: str = Depends(require_internal_user)):
    order_id = validate_uuid(order_id, "Geçersiz sipariş numarası.")
    body = await request_object(request)
    status = body.get("status")
    if not isinstance(status, str) or status not in ORDER_STATUSES:
        raise HTTPException(status_code=400, detail="Geçerli bir sipariş durumu seçin.")
    if "deliveryCode" in body and not isinstance(body["deliveryCode"], str):
        raise HTTPException(status_code=400, detail="Teslimat kodu metin biçiminde olmalıdır.")
    delivery_code = text_value(body.get("deliveryCode"), "Teslimat kodu", 80) if "deliveryCode" in body else None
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
async def simulate_messages(request: Request, user_id: str = Depends(require_internal_user)):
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
